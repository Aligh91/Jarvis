import json, os, sqlite3, sys, time, unittest
sys.path.insert(0, os.path.dirname(__file__)); from helpers import *
H = fresh_home()
from hq.core import HQ, HQError
from hq.db import DB

CAPS_LOCAL = {"os": "windows", "gpu": True, "vram_gb": 12, "apps": ["autocad"], "claude": True, "tools": ["python"], "scripts": ["selftest_report", "fail_always"]}
CAPS_CLOUD = {"os": "linux", "gpu": False, "apps": [], "claude": True, "tools": [], "scripts": []}


def mk():
    db = DB(os.path.join(fresh_home(), f"t{time.time_ns()}.db")); hq = HQ(db)
    return hq


def worker(hq, wid="w1", env="local", caps=None, beat=True):
    hq.register_worker(wid, "tok-" + wid, env, caps or CAPS_LOCAL)
    w = hq.auth_worker(wid, "tok-" + wid)
    if beat: hq.worker_heartbeat(w, caps or CAPS_LOCAL, [])
    return hq.auth_worker(wid, "tok-" + wid)


class Foundation(unittest.TestCase):
    def test02_db_and_agents(self):
        hq = mk()
        self.assertEqual(len(hq.agents()), 12)
        self.assertEqual(sum(1 for a in hq.agents() if a["functional"]), 5)
        self.assertEqual({a["status"] for a in hq.agents() if not a["functional"]}, {"NOT_CONFIGURED"})

    def test07_restart_preserves_history(self):
        d = fresh_home(); rp = os.path.join(d, f"restart{time.time_ns()}.db"); hq = HQ(DB(rp)); p = hq.create_project("P", "Research")
        t = hq.create_task("T", p["project_id"], agent="software-developer")
        hq2 = HQ(DB(rp))
        self.assertEqual(hq2.task(t["task_id"])["title"], "T")
        self.assertTrue(hq2.events())

    def test08_duplicate_events(self):
        hq = mk(); ev = {"type": "SessionStart", "session_id": "s1", "dedup_key": "k1", "meta": {}}
        self.assertTrue(hq.ingest_event(ev)); self.assertFalse(hq.ingest_event(dict(ev)))
        self.assertEqual(hq.db.one("SELECT COUNT(*) n FROM events WHERE dedup_key='k1'")["n"], 1)

    def test05_event_sessions_and_end(self):
        hq = mk()
        for i, t in enumerate(["SessionStart", "PreToolUse", "PostToolUse", "SubagentStart", "SubagentStop", "Stop", "SessionEnd"]):
            hq.ingest_event({"type": t, "session_id": "s9", "dedup_key": f"d{i}", "ts": 100 + i,
                             "meta": {"agent_id": "sub1", "agent_type": "Explore", "reason": "other", "model": "m"}})
        s = hq.db.one("SELECT * FROM sessions WHERE session_id='s9'")
        self.assertEqual(s["state"], "ENDED"); self.assertEqual(s["tool_count"], 1); self.assertEqual(s["model"], "m")
        self.assertIsNotNone(hq.db.one("SELECT * FROM subagents WHERE sub_id='sub1' AND ended IS NOT NULL"))

    def test43_secrets_not_stored(self):
        hq = mk()
        hq.ingest_event({"type": "UserPromptSubmit", "session_id": "s", "dedup_key": "x", "meta": {"prompt": "SECRET-123", "tool_response": "SECRET-456", "cwd": "/a"}})
        blob = json.dumps(hq.db.q("SELECT * FROM events"))
        self.assertNotIn("SECRET", blob)


class Orchestration(unittest.TestCase):
    def setUp(self):
        self.hq = mk(); self.p = self.hq.create_project("Proj", "Software Development")["project_id"]

    def T(self, **kw): return self.hq.create_task(kw.pop("title", "t"), self.p, **kw)

    def test21_assignment_and_routing_ready(self):
        worker(self.hq)
        t = self.T(agent="software-developer"); self.assertEqual(t["status"], "READY")

    def test22_dependencies_enforced(self):
        w = worker(self.hq)
        a = self.T(title="a", agent="software-developer"); b = self.T(title="b", agent="software-developer", deps=[a["task_id"]])
        self.assertEqual(b["status"], "WAITING_FOR_DEPENDENCY")
        c = self.hq.claim(w); self.assertEqual(c["task"]["task_id"], a["task_id"])
        self.assertEqual(self.hq.claim(w)["task"], None)        # b not claimable
        self.hq.finish(w, a["task_id"], c["run_id"], {"ok": True})
        self.assertEqual(self.hq.task(b["task_id"])["status"], "WAITING_FOR_DEPENDENCY")  # a not COMPLETED yet
        self.hq.accept(a["task_id"]); self.assertEqual(self.hq.task(b["task_id"])["status"], "READY")

    def test22b_cycle_rejected(self):
        a = self.T(title="a", agent="software-developer"); b = self.T(title="b", agent="software-developer", deps=[a["task_id"]])
        with self.assertRaises(HQError): self.hq.set_deps(a["task_id"], [b["task_id"]])

    def test_session_end_never_completes(self):
        w = worker(self.hq); t = self.T(agent="software-developer"); c = self.hq.claim(w)
        self.hq.ingest_event({"type": "SessionEnd", "session_id": "S", "task_id": t["task_id"], "managed": True, "dedup_key": "e1", "meta": {}})
        self.assertEqual(self.hq.task(t["task_id"])["status"], "RUNNING")
        self.hq.finish(w, t["task_id"], c["run_id"], {"ok": True})
        self.assertEqual(self.hq.task(t["task_id"])["status"], "EXECUTION_FINISHED")   # no deliverable -> not even review

    def test29_deliverable_review_accept(self):
        w = worker(self.hq); t = self.T(agent="software-developer"); c = self.hq.claim(w)
        from hq.config import home
        ws = home() / "workspaces" / c["task"]["workspace"]; ws.mkdir(parents=True); f = ws / "out.txt"; f.write_text("x")
        self.hq.finish(w, t["task_id"], c["run_id"], {"ok": True, "deliverables": [{"path": str(f)}]})
        self.assertEqual(self.hq.task(t["task_id"])["status"], "REVIEW_REQUIRED")
        self.assertEqual(len(self.hq.deliverables(t["task_id"])), 1)
        self.hq.accept(t["task_id"]); self.assertEqual(self.hq.task(t["task_id"])["status"], "COMPLETED")

    def test39_deliverable_outside_workspace_rejected(self):
        w = worker(self.hq); t = self.T(agent="software-developer"); self.hq.claim(w)
        with self.assertRaises(HQError) as e: self.hq.register_deliverable(t["task_id"], "/etc/passwd")
        self.assertEqual(e.exception.code, 403)

    def test25_interrupted_not_completed(self):
        w = worker(self.hq); t = self.T(agent="software-developer"); self.hq.claim(w)
        self.hq.db.x("UPDATE tasks SET lease_expires=? WHERE task_id=?", (time.time() - 1, t["task_id"])); self.hq.sweep()
        self.assertEqual(self.hq.task(t["task_id"])["status"], "INTERRUPTED")

    def test26_duplicate_execution_prevented(self):
        w = worker(self.hq); self.T(agent="software-developer")
        a, b = self.hq.claim(w), self.hq.claim(w)
        self.assertIsNotNone(a["task"]); self.assertIsNone(b["task"])
        r = self.hq.finish(w, a["task"]["task_id"], a["run_id"], {"ok": False, "error": "x"})
        r2 = self.hq.finish(w, a["task"]["task_id"], a["run_id"], {"ok": True})     # stale duplicate report
        self.assertTrue(r2.get("ignored")); self.assertEqual(self.hq.task(a["task"]["task_id"])["status"], "FAILED")

    def test27_retry_limit(self):
        w = worker(self.hq); t = self.T(agent="software-developer", max_retries=1)
        for i in range(2):
            c = self.hq.claim(w); self.hq.finish(w, t["task_id"], c["run_id"], {"ok": False, "error": "boom"})
            if i == 0: self.hq.retry(t["task_id"])
        with self.assertRaises(HQError): self.hq.retry(t["task_id"])
        self.assertEqual(self.hq.task(t["task_id"])["status"], "FAILED")

    def test28_approval_required(self):
        w = worker(self.hq); t = self.T(agent="software-developer", approval_required=True)
        self.assertEqual(t["status"], "WAITING_FOR_APPROVAL"); self.assertIsNone(self.hq.claim(w)["task"])
        self.hq.approve_execution(t["task_id"]); self.assertIsNotNone(self.hq.claim(w)["task"])

    def test41_unauthorized_cost_needs_approval(self):
        worker(self.hq); t = self.T(agent="software-developer", est_cost_usd=5.0)
        self.assertEqual(t["status"], "WAITING_FOR_APPROVAL"); self.assertIn("exceeds authorized budget", t["approval_reason"])

    def test23_concurrency_and_conflict_free(self):
        w = worker(self.hq)
        for i in range(4): self.T(title=f"t{i}", agent=["software-developer", "civil-engineer", "automation-engineer", "qaqc-reviewer"][i])
        got = [self.hq.claim(w)["task"] for _ in range(4)]
        self.assertEqual(len([g for g in got if g]), 2)         # default concurrency = 2
        self.assertEqual(len({g["workspace"] for g in got if g}), 2)    # separate workspaces

    def test_per_agent_concurrency(self):
        w = worker(self.hq); self.T(agent="software-developer"); self.T(agent="software-developer")
        self.assertIsNotNone(self.hq.claim(w)["task"]); self.assertIsNone(self.hq.claim(w)["task"])

    def test_experimental_cap(self):
        self.hq.set_setting("concurrency_default", 6); self.assertEqual(self.hq.concurrency_limit(), 4)
        self.hq.set_setting("experimental_enabled", True); self.assertEqual(self.hq.concurrency_limit(), 6)

    def test_not_configured_agent_blocked(self):
        worker(self.hq); t = self.T(agent="video-producer"); self.assertEqual(t["status"], "BLOCKED")

    def test_delegation_guards(self):
        t = self.T(agent="software-developer")
        for i in range(3): t = self.T(agent="software-developer", parent_task_id=t["task_id"])
        with self.assertRaises(HQError): self.T(agent="software-developer", parent_task_id=t["task_id"])

    def test_idempotent_create(self):
        a = self.T(agent="software-developer", idem_key="k"); b = self.T(agent="software-developer", idem_key="k")
        self.assertEqual(a["task_id"], b["task_id"])

    def test_qa_independence(self):
        w = worker(self.hq); t = self.T(agent="qaqc-reviewer"); c = self.hq.claim(w)
        from hq.config import home
        ws = home() / "workspaces" / c["task"]["workspace"]; ws.mkdir(parents=True); (ws / "r.md").write_text("x")
        self.hq.finish(w, t["task_id"], c["run_id"], {"ok": True, "deliverables": [{"path": str(ws / "r.md")}]})
        with self.assertRaises(HQError): self.hq.request_review(t["task_id"])

    def test_cancel(self):
        t = self.T(agent="software-developer"); self.assertEqual(self.hq.cancel(t["task_id"])["status"], "CANCELLED")
        w = worker(self.hq); t2 = self.T(agent="software-developer"); self.hq.claim(w)
        self.assertEqual(self.hq.cancel(t2["task_id"])["status"], "RUNNING")       # only a request
        self.assertTrue(self.hq.task_heartbeat(w, t2["task_id"])["cancel"])

    def test_rate_limit_pauses(self):
        w = worker(self.hq); t = self.T(agent="software-developer"); c = self.hq.claim(w)
        self.hq.finish(w, t["task_id"], c["run_id"], {"ok": False, "rate_limited": True})
        self.assertEqual(self.hq.task(t["task_id"])["status"], "READY")
        self.assertIn("rate-limit", self.hq.claim(w)["reason"]); self.assertIsNotNone(self.hq.overview()["paused_until"])

    def test16_plan_validation_and_approval(self):
        p = self.hq.propose_goal("Construye una aplicación preliminar de cálculos OSTDS para Florida", "template")
        plan = p["notes"]["proposal"]; self.assertTrue(plan["planner"].startswith("template"))
        self.assertEqual(self.hq.tasks(project_id=p["project_id"]), [])      # nothing runs before approval
        r = self.hq.approve_plan(p["project_id"]); ts = {t["title"][:12]: t for t in r["tasks"]}
        self.assertGreaterEqual(len(r["tasks"]), 3)
        qa = [t for t in r["tasks"] if t["assigned_agent"] == "qaqc-reviewer"][0]; self.assertEqual(len(qa["deps"]), len(r["tasks"]) - 1)
        with self.assertRaises(HQError): self.hq.approve_plan(p["project_id"])    # no double instantiation

    def test_bad_plans(self):
        for bad in ({"tasks": []}, {"tasks": [{"key": "a", "title": "t", "agent": "nope"}]},
                    {"tasks": [{"key": "a", "title": "t", "agent": "civil-engineer", "depends_on": ["b"]}, {"key": "b", "title": "t", "agent": "civil-engineer", "depends_on": ["a"]}]}):
            with self.assertRaises(HQError): self.hq.validate_plan(bad)


class Hybrid(unittest.TestCase):
    def setUp(self): self.hq = mk(); self.p = self.hq.create_project("H", "Research")["project_id"]

    def test34_gpu_routed_only_to_gpu_worker(self):
        cpu = worker(self.hq, "cpu", "local", {"os": "windows", "gpu": False, "claude": True})
        t = self.hq.create_task("render", self.p, agent="software-developer", requires={"gpu": True, "vram_gb": 8})
        self.assertEqual(t["status"], "WAITING_FOR_PC"); self.assertIsNone(self.hq.claim(cpu)["task"])
        gpu = worker(self.hq, "gpu"); self.hq.schedule(); self.assertEqual(self.hq.task(t["task_id"])["status"], "READY")
        self.assertIsNone(self.hq.claim(cpu)["task"]); self.assertIsNotNone(self.hq.claim(gpu)["task"])

    def test40_sensitive_never_cloud(self):
        cl = worker(self.hq, "cloud", "cloud", CAPS_CLOUD)
        t = self.hq.create_task("tax", self.p, agent="software-developer", data_class="sensitive")
        self.assertEqual(t["status"], "WAITING_FOR_PC"); self.assertIsNone(self.hq.claim(cl)["task"])

    def test_cloud_only_without_cloud_worker_blocked(self):
        worker(self.hq); t = self.hq.create_task("c", self.p, agent="software-developer", exec_policy="CLOUD_ONLY")
        self.assertEqual(t["status"], "BLOCKED")

    def test33_tasks_stay_queued_when_worker_offline(self):
        w = worker(self.hq); self.hq.db.x("UPDATE workers SET last_seen=? WHERE worker_id='w1'", (time.time() - 600,))
        t = self.hq.create_task("x", self.p, agent="software-developer"); self.assertEqual(t["status"], "WAITING_FOR_PC")
        w2 = self.hq.auth_worker("w1", "tok-w1"); self.hq.worker_heartbeat(w2, CAPS_LOCAL, [])
        self.assertEqual(self.hq.task(t["task_id"])["status"], "READY")

    def test32_worker_states(self):
        w = worker(self.hq); self.assertEqual(self.hq.workers()[0]["status"], "ONLINE")
        self.hq.db.x("UPDATE workers SET last_seen=?", (time.time() - 60,)); self.assertEqual(self.hq.workers()[0]["status"], "UNREACHABLE")
        self.hq.db.x("UPDATE workers SET last_seen=?", (time.time() - 600,)); self.assertEqual(self.hq.workers()[0]["status"], "OFFLINE")
        self.hq.sweep(); self.assertTrue([n for n in self.hq.notifications() if n["kind"] == "worker_disconnected"])

    def test36_reconnect_reconciles(self):
        w = worker(self.hq); t = self.hq.create_task("x", self.p, agent="software-developer"); self.hq.claim(w)
        self.hq.db.x("UPDATE tasks SET lease_expires=? WHERE task_id=?", (time.time() - 1, t["task_id"])); self.hq.sweep()
        self.assertEqual(self.hq.task(t["task_id"])["status"], "INTERRUPTED")
        self.hq.worker_heartbeat(w, CAPS_LOCAL, [t["task_id"]])               # worker says: still running it
        self.assertEqual(self.hq.task(t["task_id"])["status"], "RUNNING")
        t2 = self.hq.create_task("y", self.p, agent="civil-engineer"); self.hq.claim(w)
        self.hq.worker_heartbeat(w, CAPS_LOCAL, [t["task_id"]])               # worker restarted, lost t2
        self.assertEqual(self.hq.task(t2["task_id"])["status"], "INTERRUPTED")

    def test44_unauthorized_worker_rejected(self):
        worker(self.hq); self.assertIsNone(self.hq.auth_worker("w1", "wrong")); self.assertIsNone(self.hq.auth_worker("ghost", "tok-w1"))
        self.hq.revoke_worker("w1"); self.assertIsNone(self.hq.auth_worker("w1", "tok-w1"))

    def test35_control_plane_independent_of_worker(self):
        t = self.hq.create_task("x", self.p, agent="software-developer")        # no worker at all
        self.assertEqual(t["status"], "WAITING_FOR_PC"); self.assertEqual(self.hq.overview()["tasks"]["WAITING_FOR_PC"], 1)

    def test_agent_states_real(self):
        worker(self.hq); st = self.hq.agent_states()
        self.assertEqual(st["video-producer"]["state"], "NOT_CONFIGURED"); self.assertEqual(st["software-developer"]["state"], "AVAILABLE")
        w = self.hq.auth_worker("w1", "tok-w1"); self.hq.create_task("x", self.p, agent="software-developer"); self.hq.claim(w)
        self.assertEqual(self.hq.agent_states()["software-developer"]["state"], "WORKING")


if __name__ == "__main__":
    unittest.main(verbosity=1)
