import json, sqlite3, threading, time, uuid
from .config import home

SCHEMA = """
PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS agents(agent_id TEXT PRIMARY KEY, number INT, name TEXT, role TEXT, department TEXT,
  status TEXT, definition TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(project_id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT, objective TEXT,
  status TEXT DEFAULT 'ACTIVE', priority INT DEFAULT 3, data_class TEXT DEFAULT 'internal', created REAL, updated REAL,
  notes TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects, parent_task_id TEXT,
  depth INT DEFAULT 0, title TEXT NOT NULL, description TEXT, priority INT DEFAULT 3, assigned_agent TEXT,
  required_caps TEXT DEFAULT '[]', exec_policy TEXT DEFAULT 'ANY_AVAILABLE', requires TEXT DEFAULT '{}',
  data_class TEXT DEFAULT 'internal', executor TEXT DEFAULT 'claude', executor_args TEXT DEFAULT '{}',
  status TEXT NOT NULL, status_reason TEXT, acceptance TEXT, authorized_files TEXT DEFAULT '[]',
  approval_required INT DEFAULT 0, approval_reason TEXT, approved INT DEFAULT 0,
  est_cost_usd REAL DEFAULT 0, review_of TEXT, auto_accept INT DEFAULT 0,
  retry_count INT DEFAULT 0, max_retries INT DEFAULT 2, cancel_requested INT DEFAULT 0,
  worker_id TEXT, lease_expires REAL, workspace TEXT, idem_key TEXT UNIQUE,
  created REAL, started REAL, finished REAL, completed REAL, error TEXT, result_summary TEXT);
CREATE TABLE IF NOT EXISTS task_deps(task_id TEXT, depends_on TEXT, PRIMARY KEY(task_id, depends_on));
CREATE TABLE IF NOT EXISTS task_runs(run_id TEXT PRIMARY KEY, task_id TEXT, worker_id TEXT, instance_id TEXT,
  session_id TEXT, started REAL, ended REAL, outcome TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE, dedup_key TEXT UNIQUE,
  ts REAL, type TEXT, agent_id TEXT, instance_id TEXT, session_id TEXT, task_id TEXT, project_id TEXT, env TEXT,
  worker_id TEXT, status TEXT, source TEXT, managed INT DEFAULT 0, meta TEXT);
CREATE INDEX IF NOT EXISTS ev_task ON events(task_id); CREATE INDEX IF NOT EXISTS ev_sess ON events(session_id);
CREATE TABLE IF NOT EXISTS sessions(session_id TEXT PRIMARY KEY, agent_id TEXT, instance_id TEXT, task_id TEXT,
  worker_id TEXT, managed INT, state TEXT, started REAL, last_activity REAL, ended REAL, end_reason TEXT,
  model TEXT, tool_count INT DEFAULT 0, cwd TEXT);
CREATE TABLE IF NOT EXISTS subagents(sub_id TEXT PRIMARY KEY, session_id TEXT, agent_type TEXT, started REAL, ended REAL);
CREATE TABLE IF NOT EXISTS workers(worker_id TEXT PRIMARY KEY, token_hash TEXT, env TEXT, caps TEXT, last_seen REAL,
  busy_jobs INT DEFAULT 0, info TEXT DEFAULT '{}', registered REAL, revoked INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS deliverables(deliverable_id TEXT PRIMARY KEY, task_id TEXT, project_id TEXT, path TEXT,
  size INT, sha256 TEXT, created REAL, accepted INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS approvals(approval_id TEXT PRIMARY KEY, task_id TEXT, kind TEXT, reason TEXT,
  state TEXT DEFAULT 'PENDING', created REAL, decided REAL);
CREATE TABLE IF NOT EXISTS notifications(notif_id TEXT PRIMARY KEY, ts REAL, kind TEXT, title TEXT, body TEXT,
  task_id TEXT, group_key TEXT, count INT DEFAULT 1, read INT DEFAULT 0, severity TEXT DEFAULT 'info');
CREATE TABLE IF NOT EXISTS usage(usage_id TEXT PRIMARY KEY, ts REAL, session_id TEXT, task_id TEXT, agent_id TEXT,
  project_id TEXT, model TEXT, input_tokens INT, output_tokens INT, cache_read INT, cache_create INT,
  api_equiv_usd REAL, billed_usd REAL, measure TEXT DEFAULT 'MEASURED', env TEXT);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
"""


def now() -> float:
    return time.time()


def uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


class DB:
    """Thread-safe SQLite wrapper (one connection, serialized writes). The ONLY authority for task state."""

    def __init__(self, path=None):
        self.path = str(path or (home() / "alihq.db"))
        self.lock = threading.RLock()
        self.c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)
        self.c.execute("INSERT OR IGNORE INTO meta VALUES('schema_version','1')")

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql, args=()):
        with self.lock:
            return self.c.execute(sql, args)

    def tx(self):
        return _Tx(self)

    def audit(self, actor, action, target="", detail=None):
        self.x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)",
               (now(), actor, action, target, json.dumps(detail or {})[:2000]))


class _Tx:
    def __init__(self, db): self.db = db
    def __enter__(self):
        self.db.lock.acquire(); self.db.c.execute("BEGIN IMMEDIATE"); return self.db
    def __exit__(self, et, ev, tb):
        try:
            self.db.c.execute("ROLLBACK" if et else "COMMIT")
        finally:
            self.db.lock.release()
