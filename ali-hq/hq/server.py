"""ALI HQ control plane HTTP server. Binds to loopback only. Stdlib only."""
import json, mimetypes, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from . import __version__, monitor
from .config import ROOT, home, local_worker_token
from .core import HQ, HQError

WEB = ROOT / "web"
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
LOCAL_WORKER_ID = "alienware-local"


def make_handler(hq: HQ, demo_ok=True):
    class H(BaseHTTPRequestHandler):
        server_version = "ALIHQ/" + __version__
        protocol_version = "HTTP/1.1"

        def log_message(self, *a): pass

        # --- helpers
        def _send(self, code, body, ctype="application/json", extra=None):
            data = body if isinstance(body, bytes) else (json.dumps(body, default=str).encode() if ctype == "application/json" else str(body).encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or ctype == "application/json" else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'")
            for k, v in (extra or {}).items(): self.send_header(k, v)
            self.end_headers(); self.wfile.write(data)

        def _host_ok(self):
            h = (self.headers.get("Host") or "").rsplit(":", 1)[0] if not (self.headers.get("Host") or "").startswith("[") else "[::1]"
            return h in ALLOWED_HOSTS     # defeats DNS rebinding

        def _bearer(self):
            a = self.headers.get("Authorization", "")
            return a[7:] if a.startswith("Bearer ") else ""

        def _ui_ok(self):
            """Mutations from the browser UI: same-origin header + no foreign Origin."""
            o = self.headers.get("Origin")
            if o and urlparse(o).hostname not in ("127.0.0.1", "localhost", "::1"):
                return False
            return self.headers.get("X-ALIHQ") == "1"

        def _json(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000: raise HQError("body too large", 413)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def _worker(self):
            wid = self.headers.get("X-Worker-Id", "")
            w = hq.auth_worker(wid, self._bearer())
            if not w: raise HQError("unauthorized worker", 401)
            return w

        def do_GET(self): self._route("GET")
        def do_POST(self): self._route("POST")

        def _route(self, method):
            try:
                if not self._host_ok():
                    return self._send(403, {"error": "bad host"})
                u = urlparse(self.path); path = u.path; qs = {k: v[0] for k, v in parse_qs(u.query).items()}
                if not path.startswith("/api/"):
                    return self._static(path)
                if method == "POST" and not (path.startswith("/api/worker/") or path == "/api/events") and not self._ui_ok():
                    return self._send(403, {"error": "forbidden (missing UI header or foreign origin)"})
                out = self._api(method, path, qs)
                if out is not None: self._send(200, out)
            except HQError as e:
                self._send(e.code, {"error": str(e)})
            except json.JSONDecodeError:
                self._send(400, {"error": "invalid JSON"})
            except Exception as e:
                self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def _static(self, path):
            p = "index.html" if path in ("/", "") else path.lstrip("/")
            f = (WEB / p).resolve()
            try: f.relative_to(WEB.resolve())
            except ValueError: return self._send(404, {"error": "not found"})
            if not f.is_file(): return self._send(404, {"error": "not found"})
            ct = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
            if f.suffix == ".webmanifest": ct = "application/manifest+json"
            self._send(200, f.read_bytes(), ct)

        # --- API
        def _api(self, m, p, qs):
            if p == "/api/health": return {"ok": True, "version": __version__, "time": time.time()}
            if p == "/api/events" and m == "POST":
                if self._bearer() != local_worker_token(): raise HQError("unauthorized", 401)
                return {"stored": hq.ingest_event(self._json())}
            if p.startswith("/api/worker/"): return self._worker_api(m, p)
            if p == "/api/overview": return hq.overview()
            if p == "/api/agents": return {"agents": hq.agents(), "states": hq.agent_states()}
            if p == "/api/system": return monitor.snapshot(str(home()))
            if p == "/api/projects" and m == "GET": return {"projects": hq.projects()}
            if p == "/api/projects" and m == "POST":
                b = self._json(); return hq.create_project(b.get("name"), b.get("category", "Research"), b.get("objective", ""), b.get("priority", 3), b.get("data_class", "internal"))
            if p == "/api/goals" and m == "POST":
                b = self._json(); return hq.propose_goal(b.get("goal", ""), b.get("mode", "template"))
            r = re.fullmatch(r"/api/projects/([\w-]+)(/\w[\w-]*)?", p)
            if r:
                pid, sub = r.group(1), r.group(2)
                if sub is None: return hq.project(pid) or self._nf()
                if sub == "/approve-plan": return hq.approve_plan(pid)
                if sub == "/export": self._send(200, hq.export_project(pid), "text/markdown"); return None
                if sub == "/deliverables": return {"deliverables": hq.deliverables(project_id=pid)}
            if p == "/api/tasks" and m == "GET":
                return {"tasks": hq.tasks(qs.get("project_id"), qs.get("status"), qs.get("agent"))}
            if p == "/api/tasks" and m == "POST":
                b = self._json()
                return hq.create_task(b.get("title"), b.get("project_id"), b.get("description", ""), b.get("agent"), b.get("priority", 3),
                                      b.get("deps", []), b.get("exec_policy"), b.get("requires"), b.get("data_class"), b.get("acceptance", ""),
                                      bool(b.get("approval_required")), None, float(b.get("est_cost_usd", 0)), b.get("executor", "claude"),
                                      b.get("executor_args"), b.get("authorized_files", []), None, None, b.get("max_retries"), b.get("idem_key"))
            r = re.fullmatch(r"/api/tasks/([\w-]+)(/[\w-]+)?", p)
            if r:
                tid, sub = r.group(1), r.group(2)
                if sub is None:
                    t = hq.task(tid) or self._nf()
                    t["runs"] = hq.db.q("SELECT * FROM task_runs WHERE task_id=? ORDER BY started", (tid,))
                    t["deliverables"] = hq.deliverables(tid); t["events"] = hq.events(task_id=tid, limit=100)
                    return t
                acts = {"/approve": lambda: hq.approve_execution(tid), "/deny": lambda: hq.deny_execution(tid), "/accept": lambda: hq.accept(tid),
                        "/reject": lambda: hq.reject(tid, self._json().get("note", "")), "/cancel": lambda: hq.cancel(tid),
                        "/retry": lambda: hq.retry(tid), "/reopen": lambda: hq.reopen(tid), "/review": lambda: hq.request_review(tid),
                        "/priority": lambda: hq.set_priority(tid, self._json().get("priority")),
                        "/deps": lambda: hq.set_deps(tid, self._json().get("deps", []))}
                if sub in acts and m == "POST": return acts[sub]()
            if p == "/api/events" and m == "GET":
                return {"events": hq.events(int(qs.get("after", 0)), int(qs.get("limit", 100)), qs.get("task_id"), qs.get("session_id"))}
            if p == "/api/events/recent": return {"events": hq.recent_events(int(qs.get("limit", 60)))}
            if p == "/api/sessions":
                return {"sessions": hq.db.q("SELECT * FROM sessions ORDER BY last_activity DESC LIMIT 100"),
                        "subagents": hq.db.q("SELECT * FROM subagents ORDER BY started DESC LIMIT 100")}
            if p == "/api/notifications": return {"notifications": hq.notifications(qs.get("unread") == "1")}
            if p == "/api/notifications/read" and m == "POST":
                hq.db.x("UPDATE notifications SET read=1"); return {"ok": True}
            if p == "/api/usage":
                return {"rows": hq.db.q("SELECT * FROM usage ORDER BY ts DESC LIMIT 200"),
                        "legend": {"tokens": "MEASURED (from Claude Code JSON result)", "api_equiv_usd": "API COST EQUIVALENT (list price, not billed)",
                                   "billed_usd": "UNAVAILABLE - subscription usage is not reported by Claude Code"}}
            if p == "/api/settings" and m == "GET": return {k: hq.setting(k) for k in ("concurrency_default", "concurrency_normal_max", "concurrency_experimental_max",
                                                                                      "experimental_enabled", "additional_budget_usd", "power_mode")}
            if p == "/api/settings" and m == "POST":
                b = self._json()
                if "power_mode" in b and b["power_mode"] != "MANUAL": raise HQError("automatic power modes are disabled until authorized (Phase 7)", 403)
                for k, v in b.items(): hq.set_setting(k, v)
                return {"ok": True}
            if p == "/api/power/shutdown-check": return monitor.safe_to_shutdown(hq)
            if p == "/api/audit": return {"audit": hq.db.q("SELECT * FROM audit ORDER BY seq DESC LIMIT 100")}
            if p == "/api/stream": return self._sse()
            raise HQError("not found", 404)

        def _nf(self): raise HQError("not found", 404)

        def _worker_api(self, m, p):
            w = self._worker()
            b = self._json() if m == "POST" else {}
            if p == "/api/worker/heartbeat":
                return hq.worker_heartbeat(w, b.get("caps"), b.get("running", []), b.get("info"))
            if p == "/api/worker/claim": return hq.claim(w)
            if p == "/api/worker/task-heartbeat": return hq.task_heartbeat(w, b["task_id"], b.get("session_id"))
            if p == "/api/worker/finish": return hq.finish(w, b["task_id"], b["run_id"], b.get("outcome", {}))
            if p == "/api/worker/deliverable": return hq.register_deliverable(b["task_id"], b["path"], None, None, w)
            raise HQError("not found", 404)

        def _sse(self):
            self.send_response(200)
            for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "keep-alive")): self.send_header(k, v)
            self.end_headers()
            last = (hq.db.one("SELECT COALESCE(MAX(seq),0) s FROM events") or {"s": 0})["s"]
            try:
                while True:
                    rows = hq.events(last, 50)
                    if rows:
                        last = rows[-1]["seq"]
                        self.wfile.write(f"event: hq\ndata: {json.dumps({'seq': last, 'n': len(rows), 'types': [r['type'] for r in rows][:5]})}\n\n".encode())
                    else:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush(); time.sleep(1.0)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
    return H


def serve(host="127.0.0.1", port=8765, hq=None):
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("ALI HQ binds to loopback only. Remote access requires the authenticated control plane (Phase 7/8).")
    hq = hq or HQ()
    hq.register_worker(LOCAL_WORKER_ID, local_worker_token(), "local", {})
    srv = ThreadingHTTPServer((host, port), make_handler(hq))
    srv.daemon_threads = True

    def bg():
        while True:
            time.sleep(10)
            try: hq.ingest_spool(); hq.sweep(); hq.schedule()
            except Exception as e: print("bg error", e, file=sys.stderr)
    threading.Thread(target=bg, daemon=True).start()
    print(f"ALI HQ {__version__} listening on http://{host}:{port}  (home: {home()})", flush=True)
    srv.serve_forever()
    return srv
