import json, os, subprocess, sys, threading, time, unittest, urllib.request
sys.path.insert(0, os.path.dirname(__file__)); from helpers import *
HOME = fresh_home()
from hq.core import HQ
from hq.config import local_worker_token
from hq.auth import observer_token
from hq.worker import Worker, detect_caps

hq = HQ(); srv, URL = start_server(hq)


class Http(unittest.TestCase):
    def test01_health_and_static(self):
        self.assertEqual(api(URL, "/api/health")[1]["ok"], True)
        r = urllib.request.urlopen(URL + "/"); self.assertIn(b"ALI HQ", r.read()) if os.path.exists(os.path.join(os.path.dirname(__file__), "..", "web", "index.html")) else None

    def test_dns_rebinding_blocked(self):
        s, b = api(URL, "/api/health", headers={"Host": "evil.example.com"}); self.assertEqual(s, 403)

    def test_csrf_blocked(self):
        s, _ = api(URL, "/api/projects", {"name": "x"}, headers={"X-ALIHQ": "0"}); self.assertEqual(s, 403)
        s, _ = api(URL, "/api/projects", {"name": "x"}, headers={"Origin": "http://evil.com"}); self.assertEqual(s, 403)

    def test_path_traversal(self):
        s, _ = api(URL, "/..%2f..%2fetc/passwd"); self.assertIn(s, (403, 404))
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--path-as-is", URL + "/../../etc/passwd"], capture_output=True, text=True)
        self.assertIn(r.stdout, ("403", "404"))

    def test44_worker_endpoints_need_token(self):
        s, _ = api(URL, "/api/worker/claim", {}, headers={"X-Worker-Id": "alienware-local", "Authorization": "Bearer nope"}); self.assertEqual(s, 401)
        s, _ = api(URL, "/api/worker/claim", {}, headers={"X-Worker-Id": "alienware-local", "Authorization": "Bearer " + local_worker_token()}); self.assertEqual(s, 200)
        s, _ = api(URL, "/api/events", {"type": "X"}, headers={"Authorization": "Bearer nope"}); self.assertEqual(s, 401)
        s, _ = api(URL, "/api/events", {"type": "X", "dedup_key": "w1"}, headers={"Authorization": "Bearer " + local_worker_token()}); self.assertEqual(s, 401)   # worker token is NOT an event token

    def test_bind_loopback_only(self):
        from hq.server import serve
        with self.assertRaises(SystemExit): serve("0.0.0.0", 0)

    def test_settings_power_locked(self):
        s, _ = api(URL, "/api/settings", {"power_mode": "WAKE_ON_TASK"}); self.assertEqual(s, 403)

    def test_shutdown_check_refuses(self):
        s, b = api(URL, "/api/power/shutdown-check"); self.assertFalse(b["safe"])


class Scope(unittest.TestCase):
    def test_scoped_tools(self):
        from hq.worker import scoped_tools
        r = scoped_tools(["Read", "Write", "Bash(python3:*)", "Glob"], ["/a/b"])
        self.assertEqual(r, ["Read(//a/b/**)", "Write(//a/b/**)", "Bash(python3:*)", "Glob"])


class WorkerE2E(unittest.TestCase):
    """Real worker process logic against the real HTTP control plane, using the allowlisted script executor."""
    @classmethod
    def setUpClass(cls):
        cls.w = Worker(URL, poll=0.3); cls.w.caps = detect_caps({}); cls.w.caps["os"] = "linux"
        cls.t = threading.Thread(target=cls.w.run_forever, daemon=True); cls.t.start()
        cls.pid = api(URL, "/api/projects", {"name": "E2E", "category": "Software Development"})[1]["project_id"]

    @classmethod
    def tearDownClass(cls): cls.w.stop.set()

    def mk(self, **kw):
        b = {"title": "t", "project_id": self.pid, "agent": "automation-engineer", "executor": "script", "executor_args": {"script": "selftest_report"}}; b.update(kw)
        return api(URL, "/api/tasks", b)[1]

    def status(self, tid): return api(URL, f"/api/tasks/{tid}")[1]

    def test20_script_workflow_end_to_end(self):
        t = self.mk()
        r = wait(lambda: (lambda x: x if x["status"] in ("REVIEW_REQUIRED", "FAILED") else None)(self.status(t["task_id"])))
        self.assertIsNotNone(r); self.assertEqual(r["status"], "REVIEW_REQUIRED")            # NOT completed by itself
        names = {os.path.basename(d["path"]) for d in r["deliverables"]}; self.assertIn("selftest_report.json", names)
        self.assertEqual(r["runs"][0]["outcome"], "OK")
        s, a = api(URL, f"/api/tasks/{t['task_id']}/accept", {}); self.assertEqual(a["status"], "COMPLETED")

    def test24_controlled_error_detected(self):
        t = self.mk(executor_args={"script": "fail_always"}, max_retries=0)
        r = wait(lambda: (lambda x: x if x["status"] == "FAILED" else None)(self.status(t["task_id"]))); self.assertIsNotNone(r)
        self.assertIn("controlled failure", r["error"])

    def test_script_not_allowlisted(self):
        t = self.mk(executor_args={"script": "rm_everything"})
        self.assertEqual(self.status(t["task_id"])["status"], "WAITING_FOR_PC")      # no worker allowlists it

    def test_cancel_running(self):
        t = self.mk(executor_args={"script": "sleep_30"})
        self.assertTrue(wait(lambda: self.status(t["task_id"])["status"] == "RUNNING"))
        api(URL, f"/api/tasks/{t['task_id']}/cancel", {})
        self.assertTrue(wait(lambda: self.status(t["task_id"])["status"] == "CANCELLED", 40))

    def test31_heartbeat_visible(self):
        o = api(URL, "/api/overview")[1]; w = [x for x in o["workers"] if x["worker_id"] == "alienware-local"][0]
        self.assertIn(w["status"], ("ONLINE", "BUSY")); self.assertLess(w["age_s"], 10)

    def test_hook_end_to_end(self):
        env = dict(os.environ, ALI_HQ_URL=URL, ALI_HQ_TOKEN=observer_token(), ALI_HQ_TASK_ID="tsk-forged", ALI_HQ_AGENT_ID="software-developer")
        p = {"hook_event_name": "PostToolUse", "session_id": "hook-s1", "tool_name": "Bash", "tool_use_id": "u1",
             "tool_input": {"command": "rm -rf secret-path --token=ABC"}, "tool_response": {"stdout": "TOPSECRET"}, "model": "m"}
        for _ in range(2): subprocess.run([sys.executable, "hooks/ali_hq_hook.py"], input=json.dumps(p), text=True, env=env, timeout=10)
        ev = [e for e in api(URL, "/api/events?limit=500")[1]["events"] if e["session_id"] == "hook-s1"]
        self.assertEqual(len(ev), 1)                                                      # dedup across identical deliveries
        blob = json.dumps(ev); self.assertNotIn("TOPSECRET", blob); self.assertNotIn("ABC", blob); self.assertEqual(ev[0]["meta"]["tool_brief"]["command_head"], "rm")
        self.assertIsNone(ev[0]["task_id"]); self.assertEqual(ev[0]["managed"], 0)       # observer token cannot claim a task identity

    def test_hook_spool_when_server_down(self):
        env = dict(os.environ, ALI_HQ_URL="http://127.0.0.1:9", ALI_HQ_HOME=HOME)
        subprocess.run([sys.executable, "hooks/ali_hq_hook.py"], input=json.dumps({"hook_event_name": "SessionStart", "session_id": "spooled-1"}), text=True, env=env, timeout=10)
        self.assertEqual(hq.ingest_spool(), 1)
        self.assertEqual(len([e for e in api(URL, "/api/events?limit=500")[1]["events"] if e["session_id"] == "spooled-1"]), 1)

    def test_hook_garbage_never_fails(self):
        r = subprocess.run([sys.executable, "hooks/ali_hq_hook.py"], input="not json{{", text=True, timeout=10); self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
