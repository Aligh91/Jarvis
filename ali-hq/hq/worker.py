"""ALI HQ local execution worker. Talks to the control plane over HTTP with a per-worker bearer token.
Runs independently of the browser UI. Claude execution is OFF unless claude_enabled=true in ~/.ali-hq/config.json."""
import hashlib, json, os, platform, shutil, subprocess, sys, threading, time, urllib.error, urllib.request
from pathlib import Path
from . import monitor
from .config import ROOT, home, local_worker_token, user_config

HOOK = str(ROOT / "hooks" / "ali_hq_hook.py")
HOOK_EVENTS = ["SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure",
               "SubagentStart", "SubagentStop", "Notification", "PermissionRequest", "Stop"]

# Allowlisted, parameterless scripts the worker may run for executor=script (no arbitrary commands).
SCRIPTS = {
    "selftest_report": [sys.executable, "-c",
        "import platform,json,time;open('selftest_report.json','w').write(json.dumps({'host':platform.node(),'python':platform.python_version(),'ts':time.time(),'ok':True}));print('selftest ok')"],
    "fail_always": [sys.executable, "-c", "import sys;print('controlled failure',file=sys.stderr);sys.exit(3)"],
    "sleep_30": [sys.executable, "-c", "import time;time.sleep(30)"],
    "sleep_120": [sys.executable, "-c", "import time;time.sleep(120)"],
}


def rule_path(p):
    """Claude Code permission-rule absolute path: `//abs/path`. Windows: C:\\Users\\x -> //c/Users/x (documented POSIX normalisation)."""
    q = Path(p).resolve().as_posix()
    if len(q) > 1 and q[1] == ":":
        q = "/" + q[0].lower() + q[2:]
    return "/" + q


def native_sandbox_supported():
    return platform.system() in ("Linux", "Darwin") and (platform.system() == "Darwin" or bool(shutil.which("bwrap") and shutil.which("socat")))


def sandbox_settings(ws, grants):
    """Native Claude Code sandbox for Bash/child processes + read confinement. Fail closed if it cannot start."""
    import tempfile
    from .config import home as hq_home
    deny = []
    for d in [str(Path.home()), str(hq_home()), tempfile.gettempdir(), "/tmp", "/var/tmp", "/root", "/home", "/mnt", "/media", "/srv"]:
        d = os.path.realpath(d)
        if d not in deny and d != "/": deny.append(d)
    return {"sandbox": {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False, "excludedCommands": [],
                        "filesystem": {"allowWrite": [str(ws)] + list(grants), "denyRead": deny, "allowRead": [str(ws)] + list(grants)},
                        "network": {"allowedDomains": []}},
            "permissions": {"blockReadsOutsideWorkingDirectories": True}}


def effective_tools(tools, sandboxed):
    """Hard rule: no Bash unless a verified OS sandbox wraps it (Windows native => Bash removed)."""
    return [t for t in tools if sandboxed or not t.startswith("Bash")]


def scoped_tools(tools, dirs):
    """Path-scope file tools to the workspace (+ explicit grants). `//abs/path/**` is Claude Code's absolute-path rule form
    (verified on Linux; Windows drive-letter form UNVERIFIED -> run tests/live_claude.py TEST39b on the PC)."""
    out = []
    for t in tools:
        if t in ("Read", "Write", "Edit"):
            out += [f"{t}({rule_path(d)}/**)" for d in dirs]
        else:
            out.append(t)
    return out


def detect_caps(cfg):
    cc = shutil.which(cfg.get("claude_bin", "claude"))
    gpu = monitor._gpu()
    apps = []
    if platform.system() == "Windows":
        for pat, name in (("AutoCAD", "autocad"), ("Blender Foundation", "blender")):
            for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),):
                try:
                    if any(pat.lower() in d.lower() for d in os.listdir(base)) or (pat == "Blender Foundation" and (Path(base) / pat).exists()):
                        apps.append(name)
                except OSError: pass
    return {"os": platform.system().lower(), "gpu": bool(gpu), "gpu_name": gpu["name"] if gpu else None,
            "vram_gb": round(gpu["vram_total_mb"] / 1024, 1) if gpu else 0, "apps": apps,
            "claude": bool(cc) and bool(cfg.get("claude_enabled", False)), "claude_installed": bool(cc),
            "tools": ["python"] if shutil.which("python3") or shutil.which("python") else [], "scripts": sorted(SCRIPTS),
            "bash_sandbox": native_sandbox_supported() and not cfg.get("disable_sandbox", False)}


class Worker:
    def __init__(self, url="http://127.0.0.1:8765", worker_id="alienware-local", token=None, max_parallel=None, poll=3.0):
        self.url, self.wid = url.rstrip("/"), worker_id
        self.token = token or local_worker_token()
        self.cfg = user_config()
        self.caps = detect_caps(self.cfg)
        self.running = {}            # task_id -> {"proc":..., "thread":...}
        self.poll = poll
        self.stop = threading.Event()
        self.max_parallel = max_parallel or 4
        self.lock = threading.Lock()

    def _remote(self):
        from urllib.parse import urlparse
        if os.environ.get("ALIHQ_FORCE_UPLOAD") == "1": return True      # simulation / forced mode
        return (urlparse(self.url).hostname or "") not in ("127.0.0.1", "localhost", "::1")

    # --- http
    def call(self, path, body=None, timeout=10):
        req = urllib.request.Request(self.url + path, data=json.dumps(body or {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token, "X-Worker-Id": self.wid})
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())

    def heartbeat(self):
        r = self.call("/api/worker/heartbeat", {"caps": self.caps, "running": list(self.running), "info": {"host": platform.node(), "pid": os.getpid()}})
        for tid in r.get("cancel", []):
            self.cancel(tid)
        return r

    def cancel(self, tid):
        with self.lock:
            e = self.running.get(tid)
        if e and e.get("proc") and e["proc"].poll() is None:
            e["cancelled"] = True
            e["proc"].terminate()

    # --- main loop
    def run_forever(self):
        print(f"worker {self.wid} -> {self.url}  caps={json.dumps({k: v for k, v in self.caps.items() if k != 'scripts'})}", flush=True)
        while not self.stop.is_set():
            try:
                self.heartbeat()
                if len(self.running) < self.max_parallel:
                    c = self.call("/api/worker/claim")
                    if c.get("task"):
                        t = threading.Thread(target=self.execute, args=(c,), daemon=True)
                        with self.lock: self.running[c["task"]["task_id"]] = {"thread": t, "proc": None}
                        t.start(); continue
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
                print("control plane unreachable:", e, flush=True)   # tasks keep running; state reconciled on reconnect
            self.stop.wait(self.poll)

    # --- execution
    def execute(self, claim):
        t, run_id = claim["task"], claim["run_id"]
        tid = t["task_id"]
        ws = home() / "workspaces" / t["workspace"]
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "inputs").mkdir(exist_ok=True)
        for i in claim.get("inputs", []):                     # read-only COPIES of upstream deliverables
            try:
                src = Path(i["path"])
                if src.is_file(): shutil.copy2(src, ws / "inputs" / f"{i['from_task']}__{src.name}")
            except OSError: pass
        stop_hb = threading.Event()
        def hb():
            while not stop_hb.wait(15):
                try:
                    r = self.call("/api/worker/task-heartbeat", {"task_id": tid})
                    if r.get("cancel"): self.cancel(tid)
                except Exception: pass
        threading.Thread(target=hb, daemon=True).start()
        before = {p.name: p.stat().st_mtime for p in ws.iterdir() if p.is_file()}
        try:
            outcome = self._run_claude(t, claim, ws) if t["executor"] == "claude" else self._run_script(t, ws)
        except Exception as e:
            outcome = {"ok": False, "error": f"worker exception: {type(e).__name__}: {e}"}
        stop_hb.set()
        if self.running.get(tid, {}).get("cancelled"): outcome = {"ok": False, "cancelled": True}
        outcome["deliverables"] = []
        for p in sorted(ws.rglob("*")):
            if p.is_file() and "inputs" not in p.relative_to(ws).parts and not any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(ws).parts) and \
               (p.name not in before or p.stat().st_mtime > before.get(p.name, 0)):
                d = {"path": str(p), "rel": p.relative_to(ws).as_posix()}
                if self._remote() and p.stat().st_size <= 8_000_000:   # separate control plane cannot see this disk: upload bytes
                    import base64; d["content_b64"] = base64.b64encode(p.read_bytes()).decode()
                outcome["deliverables"].append(d)
        for attempt in range(30):                              # survive control-plane outages
            try:
                self.call("/api/worker/finish", {"task_id": tid, "run_id": run_id, "outcome": outcome}); break
            except Exception:
                time.sleep(5)
        with self.lock: self.running.pop(tid, None)

    def _env(self, t, claim):
        e = dict(os.environ)
        e.update({"ALI_HQ_URL": self.url, "ALI_HQ_TOKEN": claim.get("event_token", ""), "ALI_HQ_TASK_ID": t["task_id"], "ALI_HQ_AGENT_ID": t["assigned_agent"] or "",
                  "ALI_HQ_INSTANCE_ID": claim["instance_id"], "ALI_HQ_PROJECT_ID": t["project_id"], "ALI_HQ_WORKER_ID": self.wid,
                  "ALI_HQ_ENV": "local", "ALI_HQ_HOME": str(home())})
        return e

    def _run_script(self, t, ws):
        name = t["executor_args"].get("script")
        if name not in SCRIPTS:
            return {"ok": False, "error": f"script '{name}' not allowlisted"}
        p = subprocess.Popen(SCRIPTS[name], cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.running[t["task_id"]]["proc"] = p
        try:
            out, err = p.communicate(timeout=int(t["executor_args"].get("timeout_s", 300)))
        except subprocess.TimeoutExpired:
            p.kill(); return {"ok": False, "error": "script timeout"}
        (ws / "run.log").write_text(f"exit={p.returncode}\n--stdout--\n{out}\n--stderr--\n{err}", encoding="utf-8")
        if p.returncode == 0:
            return {"ok": True, "summary": out.strip()[:500]}
        return {"ok": False, "error": f"exit {p.returncode}: {err.strip()[:300]}"}

    def _run_claude(self, t, claim, ws):
        if not self.caps["claude"]:
            return {"ok": False, "error": "Claude execution disabled on this worker (set claude_enabled=true in ~/.ali-hq/config.json)"}
        ag = claim.get("agent") or {}
        grants = list(self.cfg.get("authorized_dirs", {}).get(t["project_id"], []))   # explicit per-project grants only
        sandboxed = self.caps.get("bash_sandbox", False)
        settings = {"hooks": {ev: [{"hooks": [{"type": "command", "command": f'"{sys.executable}" "{HOOK}"'}]}] for ev in HOOK_EVENTS}}
        if sandboxed:
            settings.update(sandbox_settings(ws, grants))
        sf = ws / ".alihq-settings.json"; sf.write_text(json.dumps(settings))
        prompt = f"TASK: {t['title']}\n\n{t['description']}\n\nACCEPTANCE CRITERIA:\n{t['acceptance'] or '(none given)'}\n\n"
        if claim.get("inputs"):
            prompt += "INPUTS (read-only copies in ./inputs/): " + ", ".join(Path(i['path']).name for i in claim["inputs"]) + "\n"
        prompt += "Write all deliverables as files in the current directory. End with a brief summary listing them."
        cmd = [self.cfg.get("claude_bin", "claude"), "-p", prompt, "--output-format", "json", "--max-turns", str(ag.get("max_turns", 10)),
               "--permission-mode", "dontAsk", "--settings", str(sf), "--model", ag.get("model", "sonnet"),
               "--append-system-prompt", ag.get("system_instructions", ""), None]
        cmd[-1] = f"--allowedTools={','.join(scoped_tools(effective_tools(ag.get('authorized_tools', ['Read']), sandboxed), [ws] + grants))}"
        for d in grants:
            cmd += ["--add-dir", d]
        p = subprocess.Popen(cmd, cwd=ws, env=self._env(t, claim), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.running[t["task_id"]]["proc"] = p
        try:
            out, err = p.communicate(timeout=int(self.cfg.get("task_timeout_s", 1800)))
        except subprocess.TimeoutExpired:
            p.kill(); return {"ok": False, "error": "timeout"}
        try:
            r = json.loads(out)
        except Exception:
            return {"ok": False, "error": f"unparseable output (exit {p.returncode}): {(err or out)[:300]}"}
        txt = str(r.get("result", ""))
        u = r.get("usage", {}); mu = next(iter((r.get("modelUsage") or {}).items()), (None, {}))
        usage = {"model": mu[0], "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                 "cache_read": u.get("cache_read_input_tokens"), "cache_create": u.get("cache_creation_input_tokens"),
                 "api_equiv_usd": r.get("total_cost_usd")}
        limited = any(k in (txt + err).lower() for k in ("usage limit", "rate limit", "limit reached"))
        base = {"session_id": r.get("session_id"), "usage": usage, "summary": txt[:1500]}
        if limited and r.get("is_error"): return {**base, "ok": False, "rate_limited": True, "error": "usage limit"}
        if r.get("is_error") or r.get("terminal_reason") not in (None, "completed"):
            return {**base, "ok": False, "error": f"claude error: {r.get('terminal_reason')} {txt[:200]}"}
        (ws / "summary.md").write_text(txt, encoding="utf-8")
        return {**base, "ok": True}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--url", default="http://127.0.0.1:8765"); ap.add_argument("--id", default="alienware-local")
    a = ap.parse_args(argv)
    Worker(a.url, a.id).run_forever()
