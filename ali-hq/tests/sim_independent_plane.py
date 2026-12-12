"""SINGLE-MACHINE SIMULATION of the hybrid architecture (NOT a real cloud deployment).
Control plane and worker are separate OS processes with SEPARATE ALIHQ_HOME dirs, joined only by HTTP + a worker token + owner login.
Proves: control plane serves/creates tasks/shows history while the worker is SIGKILLed, survives its own restart, worker reconciles.
Run: python3 tests/sim_independent_plane.py"""
import http.cookiejar, json, os, signal, subprocess, sys, tempfile, time, urllib.request
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); PORT = 8815; URL = f"http://127.0.0.1:{PORT}"
CP, WK = tempfile.mkdtemp(prefix="alihq-cp-"), tempfile.mkdtemp(prefix="alihq-wk-"); PW = "correct horse battery staple"
res = []
def ck(n, ok, d=""): res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + (" :: " + d if d else ""), flush=True)
env = lambda h: {**os.environ, "ALIHQ_HOME": h, "PYTHONPATH": ROOT}
open(CP + "/pw", "w").write(PW)
subprocess.run([sys.executable, "-m", "hq", "set-password"], cwd=ROOT, env={**env(CP), "ALIHQ_NEW_PASSWORD_FILE": CP + "/pw"}, check=True, capture_output=True)
procs = []
def start_cp():
    p = subprocess.Popen([sys.executable, "-m", "hq", "serve", "--port", str(PORT)], cwd=ROOT, env=env(CP), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p)
    for _ in range(50):
        try: urllib.request.urlopen(URL + "/api/health", timeout=1); return p
        except Exception: time.sleep(.2)
    raise SystemExit("control plane did not start")
def start_worker():
    p = subprocess.Popen([sys.executable, "-m", "hq", "worker", "--url", URL, "--id", "remote-pc", "--token-file", WK + "/token"], cwd=ROOT, env={**env(WK), "ALIHQ_FORCE_UPLOAD": "1"}, stdout=open(WK + "/worker.log", "a"), stderr=subprocess.STDOUT); procs.append(p); return p
class Owner:
    def __init__(s):
        s.cj = http.cookiejar.CookieJar(); s.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(s.cj)); s.csrf = None
    def call(s, path, body=None):
        h = {"Content-Type": "application/json"}
        if s.csrf: h["X-CSRF"] = s.csrf
        rq = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None, headers=h)
        try: r = s.op.open(rq, timeout=10); return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
    def login(s): c, j = s.call("/api/auth/login", {"password": PW}); s.csrf = j.get("csrf"); return c
def until(fn, t=30):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(.4)
try:
    cp = start_cp(); o = Owner()
    ck("SIM01 control plane up, anonymous API refused", urllib.request.urlopen(URL + "/api/health").status == 200 and Owner().call("/api/overview")[0] == 401)
    ck("SIM02 owner login", o.login() == 200)
    c, j = o.call("/api/workers/create", {"worker_id": "remote-pc", "env": "local"}); open(WK + "/token", "w").write(j["token"])
    ck("SIM03 worker registered (token shown once, stored only in worker home)", c == 200 and j.get("token"))
    pid = o.call("/api/projects", {"name": "sim", "category": "Software Development"})[1]["project_id"]
    mk = lambda title: o.call("/api/tasks", {"title": title, "project_id": pid, "agent": "automation-engineer", "executor": "script", "executor_args": {"script": "selftest_report"}, "max_retries": 0})[1]
    wk = start_worker()
    t1 = mk("before-disconnect")
    done = until(lambda: (lambda x: x if x["status"] in ("REVIEW_REQUIRED", "FAILED") else None)(o.call(f"/api/tasks/{t1['task_id']}")[1]))
    ck("SIM04 worker (separate process/home) executed task via control plane", done and done["status"] == "REVIEW_REQUIRED", done and done["status"])
    ck("SIM05 finished task is NOT auto-completed", done and done["status"] != "COMPLETED")
    wk.send_signal(signal.SIGKILL); wk.wait()
    t2 = mk("created-while-worker-dead")
    ck("SIM06 task creation works with worker SIGKILLed", bool(t2.get("task_id")))
    st = until(lambda: o.call(f"/api/tasks/{t2['task_id']}")[1]["status"] in ("QUEUED", "READY", "WAITING_FOR_PC") and o.call(f"/api/tasks/{t2['task_id']}")[1]["status"], 10)
    ck("SIM07 new task waits (not RUNNING, not lost)", bool(st), str(st))
    tl = o.call("/api/tasks")[1]; ts = tl.get("tasks", tl) if isinstance(tl, dict) else tl
    ck("SIM08 history viewable while worker down (both tasks listed)", {t1["task_id"], t2["task_id"]} <= {t["task_id"] for t in ts})
    ck("SIM09 task detail + events viewable", o.call(f"/api/tasks/{t1['task_id']}")[0] == 200 and o.call("/api/overview")[0] == 200)
    cp.send_signal(signal.SIGKILL); cp.wait(); cp = start_cp(); o2 = Owner()
    ck("SIM10 old session survives?/relogin after control-plane SIGKILL+restart", o2.login() == 200)
    tl = o2.call("/api/tasks")[1]; ts = tl.get("tasks", tl) if isinstance(tl, dict) else tl
    ck("SIM11 history persisted across control-plane restart", {t1["task_id"], t2["task_id"]} <= {t["task_id"] for t in ts})
    wk = start_worker()
    d2 = until(lambda: (lambda x: x if x["status"] in ("REVIEW_REQUIRED", "FAILED") else None)(o2.call(f"/api/tasks/{t2['task_id']}")[1]), 40)
    ck("SIM12 reconnected worker drains the waiting task", d2 and d2["status"] == "REVIEW_REQUIRED", d2 and d2["status"])
    o2.call("/api/workers/remote-pc/revoke", {}); wk.send_signal(signal.SIGKILL); wk.wait(); wk = start_worker()
    t3 = mk("after-revoke"); time.sleep(4); s3 = o2.call(f"/api/tasks/{t3['task_id']}")[1]["status"]
    ck("SIM13 revoked worker token cannot claim work", s3 not in ("RUNNING", "REVIEW_REQUIRED", "EXECUTION_FINISHED"), s3)
finally:
    for p in procs:
        if p.poll() is None: p.kill()
if not all(res): print("--- worker log:\n" + open(WK + "/worker.log").read()[-1500:])
print(f"{sum(res)}/{len(res)} passed"); sys.exit(0 if all(res) else 1)
