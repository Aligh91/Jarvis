"""ALI HQ domain core: agents, projects, tasks (state machine), router, events, workers, notifications.
The SQLite database is the single authority for task state."""
import hashlib, json, os, re, time
from pathlib import Path
from .config import DEFAULTS, ROOT, home
from .db import DB, now, uid

# ---- constants -------------------------------------------------------------
TASK_STATES = ["QUEUED", "READY", "RUNNING", "WAITING_FOR_PC", "WAITING_FOR_APPROVAL", "WAITING_FOR_DEPENDENCY", "BLOCKED",
               "REVIEW_REQUIRED", "EXECUTION_FINISHED", "COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED", "UNKNOWN"]
PRE_RUN = ("QUEUED", "READY", "WAITING_FOR_PC", "WAITING_FOR_APPROVAL", "WAITING_FOR_DEPENDENCY", "BLOCKED")
POLICIES = ["LOCAL_ONLY", "CLOUD_ONLY", "LOCAL_PREFERRED", "CLOUD_PREFERRED", "ANY_AVAILABLE", "MANUAL_REVIEW_REQUIRED"]
CATEGORIES = ["DKK Engineering", "Personal", "Software Development", "AI Video Production", "Business & Finance",
              "Research", "Home Automation", "Product Development"]
JSON_FIELDS = ("required_caps", "requires", "executor_args", "authorized_files")


class HQError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg); self.code = code


def _j(v, d):
    try:
        return json.loads(v) if isinstance(v, str) else (v if v is not None else d)
    except Exception:
        return d


def _hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


class HQ:
    def __init__(self, db: DB = None, agents_dir=None):
        self.db = db or DB()
        self.agents_dir = Path(agents_dir or ROOT / "agents")
        self.sync_agents()
        self.ingest_spool()

    # ---- settings ----------------------------------------------------------
    def setting(self, key):
        r = self.db.one("SELECT value FROM settings WHERE key=?", (key,))
        return _j(r["value"], None) if r else DEFAULTS.get(key)

    def set_setting(self, key, value, actor="ui"):
        if key not in DEFAULTS:
            raise HQError(f"unknown setting {key}")
        if key == "additional_budget_usd" and float(value) > 0:
            self.db.audit(actor, "budget_raised", key, {"value": value})
        self.db.x("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))
        return value

    def concurrency_limit(self):
        lim = int(self.setting("concurrency_default"))
        cap = int(self.setting("concurrency_experimental_max") if self.setting("experimental_enabled")
                  else self.setting("concurrency_normal_max"))
        return max(1, min(lim, cap))

    # ---- agents ------------------------------------------------------------
    def sync_agents(self):
        for f in sorted(self.agents_dir.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            self.db.x("INSERT INTO agents VALUES(?,?,?,?,?,?,?) ON CONFLICT(agent_id) DO UPDATE SET "
                      "number=excluded.number,name=excluded.name,role=excluded.role,department=excluded.department,"
                      "status=excluded.status,definition=excluded.definition",
                      (d["agent_id"], d["number"], d["name"], d["role"], d["department"], d["status"], json.dumps(d)))

    def agent(self, agent_id):
        r = self.db.one("SELECT definition FROM agents WHERE agent_id=?", (agent_id,))
        return json.loads(r["definition"]) if r else None

    def agents(self):
        return [json.loads(r["definition"]) for r in self.db.q("SELECT definition FROM agents ORDER BY number")]

    # ---- projects ----------------------------------------------------------
    def create_project(self, name, category="Research", objective="", priority=3, data_class="internal"):
        if not name or not str(name).strip():
            raise HQError("project name required")
        if category not in CATEGORIES:
            raise HQError(f"category must be one of {CATEGORIES}")
        pid = uid("prj")
        self.db.x("INSERT INTO projects(project_id,name,category,objective,priority,data_class,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                  (pid, name.strip()[:200], category, objective[:4000], int(priority), data_class, now(), now()))
        self.db.audit("ui", "project_create", pid)
        return self.project(pid)

    def project(self, pid):
        p = self.db.one("SELECT * FROM projects WHERE project_id=?", (pid,))
        if not p:
            return None
        p["notes"] = _j(p["notes"], {})
        p["task_counts"] = {r["status"]: r["n"] for r in self.db.q(
            "SELECT status, COUNT(*) n FROM tasks WHERE project_id=? GROUP BY status", (pid,))}
        return p

    def projects(self):
        return [self.project(r["project_id"]) for r in self.db.q("SELECT project_id FROM projects ORDER BY created DESC")]

    # ---- tasks -------------------------------------------------------------
    def _task(self, r):
        if not r:
            return None
        for k in JSON_FIELDS:
            r[k] = _j(r[k], [] if k in ("required_caps", "authorized_files") else {})
        r["deps"] = [d["depends_on"] for d in self.db.q("SELECT depends_on FROM task_deps WHERE task_id=?", (r["task_id"],))]
        return r

    def task(self, tid):
        return self._task(self.db.one("SELECT * FROM tasks WHERE task_id=?", (tid,)))

    def tasks(self, project_id=None, status=None, agent=None, limit=500):
        sql, a = "SELECT * FROM tasks WHERE 1=1", []
        if project_id: sql += " AND project_id=?"; a.append(project_id)
        if status: sql += " AND status=?"; a.append(status)
        if agent: sql += " AND assigned_agent=?"; a.append(agent)
        sql += " ORDER BY created DESC LIMIT ?"; a.append(limit)
        return [self._task(r) for r in self.db.q(sql, a)]

    def create_task(self, title, project_id, description="", agent=None, priority=3, deps=(), exec_policy=None,
                    requires=None, data_class=None, acceptance="", approval_required=False, approval_reason=None,
                    est_cost_usd=0.0, executor="claude", executor_args=None, authorized_files=(), parent_task_id=None,
                    review_of=None, max_retries=None, idem_key=None, auto_accept=False, actor="ui"):
        if not title or not str(title).strip():
            raise HQError("title required")
        if not self.project(project_id):
            raise HQError("unknown project", 404)
        if idem_key:
            ex = self.db.one("SELECT task_id FROM tasks WHERE idem_key=?", (idem_key,))
            if ex:
                return self.task(ex["task_id"])
        ag = None
        if agent:
            ag = self.agent(agent)
            if not ag:
                raise HQError(f"unknown agent {agent}")
        if int(priority) not in (1, 2, 3, 4, 5):
            raise HQError("priority 1..5")
        pol = exec_policy or (ag["default_execution_policy"] if ag else "ANY_AVAILABLE")
        if pol not in POLICIES:
            raise HQError(f"exec_policy must be one of {POLICIES}")
        if executor not in ("claude", "script"):
            raise HQError("executor must be claude|script")
        depth = 0
        if parent_task_id:
            par = self.task(parent_task_id)
            if not par:
                raise HQError("unknown parent", 404)
            depth = par["depth"] + 1
            if depth > self.setting("max_delegation_depth"):
                raise HQError(f"max delegation depth {self.setting('max_delegation_depth')} exceeded")
        n = self.db.one("SELECT COUNT(*) n FROM tasks WHERE project_id=?", (project_id,))["n"]
        if n >= self.setting("max_tasks_per_project"):
            raise HQError("project task limit reached (runaway delegation guard)")
        for d in deps:
            t = self.db.one("SELECT project_id FROM tasks WHERE task_id=?", (d,))
            if not t:
                raise HQError(f"unknown dependency {d}")
        dc = data_class or (ag or {}).get("default_data_class") or self.project(project_id)["data_class"]
        req = dict((ag or {}).get("requires", {})); req.update(requires or {})
        reasons = []
        if approval_required: reasons.append(approval_reason or "requested")
        if float(est_cost_usd) > float(self.setting("additional_budget_usd")):
            reasons.append(f"estimated cost ${float(est_cost_usd):.2f} exceeds authorized budget ${float(self.setting('additional_budget_usd')):.2f}")
        if pol == "MANUAL_REVIEW_REQUIRED":
            reasons.append("policy MANUAL_REVIEW_REQUIRED")
        tid = uid("tsk")
        with self.db.tx() as db:
            db.x("INSERT INTO tasks(task_id,project_id,parent_task_id,depth,title,description,priority,assigned_agent,required_caps,"
                 "exec_policy,requires,data_class,executor,executor_args,status,acceptance,authorized_files,approval_required,"
                 "approval_reason,est_cost_usd,review_of,max_retries,idem_key,auto_accept,created) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (tid, project_id, parent_task_id, depth, title.strip()[:300], description[:20000], int(priority), agent,
                  json.dumps((ag or {}).get("required_capabilities", [])), pol, json.dumps(req), dc, executor,
                  json.dumps(executor_args or {}), "QUEUED", acceptance[:4000], json.dumps(list(authorized_files)),
                  1 if reasons else 0, "; ".join(reasons) or None, float(est_cost_usd), review_of,
                  self.setting("default_max_retries") if max_retries is None else int(max_retries),
                  idem_key, 1 if auto_accept else 0, now()))
            for d in deps:
                db.x("INSERT OR IGNORE INTO task_deps VALUES(?,?)", (tid, d))
            if reasons:
                db.x("INSERT INTO approvals VALUES(?,?,?,?,?,?,?)", (uid("apr"), tid, "PRE_EXECUTION", "; ".join(reasons), "PENDING", now(), None))
        self._ev("TaskCreated", task_id=tid, project_id=project_id, agent_id=agent, status="QUEUED", source="hq")
        self.db.audit(actor, "task_create", tid, {"title": title[:80], "agent": agent})
        self.schedule()
        return self.task(tid)

    def set_deps(self, tid, deps):
        t = self.task(tid)
        if not t:
            raise HQError("unknown task", 404)
        if t["status"] not in PRE_RUN:
            raise HQError("dependencies can only change before execution")
        for d in deps:
            if d == tid or self._reaches(d, tid):
                raise HQError("circular dependency rejected")
            if not self.db.one("SELECT 1 x FROM tasks WHERE task_id=?", (d,)):
                raise HQError(f"unknown dependency {d}")
        with self.db.tx() as db:
            db.x("DELETE FROM task_deps WHERE task_id=?", (tid,))
            for d in deps:
                db.x("INSERT INTO task_deps VALUES(?,?)", (tid, d))
        self.schedule()
        return self.task(tid)

    def _reaches(self, start, target, seen=None):
        seen = seen or set()
        if start == target:
            return True
        if start in seen:
            return False
        seen.add(start)
        return any(self._reaches(r["depends_on"], target, seen)
                   for r in self.db.q("SELECT depends_on FROM task_deps WHERE task_id=?", (start,)))

    def _set(self, tid, status, reason=None, **cols):
        sets = ["status=?", "status_reason=?"]; a = [status, reason]
        for k, v in cols.items():
            sets.append(f"{k}=?"); a.append(v)
        a.append(tid)
        self.db.x(f"UPDATE tasks SET {','.join(sets)} WHERE task_id=?", a)

    def _transition(self, t, status, reason=None, **cols):
        if t["status"] != status or t["status_reason"] != reason:
            self._set(t["task_id"], status, reason, **cols)
            if t["status"] != status:
                self._ev("TaskStatus", task_id=t["task_id"], project_id=t["project_id"], agent_id=t["assigned_agent"],
                         status=status, source="hq", meta={"from": t["status"], "reason": reason})

    # ---- router -------------------------------------------------------------
    @staticmethod
    def eligible(task, w):
        """Static capability check: could worker w ever run this task? Returns (ok, why)."""
        caps, env = w["caps"], w["env"]
        pol, req = task["exec_policy"], task["requires"]
        if pol == "LOCAL_ONLY" and env != "local": return False, "LOCAL_ONLY task, worker is cloud"
        if pol == "CLOUD_ONLY" and env != "cloud": return False, "CLOUD_ONLY task, worker is local"
        if task["data_class"] == "sensitive" and env != "local": return False, "sensitive data never routed to cloud"
        if req.get("local_files") and env != "local": return False, "needs local files"
        if req.get("windows") and caps.get("os") != "windows": return False, "needs Windows"
        if req.get("gpu") and not caps.get("gpu"): return False, "needs GPU"
        if req.get("vram_gb") and float(caps.get("vram_gb", 0)) < float(req["vram_gb"]): return False, f"needs {req['vram_gb']} GB VRAM"
        if req.get("autocad") and "autocad" not in caps.get("apps", []): return False, "needs AutoCAD"
        for tool in req.get("tools", []):
            if tool not in caps.get("tools", []) and tool not in caps.get("apps", []): return False, f"needs tool {tool}"
        if task["executor"] == "claude" and not caps.get("claude"): return False, "Claude Code not available on worker"
        if task["executor"] == "script" and task["executor_args"].get("script") not in caps.get("scripts", []):
            return False, "script not allowlisted on worker"
        return True, ""

    def worker_status(self, w):
        age = now() - (w["last_seen"] or 0)
        if w["revoked"]: return "REVOKED"
        if age <= self.setting("worker_online_s"): return "BUSY" if w["busy_jobs"] else "ONLINE"
        if age <= self.setting("worker_unreachable_s"): return "UNREACHABLE"
        return "OFFLINE"

    def workers(self):
        out = []
        for r in self.db.q("SELECT * FROM workers ORDER BY worker_id"):
            r["caps"] = _j(r["caps"], {}); r["info"] = _j(r["info"], {}); r.pop("token_hash", None)
            r["status"] = self.worker_status(r)
            r["age_s"] = round(now() - (r["last_seen"] or 0), 1) if r["last_seen"] else None
            out.append(r)
        return out

    def _wrows(self):
        ws = self.db.q("SELECT * FROM workers WHERE revoked=0")
        for w in ws:
            w["caps"] = _j(w["caps"], {}); w["info"] = _j(w["info"], {})
        return ws

    # ---- scheduler -----------------------------------------------------------
    def schedule(self):
        """Recompute derived pre-run states. Idempotent. Never touches RUNNING/finished tasks."""
        ws = self._wrows()
        for r in self.db.q("SELECT * FROM tasks WHERE status IN (%s)" % ",".join("'%s'" % s for s in PRE_RUN)):
            t = self._task(r)
            if t["status"] == "BLOCKED" and not (t["status_reason"] or "").startswith("auto:"):
                continue
            ag = self.agent(t["assigned_agent"]) if t["assigned_agent"] else None
            if ag and not ag["functional"]:
                self._transition(t, "BLOCKED", f"auto: agent {ag['name']} is NOT_CONFIGURED"); continue
            if t["approval_required"] and not t["approved"]:
                self._transition(t, "WAITING_FOR_APPROVAL", t["approval_reason"]); continue
            dstat = [self.db.one("SELECT status FROM tasks WHERE task_id=?", (d,))["status"] for d in t["deps"]]
            if any(s in ("FAILED", "CANCELLED") for s in dstat):
                self._transition(t, "BLOCKED", "auto: a dependency failed or was cancelled"); continue
            if any(s != "COMPLETED" for s in dstat):
                self._transition(t, "WAITING_FOR_DEPENDENCY", "waiting for " + ",".join(t["deps"])); continue
            elig = [w for w in ws if self.eligible(t, w)[0]]
            if not elig:
                if t["exec_policy"] == "CLOUD_ONLY":
                    self._transition(t, "BLOCKED", "auto: CLOUD_ONLY task but no cloud worker is enabled")
                else:
                    self._transition(t, "WAITING_FOR_PC", "no registered worker satisfies requirements")
                continue
            online = [w for w in elig if self.worker_status(w) in ("ONLINE", "BUSY")]
            if online:
                self._transition(t, "READY", None)
            else:
                self._transition(t, "WAITING_FOR_PC", "compatible worker offline: " + ",".join(w["worker_id"] for w in elig))

    # ---- workers / claim -------------------------------------------------------
    def register_worker(self, worker_id, token, env="local", caps=None):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{2,40}", worker_id or ""):
            raise HQError("bad worker id")
        self.db.x("INSERT INTO workers(worker_id,token_hash,env,caps,registered) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(worker_id) DO UPDATE SET token_hash=excluded.token_hash, revoked=0",
                  (worker_id, _hash(token), env, json.dumps(caps or {}), now()))
        self.db.audit("admin", "worker_register", worker_id, {"env": env})

    def revoke_worker(self, worker_id):
        self.db.x("UPDATE workers SET revoked=1 WHERE worker_id=?", (worker_id,))
        self.db.audit("admin", "worker_revoke", worker_id)

    def auth_worker(self, worker_id, token):
        w = self.db.one("SELECT * FROM workers WHERE worker_id=?", (worker_id,))
        if not w or w["revoked"] or not token or w["token_hash"] != _hash(token):
            return None
        w["caps"] = _j(w["caps"], {})
        return w

    def worker_heartbeat(self, w, caps, running_ids, info=None):
        prev = self.worker_status(w)
        self.db.x("UPDATE workers SET last_seen=?, caps=?, busy_jobs=?, info=? WHERE worker_id=?",
                  (now(), json.dumps(caps or w["caps"]), len(running_ids), json.dumps(info or {}), w["worker_id"]))
        if prev in ("OFFLINE", "UNREACHABLE") and w["last_seen"]:
            self._ev("WorkerReconnected", worker_id=w["worker_id"], source="hq")
            self.notify("worker_reconnected", f"Worker {w['worker_id']} reconnected", "", severity="info",
                        group=f"wk-{w['worker_id']}")
        elif not w["last_seen"]:
            self._ev("WorkerOnline", worker_id=w["worker_id"], source="hq")
        # reconcile with worker's own truth
        mine = {r["task_id"]: r for r in self.db.q("SELECT task_id,status FROM tasks WHERE worker_id=? AND status IN ('RUNNING','INTERRUPTED')", (w["worker_id"],))}
        for tid, r in mine.items():
            if r["status"] == "RUNNING" and tid not in running_ids:
                self._interrupt(tid, "worker no longer reports this task (restart/crash)")
            if r["status"] == "INTERRUPTED" and tid in running_ids:
                self._set(tid, "RUNNING", "resumed after reconnect", lease_expires=now() + self.setting("lease_s"))
        self.sweep()
        self.schedule()
        return {"ok": True, "cancel": [t for t in running_ids if (self.db.one("SELECT cancel_requested c FROM tasks WHERE task_id=?", (t,)) or {}).get("c")],
                "paused_until": self.setting("paused_until") if self.db.one("SELECT 1 x FROM settings WHERE key='paused_until'") else None}

    def sweep(self):
        for r in self.db.q("SELECT task_id,cancel_requested FROM tasks WHERE status='RUNNING' AND lease_expires<?", (now(),)):
            if r["cancel_requested"]:
                self._set(r["task_id"], "CANCELLED", "cancelled (lease expired)", finished=now())
            else:
                self._interrupt(r["task_id"], "lease expired: worker stopped reporting")
        for w in self.db.q("SELECT * FROM workers WHERE revoked=0 AND last_seen IS NOT NULL"):
            st = self.worker_status(w)
            key = f"wk-down-{w['worker_id']}"
            if st == "OFFLINE" and not self.db.one("SELECT 1 x FROM notifications WHERE group_key=? AND read=0", (key,)):
                self.notify("worker_disconnected", f"Worker {w['worker_id']} disconnected (cause unknown)",
                            "No heartbeat. Could be network, crash, sleep or shutdown.", severity="warn", group=key)

    def _interrupt(self, tid, why):
        t = self.task(tid)
        self.db.x("UPDATE task_runs SET ended=?, outcome='INTERRUPTED', error=? WHERE task_id=? AND ended IS NULL", (now(), why, tid))
        self._transition(t, "INTERRUPTED", why, retry_count=t["retry_count"] + 1, error=why)
        self.notify("task_interrupted", f"Task interrupted: {t['title']}", why, task_id=tid, severity="warn")

    def running_count(self):
        return self.db.one("SELECT COUNT(*) n FROM tasks WHERE status='RUNNING'")["n"]

    def claim(self, w):
        """Atomically hand the best eligible READY task to worker w (or None)."""
        self.sweep(); self.schedule()
        if self.setting("halt"):
            return {"task": None, "reason": "emergency halt active"}
        pu = self.db.one("SELECT value FROM settings WHERE key='paused_until'")
        if pu and float(json.loads(pu["value"])) > now():
            return {"task": None, "reason": "rate-limit pause active"}
        with self.db.tx() as db:
            if self.running_count() >= self.concurrency_limit():
                return {"task": None, "reason": "concurrency limit"}
            wd = dict(w); wd["caps"] = _j(w["caps"], {})
            local_online = any(x["env"] == "local" and self.worker_status(x) in ("ONLINE", "BUSY") for x in self._wrows())
            for r in db.q("SELECT * FROM tasks WHERE status='READY' ORDER BY priority ASC, created ASC"):
                t = self._task(r)
                if not self.eligible(t, wd)[0]:
                    continue
                if t["exec_policy"] == "LOCAL_PREFERRED" and wd["env"] != "local" and local_online:
                    continue
                if t["assigned_agent"]:
                    ag = self.agent(t["assigned_agent"])
                    n = db.one("SELECT COUNT(*) n FROM tasks WHERE status='RUNNING' AND assigned_agent=?", (t["assigned_agent"],))["n"]
                    if n >= ag.get("max_concurrent", 1):
                        continue
                run_id, inst = uid("run"), uid("inst")
                ws = f"{t['project_id']}/{t['task_id']}"
                db.x("UPDATE tasks SET status='RUNNING',status_reason=NULL,worker_id=?,lease_expires=?,started=?,workspace=?,error=NULL WHERE task_id=?",
                     (wd["worker_id"], now() + self.setting("lease_s"), now(), ws, t["task_id"]))
                db.x("INSERT INTO task_runs(run_id,task_id,worker_id,instance_id,started) VALUES(?,?,?,?,?)",
                     (run_id, t["task_id"], wd["worker_id"], inst, now()))
                break
            else:
                return {"task": None, "reason": "nothing ready"}
        t = self.task(t["task_id"])
        self._ev("TaskStarted", task_id=t["task_id"], project_id=t["project_id"], agent_id=t["assigned_agent"],
                 instance_id=inst, worker_id=wd["worker_id"], env=wd["env"], status="RUNNING", source="hq")
        self.notify("task_started", f"Task started: {t['title']}", f"agent {t['assigned_agent']} on {wd['worker_id']}", task_id=t["task_id"], severity="low")
        inputs = []
        for d in t["deps"] + ([t["review_of"]] if t["review_of"] else []):
            for dv in self.deliverables(d):
                inputs.append({"from_task": d, "path": dv["path"], "sha256": dv["sha256"]})
        return {"task": t, "run_id": run_id, "instance_id": inst, "agent": self.agent(t["assigned_agent"]) if t["assigned_agent"] else None,
                "inputs": inputs, "lease_s": self.setting("lease_s")}

    def task_heartbeat(self, w, tid, session_id=None):
        t = self.task(tid)
        if not t or t["worker_id"] != w["worker_id"]:
            raise HQError("not your task", 409)
        if t["status"] in ("RUNNING", "INTERRUPTED"):
            self._set(tid, "RUNNING", t["status_reason"], lease_expires=now() + self.setting("lease_s"))
        return {"cancel": bool(t["cancel_requested"]), "status": t["status"]}

    # ---- run completion -------------------------------------------------------
    def finish(self, w, tid, run_id, outcome):
        """Worker reports end of execution. NEVER produces COMPLETED: that needs human acceptance."""
        t = self.task(tid)
        if not t or t["worker_id"] != w["worker_id"]:
            raise HQError("not your task", 409)
        if t["status"] not in ("RUNNING", "INTERRUPTED"):
            return {"ok": False, "ignored": True, "status": t["status"]}   # duplicate / stale report: no effect
        run = self.db.one("SELECT * FROM task_runs WHERE run_id=? AND task_id=?", (run_id, tid))
        if not run:
            raise HQError("unknown run", 404)
        sid = outcome.get("session_id")
        self.db.x("UPDATE task_runs SET ended=?, outcome=?, error=?, session_id=COALESCE(?,session_id) WHERE run_id=?",
                  (now(), "OK" if outcome.get("ok") else ("CANCELLED" if outcome.get("cancelled") else "ERROR"),
                   (outcome.get("error") or "")[:2000] or None, sid, run_id))
        u = outcome.get("usage")
        if u:
            self.db.x("INSERT INTO usage VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (uid("use"), now(), sid, tid, t["assigned_agent"], t["project_id"], u.get("model"), u.get("input_tokens"),
                       u.get("output_tokens"), u.get("cache_read"), u.get("cache_create"), u.get("api_equiv_usd"), None,
                       "MEASURED", w["env"]))
        if outcome.get("rate_limited"):
            until = now() + float(outcome.get("retry_after_s") or 1800)
            self.db.x("INSERT OR REPLACE INTO settings VALUES('paused_until',?)", (json.dumps(until),))
            self._ev("RateLimit", task_id=tid, worker_id=w["worker_id"], status="PAUSED", source="worker")
            self.notify("usage_limit", "Usage limit reached: new executions paused", "Pending tasks are kept.", severity="warn", group="ratelimit")
            self._transition(t, "READY", "rate-limited; will resume after pause")
            return {"ok": True, "status": "READY"}
        if outcome.get("cancelled") or t["cancel_requested"]:
            self._transition(t, "CANCELLED", "cancelled on request", finished=now())
            return {"ok": True, "status": "CANCELLED"}
        if outcome.get("ok"):
            self._transition(t, "EXECUTION_FINISHED", "execution ended; deliverables not yet validated",
                             finished=now(), result_summary=(outcome.get("summary") or "")[:4000], error=None)
            self._ev("ExecutionFinished", task_id=tid, project_id=t["project_id"], agent_id=t["assigned_agent"], status="EXECUTION_FINISHED",
                     session_id=sid, worker_id=w["worker_id"], source="worker")
            for d in outcome.get("deliverables", []):
                try:
                    if d.get("content_b64") is not None: d = {**d, "path": self._store_uploaded(t, d.get("rel") or "", d["content_b64"])}
                    self.register_deliverable(tid, d["path"], d.get("sha256"), d.get("size"), w)
                except HQError: pass
            return {"ok": True, "status": self.validate_deliverables(tid)}
        err = (outcome.get("error") or "unknown error")[:2000]
        self._transition(t, "FAILED", err, finished=now(), error=err, retry_count=t["retry_count"] + 1)
        self._ev("TaskFailed", task_id=tid, project_id=t["project_id"], agent_id=t["assigned_agent"], status="FAILED", session_id=sid,
                 source="worker", meta={"error": err[:200]})
        self.notify("task_failed", f"Task failed: {t['title']}", err[:200], task_id=tid, severity="error")
        return {"ok": True, "status": "FAILED"}

    MAX_UPLOAD = 8_000_000

    def _store_uploaded(self, t, rel, b64):
        """Remote worker (separate machine): store uploaded deliverable bytes inside THIS control plane's task workspace."""
        import base64
        root = (home() / "workspaces" / (t["workspace"] or "")).resolve()
        dest = (root / rel).resolve()
        try: dest.relative_to(root)
        except ValueError:
            self.db.audit("hq", "upload_rejected_outside_workspace", t["task_id"], {"rel": rel[:200]}); raise HQError("bad deliverable path", 403)
        if not rel or len(b64) > self.MAX_UPLOAD * 4 // 3 + 8: raise HQError("deliverable too large or unnamed", 413)
        dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(base64.b64decode(b64))
        return str(dest)

    def register_deliverable(self, tid, path, sha256=None, size=None, w=None):
        t = self.task(tid)
        if not t:
            raise HQError("unknown task", 404)
        root = (home() / "workspaces" / (t["workspace"] or "")).resolve()
        p = Path(path).resolve()
        try:
            p.relative_to(root)
        except ValueError:
            self.db.audit("hq", "deliverable_rejected_outside_workspace", tid, {"path": str(path)[:200]})
            raise HQError("deliverable outside the task's authorized workspace", 403)
        if p.exists() and p.is_file():
            data = p.read_bytes(); sha256 = hashlib.sha256(data).hexdigest(); size = len(data)
        did = hashlib.sha1((tid + str(p)).encode()).hexdigest()[:12]
        self.db.x("INSERT OR REPLACE INTO deliverables VALUES(?,?,?,?,?,?,?,0)",
                  ("dlv-" + did, tid, t["project_id"], str(p), size, sha256, now()))
        self._ev("DeliverableRegistered", task_id=tid, project_id=t["project_id"], source="hq", meta={"name": p.name, "size": size})
        return {"deliverable_id": "dlv-" + did}

    def deliverables(self, tid=None, project_id=None):
        sql, a = "SELECT * FROM deliverables WHERE 1=1", []
        if tid: sql += " AND task_id=?"; a.append(tid)
        if project_id: sql += " AND project_id=?"; a.append(project_id)
        return self.db.q(sql + " ORDER BY created", a)

    def validate_deliverables(self, tid):
        t = self.task(tid)
        if t["status"] != "EXECUTION_FINISHED":
            return t["status"]
        if self.deliverables(tid):
            if t["auto_accept"] and t["data_class"] != "sensitive" and not t["review_of"]:
                self.accept(tid, actor="auto_accept"); return "COMPLETED"
            self._transition(t, "REVIEW_REQUIRED", "deliverables ready for CEO review")
            self.notify("review_required", f"Review required: {t['title']}", "", task_id=tid, severity="info")
            self.capture_plan(tid)
            return "REVIEW_REQUIRED"
        self._transition(t, "EXECUTION_FINISHED", "no deliverable registered - needs attention")
        return "EXECUTION_FINISHED"

    # ---- human actions -------------------------------------------------------
    def approve_execution(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] != "WAITING_FOR_APPROVAL":
            raise HQError("task is not waiting for approval", 409)
        self.db.x("UPDATE tasks SET approved=1 WHERE task_id=?", (tid,))
        self.db.x("UPDATE approvals SET state='APPROVED', decided=? WHERE task_id=? AND state='PENDING'", (now(), tid))
        self.db.audit(actor, "approve_execution", tid, {"reason": t["approval_reason"]})
        self.schedule(); return self.task(tid)

    def deny_execution(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] != "WAITING_FOR_APPROVAL":
            raise HQError("task is not waiting for approval", 409)
        self.db.x("UPDATE approvals SET state='DENIED', decided=? WHERE task_id=? AND state='PENDING'", (now(), tid))
        self._transition(t, "CANCELLED", "execution denied by CEO", finished=now())
        self.db.audit(actor, "deny_execution", tid); return self.task(tid)

    def accept(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] not in ("REVIEW_REQUIRED", "EXECUTION_FINISHED"):
            raise HQError("only a task awaiting review can be accepted", 409)
        self._transition(t, "COMPLETED", "accepted by " + actor, completed=now())
        self.db.x("UPDATE deliverables SET accepted=1 WHERE task_id=?", (tid,))
        self.db.audit(actor, "accept_result", tid)
        self._ev("TaskCompleted", task_id=tid, project_id=t["project_id"], agent_id=t["assigned_agent"], status="COMPLETED", source="hq")
        self.schedule()
        self._maybe_project_done(t["project_id"])
        return self.task(tid)

    def reject(self, tid, note="", actor="ui"):
        t = self.task(tid)
        if not t or t["status"] not in ("REVIEW_REQUIRED", "EXECUTION_FINISHED", "COMPLETED"):
            raise HQError("nothing to reject", 409)
        if t["retry_count"] + 1 > t["max_retries"]:
            self._transition(t, "FAILED", "rejected; retry limit reached: " + note[:200], error=note)
        else:
            desc = (t["description"] or "") + f"\n\n[CEO REVISION REQUEST]\n{note[:2000]}"
            self.db.x("UPDATE tasks SET description=?, retry_count=retry_count+1 WHERE task_id=?", (desc, tid))
            self._transition(t, "QUEUED", "reopened after rejection", completed=None, worker_id=None)
        self.db.audit(actor, "reject_result", tid, {"note": note[:200]})
        self.schedule(); return self.task(tid)

    def cancel(self, tid, actor="ui"):
        t = self.task(tid)
        if not t:
            raise HQError("unknown task", 404)
        if t["status"] in ("COMPLETED", "CANCELLED", "FAILED"):
            raise HQError("task already ended", 409)
        if t["status"] == "RUNNING":
            self.db.x("UPDATE tasks SET cancel_requested=1 WHERE task_id=?", (tid,))
            self._ev("CancelRequested", task_id=tid, source="ui"); return self.task(tid)
        self._transition(t, "CANCELLED", "cancelled by " + actor, finished=now())
        self.db.audit(actor, "cancel", tid); return self.task(tid)

    def retry(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] not in ("FAILED", "INTERRUPTED", "CANCELLED", "EXECUTION_FINISHED"):
            raise HQError("task cannot be retried from its current state", 409)
        if t["retry_count"] > t["max_retries"] or (t["status"] == "FAILED" and t["retry_count"] > t["max_retries"]):
            raise HQError(f"retry limit reached ({t['max_retries']})", 409)
        if t["status"] == "INTERRUPTED":
            ex = self.deliverables(tid)
            note = f" (previous run left {len(ex)} deliverable(s); verify before accepting)" if ex else ""
        else:
            note = ""
        self._transition(t, "QUEUED", "retry requested" + note, worker_id=None, cancel_requested=0, error=None)
        self.db.x("UPDATE tasks SET cancel_requested=0 WHERE task_id=?", (tid,))
        self.db.audit(actor, "retry", tid); self.schedule(); return self.task(tid)

    def reopen(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] != "COMPLETED":
            raise HQError("only COMPLETED tasks can be reopened", 409)
        self._transition(t, "QUEUED", "reopened by CEO", completed=None, worker_id=None)
        self.db.audit(actor, "reopen", tid); self.schedule(); return self.task(tid)

    def set_priority(self, tid, p):
        if int(p) not in (1, 2, 3, 4, 5):
            raise HQError("priority 1..5")
        self.db.x("UPDATE tasks SET priority=? WHERE task_id=?", (int(p), tid)); return self.task(tid)

    def request_review(self, tid, actor="ui"):
        t = self.task(tid)
        if not t or t["status"] not in ("REVIEW_REQUIRED", "EXECUTION_FINISHED", "COMPLETED"):
            raise HQError("task has no result to review yet", 409)
        qa = self.agent("qaqc-reviewer")
        if t["assigned_agent"] == "qaqc-reviewer":
            raise HQError("QA/QC cannot review its own work (independence rule)")
        return self.create_task(f"QA/QC review: {t['title']}", t["project_id"], agent="qaqc-reviewer", priority=t["priority"],
                                description=("Independently review the deliverables of the reviewed task (copied into inputs/). "
                                             "Re-derive key results yourself. Write review.md with findings classified CRITICAL/MAJOR/MINOR/"
                                             "UNVERIFIED_ASSUMPTION/MISSING_INFO and a final verdict line 'VERDICT: PASS|PASS_WITH_COMMENTS|FAIL'.\n\n"
                                             f"Acceptance criteria of the reviewed task:\n{t['acceptance']}"),
                                review_of=tid, data_class=t["data_class"], parent_task_id=None,
                                acceptance="review.md exists with classified findings and a VERDICT line", actor=actor)

    # ---- plans / goals ---------------------------------------------------------
    def plan_template(self, goal):
        """Deterministic, rule-based planner (NOT AI). Produces a proposal for CEO approval."""
        g = goal.lower()
        civil = any(k in g for k in ("ostds", "septic", "drain", "stormwater", "grading", "civil", "florida", "utilities"))
        dev = any(k in g for k in ("app", "aplicaci", "software", "calcul", "dashboard", "api", "herramienta", "tool"))
        auto = any(k in g for k in ("automat", "workflow", "script", "home assistant", "smartsheet"))
        tasks = []
        def add(key, title, agent, deps, acc, desc=None):
            tasks.append({"key": key, "title": title, "agent": agent, "depends_on": deps, "acceptance": acc, "description": desc or goal})
        if civil:
            add("method", "Define preliminary methodology and formulas (with cited sources)", "civil-engineer", [],
                "Methodology document lists every formula, input, unit, assumption and source; marked PRELIMINARY")
        if dev:
            add("build", "Build and test the application/tool", "software-developer", ["method"] if civil else [],
                "Runs locally, unit tests pass, README explains usage and limits")
        if auto and not dev:
            add("auto", "Design and run the authorized automation", "automation-engineer", [], "Workflow documented and executed with logged output")
        if not tasks:
            add("work", "Execute: " + goal[:80], "software-developer", [], "Deliverable matches the goal; assumptions listed")
        last = [t["key"] for t in tasks]
        add("qa", "Independent QA/QC review of all deliverables", "qaqc-reviewer", last,
            "review.md with classified findings and a verdict")
        return {"planner": "template-v1 (rule-based, not AI)",
                "project": {"name": goal[:70], "category": "DKK Engineering" if civil else ("Software Development" if dev else "Research"),
                            "objective": goal},
                "tasks": tasks,
                "risks": ["Engineering results are preliminary and need licensed-professional review"] if civil else [],
                "decisions_needed": ["Approve this plan before execution starts"]}

    def validate_plan(self, plan):
        if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
            raise HQError("plan must contain a non-empty tasks list")
        keys = set()
        for t in plan["tasks"]:
            for f in ("key", "title", "agent"):
                if not t.get(f): raise HQError(f"plan task missing '{f}'")
            if t["key"] in keys: raise HQError(f"duplicate key {t['key']}")
            keys.add(t["key"])
            if not self.agent(t["agent"]): raise HQError(f"plan references unknown agent {t['agent']}")
        if len(plan["tasks"]) > self.setting("max_tasks_per_project"):
            raise HQError("plan too large")
        graph = {t["key"]: list(t.get("depends_on", [])) for t in plan["tasks"]}
        for k, ds in graph.items():
            for d in ds:
                if d not in graph: raise HQError(f"unknown dependency '{d}' in plan")
        state = {}
        def visit(k):
            if state.get(k) == 1: raise HQError("circular dependency in plan")
            if state.get(k) == 2: return
            state[k] = 1
            for d in graph[k]: visit(d)
            state[k] = 2
        for k in graph: visit(k)
        return plan

    def propose_goal(self, goal, mode="template"):
        if not goal or len(goal.strip()) < 5:
            raise HQError("goal too short")
        if mode == "template":
            plan = self.validate_plan(self.plan_template(goal))
            p = self.create_project(plan["project"]["name"], plan["project"]["category"], goal)
            self._set_proposal(p["project_id"], plan)
            return self.project(p["project_id"])
        p = self.create_project(goal[:70], "Research", goal)
        sch = ('{"project":{"name":"","category":"one of %s","objective":""},"tasks":[{"key":"short-id","title":"","description":"",'
               '"agent":"one of: civil-engineer, software-developer, automation-engineer, qaqc-reviewer (other agents are NOT_CONFIGURED; do not use them)",'
               '"depends_on":["key"],"acceptance":"","exec_policy":"ANY_AVAILABLE","data_class":"internal|sensitive"}],"risks":[],"decisions_needed":[]}' % CATEGORIES)
        self.create_task("Plan: " + goal[:80], p["project_id"], agent="chief-of-staff", priority=1,
                         description=f"CEO goal:\n{goal}\n\nProduce plan.json (valid JSON only) with this schema:\n{sch}\n"
                                     "Rules: <= 8 tasks; always end with a qaqc-reviewer task depending on all work tasks; "
                                     "mark engineering outputs PRELIMINARY; only use the listed agents; use sensitive data_class for financial/personal material.",
                         acceptance="plan.json is valid and follows the schema", executor="claude")
        return self.project(p["project_id"])

    def _set_proposal(self, pid, plan):
        p = self.project(pid); n = p["notes"]; n["proposal"] = plan
        self.db.x("UPDATE projects SET notes=?, status='PLAN_PROPOSED', updated=? WHERE project_id=?", (json.dumps(n), now(), pid))

    def capture_plan(self, tid):
        """If a Chief of Staff task produced plan.json, validate and attach it as the project's proposal."""
        t = self.task(tid)
        if not t or t["assigned_agent"] != "chief-of-staff":
            return
        for d in self.deliverables(tid):
            if Path(d["path"]).name == "plan.json":
                try:
                    plan = self.validate_plan(json.loads(Path(d["path"]).read_text(encoding="utf-8")))
                    plan["planner"] = "chief-of-staff (Claude)"
                    self._set_proposal(t["project_id"], plan)
                except Exception as e:
                    self.db.audit("hq", "plan_invalid", tid, {"error": str(e)[:200]})

    def approve_plan(self, pid, actor="ui"):
        p = self.project(pid)
        if not p or "proposal" not in p["notes"]:
            raise HQError("no proposal to approve", 409)
        if p["status"] == "ACTIVE" and p["notes"].get("plan_approved"):
            raise HQError("plan already approved", 409)
        plan = self.validate_plan(p["notes"]["proposal"])
        ids = {}
        for t in plan["tasks"]:
            ids[t["key"]] = self.create_task(
                t["title"], pid, description=t.get("description", ""), agent=t["agent"], deps=[ids[d] for d in t.get("depends_on", [])],
                acceptance=t.get("acceptance", ""), exec_policy=t.get("exec_policy") if t.get("exec_policy") in POLICIES else None,
                data_class=t.get("data_class") if t.get("data_class") in ("public", "internal", "sensitive") else None,
                idem_key=f"{pid}:{t['key']}", actor=actor)["task_id"]
        n = p["notes"]; n["plan_approved"] = True
        self.db.x("UPDATE projects SET notes=?, status='ACTIVE', updated=? WHERE project_id=?", (json.dumps(n), now(), pid))
        self.db.audit(actor, "plan_approved", pid, {"tasks": len(ids)})
        return {"project": self.project(pid), "tasks": [self.task(i) for i in ids.values()]}

    def _maybe_project_done(self, pid):
        left = self.db.one("SELECT COUNT(*) n FROM tasks WHERE project_id=? AND status NOT IN ('COMPLETED','CANCELLED')", (pid,))["n"]
        total = self.db.one("SELECT COUNT(*) n FROM tasks WHERE project_id=?", (pid,))["n"]
        if total and left == 0:
            self.db.x("UPDATE projects SET status='COMPLETED', updated=? WHERE project_id=? AND status='ACTIVE'", (now(), pid))
            self.notify("project_completed", "Project completed", pid, severity="info")

    def export_project(self, pid):
        p = self.project(pid)
        if not p: raise HQError("unknown project", 404)
        L = [f"# {p['name']}", f"*{p['category']} · {p['status']}*", "", p["objective"] or "", "", "## Tasks"]
        for t in reversed(self.tasks(project_id=pid)):
            L.append(f"- **{t['status']}** `{t['task_id']}` {t['title']} — {t['assigned_agent'] or 'unassigned'} (retries {t['retry_count']})")
            for d in self.deliverables(t["task_id"]):
                L.append(f"  - deliverable: {Path(d['path']).name} sha256:{(d['sha256'] or '')[:12]} {'ACCEPTED' if d['accepted'] else 'unreviewed'}")
        L += ["", "## Audit"] + [f"- {time.strftime('%Y-%m-%d %H:%M', time.localtime(a['ts']))} {a['actor']} {a['action']} {a['target']}"
                                  for a in self.db.q("SELECT * FROM audit WHERE target LIKE ? ORDER BY seq", (pid + "%",))]
        return "\n".join(L)

    # ---- events ---------------------------------------------------------------
    def _ev(self, type_, **kw):
        meta = kw.pop("meta", None)
        self.db.x("INSERT OR IGNORE INTO events(event_id,dedup_key,ts,type,agent_id,instance_id,session_id,task_id,project_id,env,worker_id,status,source,managed,meta) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (uid("evt"), uid("dk"), now(), type_, kw.get("agent_id"), kw.get("instance_id"), kw.get("session_id"), kw.get("task_id"),
                   kw.get("project_id"), kw.get("env"), kw.get("worker_id"), kw.get("status"), kw.get("source", "hq"),
                   1 if kw.get("task_id") else 0, json.dumps(meta or {})))

    def ingest_event(self, ev):
        """Append-only, deduplicated. Returns True if newly stored."""
        if not isinstance(ev, dict) or not ev.get("type"):
            raise HQError("bad event")
        dk = ev.get("dedup_key") or hashlib.sha1(json.dumps(ev, sort_keys=True, default=str).encode()).hexdigest()
        meta = {k: v for k, v in (ev.get("meta") or {}).items() if k not in ("prompt", "tool_response", "last_assistant_message")}
        cur = self.db.x("INSERT OR IGNORE INTO events(event_id,dedup_key,ts,type,agent_id,instance_id,session_id,task_id,project_id,env,worker_id,status,source,managed,meta) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (uid("evt"), dk, float(ev.get("ts") or now()), str(ev["type"])[:40], ev.get("agent_id"), ev.get("instance_id"), ev.get("session_id"),
                         ev.get("task_id"), ev.get("project_id"), ev.get("env"), ev.get("worker_id"), ev.get("status"),
                         ev.get("source", "hook"), 1 if ev.get("managed") else 0, json.dumps(meta)[:4000]))
        if cur.rowcount == 0:
            return False
        self._apply_event(ev, meta)
        return True

    def _apply_event(self, ev, meta):
        sid, typ, ts = ev.get("session_id"), ev["type"], float(ev.get("ts") or now())
        if not sid:
            return
        s = self.db.one("SELECT * FROM sessions WHERE session_id=?", (sid,))
        if not s:
            self.db.x("INSERT INTO sessions(session_id,agent_id,instance_id,task_id,worker_id,managed,state,started,last_activity,cwd) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (sid, ev.get("agent_id"), ev.get("instance_id"), ev.get("task_id"), ev.get("worker_id"), 1 if ev.get("managed") else 0,
                       "ACTIVE", ts, ts, meta.get("cwd")))
        if typ == "SessionEnd":
            self.db.x("UPDATE sessions SET state='ENDED', ended=?, end_reason=?, last_activity=? WHERE session_id=?", (ts, meta.get("reason"), ts, sid))
        elif typ == "Stop":
            self.db.x("UPDATE sessions SET state='IDLE', last_activity=? WHERE session_id=?", (ts, sid))
        else:
            self.db.x("UPDATE sessions SET state=CASE WHEN state='ENDED' THEN state ELSE 'ACTIVE' END, last_activity=?, "
                      "model=COALESCE(?,model), tool_count=tool_count+? WHERE session_id=?",
                      (ts, meta.get("model"), 1 if typ == "PostToolUse" else 0, sid))
        if typ == "SessionStart" and ev.get("task_id"):
            self.db.x("UPDATE task_runs SET session_id=? WHERE task_id=? AND ended IS NULL AND session_id IS NULL", (sid, ev["task_id"]))
        if typ == "SubagentStart" and meta.get("agent_id"):
            self.db.x("INSERT OR IGNORE INTO subagents VALUES(?,?,?,?,NULL)", (meta["agent_id"], sid, meta.get("agent_type"), ts))
        if typ == "SubagentStop" and meta.get("agent_id"):
            self.db.x("UPDATE subagents SET ended=? WHERE sub_id=?", (ts, meta["agent_id"]))
        if typ == "PermissionRequest" and ev.get("managed"):
            self.notify("approval_required", "Agent is waiting for a permission", str(meta.get("tool_name", "")), task_id=ev.get("task_id"), severity="warn", group="perm-" + str(ev.get("task_id")))

    def ingest_spool(self):
        f = home() / "spool" / "events.jsonl"
        if not f.exists():
            return 0
        tmp = f.with_suffix(".ingesting")
        try:
            os.replace(f, tmp)
        except OSError:
            return 0
        n = 0
        for line in tmp.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                n += 1 if self.ingest_event(json.loads(line)) else 0
            except Exception:
                pass
        tmp.unlink(missing_ok=True)
        return n

    def events(self, after=0, limit=200, task_id=None, session_id=None):
        sql, a = "SELECT * FROM events WHERE seq>?", [after]
        if task_id: sql += " AND task_id=?"; a.append(task_id)
        if session_id: sql += " AND session_id=?"; a.append(session_id)
        rows = self.db.q(sql + " ORDER BY seq ASC LIMIT ?", a + [limit])
        for r in rows: r["meta"] = _j(r["meta"], {})
        return rows

    def recent_events(self, limit=60):
        rows = self.db.q("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit,))
        for r in rows: r["meta"] = _j(r["meta"], {})
        return rows

    # ---- notifications -----------------------------------------------------------
    def notify(self, kind, title, body="", task_id=None, severity="info", group=None):
        group = group or f"{kind}:{task_id or ''}"
        ex = self.db.one("SELECT notif_id FROM notifications WHERE group_key=? AND read=0 AND ts>?", (group, now() - 300))
        if ex:
            self.db.x("UPDATE notifications SET count=count+1, ts=? WHERE notif_id=?", (now(), ex["notif_id"])); return ex["notif_id"]
        nid = uid("ntf")
        self.db.x("INSERT INTO notifications VALUES(?,?,?,?,?,?,?,1,0,?)", (nid, now(), kind, title[:200], body[:500], task_id, group, severity))
        return nid

    def notifications(self, unread_only=False):
        return self.db.q("SELECT * FROM notifications" + (" WHERE read=0" if unread_only else "") + " ORDER BY ts DESC LIMIT 100")

    # ---- live views ------------------------------------------------------------------
    def agent_states(self):
        out = {}
        online = [w for w in self._wrows() if self.worker_status(w) in ("ONLINE", "BUSY")]
        for a in self.agents():
            aid = a["agent_id"]; st, env, task = "AVAILABLE", None, None
            if not a["functional"]:
                out[aid] = {"state": "NOT_CONFIGURED", "task": None}; continue
            r = self.db.one("SELECT t.*, w.env wenv FROM tasks t LEFT JOIN workers w ON w.worker_id=t.worker_id WHERE t.assigned_agent=? AND t.status='RUNNING' ORDER BY started DESC", (aid,))
            if r:
                st = "COLLABORATING" if r["review_of"] else "WORKING"; env = r["wenv"]; task = r["task_id"]
            else:
                for status, s in (("WAITING_FOR_APPROVAL", "WAITING_FOR_APPROVAL"), ("BLOCKED", "BLOCKED"), ("FAILED", "FAILED"),
                                  ("WAITING_FOR_PC", "WAITING_FOR_PC"), ("REVIEW_REQUIRED", "COMPLETED")):
                    r = self.db.one("SELECT task_id FROM tasks WHERE assigned_agent=? AND status=? ORDER BY created DESC", (aid, status))
                    if r: st, task = s, r["task_id"]; break
                if st == "AVAILABLE" and not any(self.eligible({"exec_policy": a["default_execution_policy"], "requires": a["requires"], "data_class": a["default_data_class"],
                                                                   "executor": "claude", "executor_args": {}}, w)[0] for w in online):
                    st = "OFFLINE"
            subs = self.db.one("SELECT COUNT(*) n FROM subagents s JOIN sessions x ON x.session_id=s.session_id WHERE s.ended IS NULL AND x.agent_id=?", (aid,))["n"]
            out[aid] = {"state": st, "task": task, "env": env, "active_subagents": subs}
        return out

    def overview(self):
        self.sweep(); self.schedule()
        ag = self.agents(); st = self.agent_states()
        by = {r["status"]: r["n"] for r in self.db.q("SELECT status, COUNT(*) n FROM tasks GROUP BY status")}
        ws = self.workers()
        usage = self.db.one("SELECT COUNT(*) n, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o, COALESCE(SUM(api_equiv_usd),0) c FROM usage")
        return {
            "agents_total": len(ag), "agents_configured": sum(1 for a in ag if a["functional"]),
            "agents_available": sum(1 for s in st.values() if s["state"] == "AVAILABLE"),
            "agents_running": sum(1 for s in st.values() if s["state"] in ("WORKING", "COLLABORATING")),
            "agents_blocked": sum(1 for s in st.values() if s["state"] in ("BLOCKED", "FAILED")),
            "workers": ws, "workers_offline": sum(1 for w in ws if w["status"] in ("OFFLINE", "UNREACHABLE")),
            "tasks": by, "tasks_pending": sum(by.get(k, 0) for k in ("QUEUED", "READY", "WAITING_FOR_PC", "WAITING_FOR_DEPENDENCY")),
            "approvals_pending": self.db.one("SELECT COUNT(*) n FROM approvals WHERE state='PENDING'")["n"] + by.get("REVIEW_REQUIRED", 0),
            "projects_active": self.db.one("SELECT COUNT(*) n FROM projects WHERE status IN ('ACTIVE','PLAN_PROPOSED')")["n"],
            "concurrency": {"limit": self.concurrency_limit(), "running": self.running_count()},
            "usage": {"runs_measured": usage["n"], "input_tokens": usage["i"], "output_tokens": usage["o"],
                      "api_equivalent_usd": round(usage["c"], 4), "actually_billed_usd": "UNAVAILABLE",
                      "note": "API-equivalent is a list-price estimate, NOT a charge on your subscription."},
            "budget_usd": self.setting("additional_budget_usd"),
            "paused_until": (lambda r: json.loads(r["value"]) if r and json.loads(r["value"]) > now() else None)(self.db.one("SELECT value FROM settings WHERE key='paused_until'")),
            "power_mode": self.setting("power_mode"), "unread": self.db.one("SELECT COUNT(*) n FROM notifications WHERE read=0")["n"],
        }
