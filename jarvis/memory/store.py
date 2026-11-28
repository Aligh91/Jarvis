"""Persistent local memory (SQLite, WAL mode).

Tables: conversations, messages, facts, reminders, tasks, pending_actions,
audit (hash-chained, tamper-evident), doc_files + doc_fts (FTS5 full-text
index of document contents).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from jarvis.config import data_dir
from jarvis.security.injection import redact_secrets

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS conversations(
  id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
  role TEXT, content TEXT, meta TEXT, created_at REAL
);
CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, value TEXT, source TEXT,
  created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS reminders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, due_at REAL, status TEXT DEFAULT 'pending',
  created_at REAL
);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, kind TEXT, title TEXT, status TEXT, progress REAL DEFAULT 0,
  result TEXT, error TEXT, created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS pending_actions(
  id TEXT PRIMARY KEY, tool TEXT, args TEXT, conversation_id TEXT, origin TEXT,
  summary TEXT, reason TEXT, status TEXT, created_at REAL, expires_at REAL
);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tool TEXT, args TEXT, decision TEXT,
  outcome TEXT, origin TEXT, details TEXT, prev_hash TEXT, hash TEXT
);
CREATE TABLE IF NOT EXISTS doc_files(
  path TEXT PRIMARY KEY, mtime REAL, size INTEGER, ext TEXT, indexed_at REAL
);
CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(path UNINDEXED, name, content, tokenize='unicode61 remove_diacritics 2');
"""


def _now() -> float:
    return time.time()


class MemoryStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "jarvis.db")
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _q(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params))

    def _x(self, sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    # ---------------------------------------------------------------- chats
    def create_conversation(self, title: str = "Nueva conversación") -> str:
        cid = uuid.uuid4().hex[:16]
        self._x("INSERT INTO conversations VALUES(?,?,?,?)", (cid, title, _now(), _now()))
        return cid

    def ensure_conversation(self, cid: str | None, title_hint: str = "") -> str:
        if cid and self._q("SELECT 1 FROM conversations WHERE id=?", (cid,)):
            return cid
        title = (title_hint.strip()[:60] or "Nueva conversación")
        new = self.create_conversation(title)
        return new

    def add_message(self, cid: str, role: str, content: str, meta: dict | None = None) -> int:
        cur = self._x(
            "INSERT INTO messages(conversation_id, role, content, meta, created_at) VALUES(?,?,?,?,?)",
            (cid, role, content, json.dumps(meta or {}, ensure_ascii=False, default=str), _now()),
        )
        self._x("UPDATE conversations SET updated_at=? WHERE id=?", (_now(), cid))
        return int(cur.lastrowid)

    def messages(self, cid: str, limit: int = 200) -> list[dict]:
        rows = self._q(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (cid, limit),
        )
        return [
            {"id": r["id"], "role": r["role"], "content": r["content"], "meta": json.loads(r["meta"] or "{}"),
             "created_at": r["created_at"]}
            for r in rows
        ]

    def conversations(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,))]

    def delete_conversation(self, cid: str) -> None:
        self._x("DELETE FROM messages WHERE conversation_id=?", (cid,))
        self._x("DELETE FROM conversations WHERE id=?", (cid,))

    def last_attachment(self, cid: str, kinds: tuple[str, ...] = ()) -> str | None:
        for m in reversed(self.messages(cid, 100)):
            for att in reversed(m["meta"].get("attachments", []) or []):
                if not kinds or Path(att).suffix.lower() in kinds:
                    return att
        return None

    # ---------------------------------------------------------------- facts
    def remember(self, key: str, value: str, source: str = "user") -> None:
        key = key.strip().lower()[:200]
        self._x(
            "INSERT INTO facts(key,value,source,created_at,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value.strip(), source, _now(), _now()),
        )

    def facts(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM facts ORDER BY updated_at DESC LIMIT ?", (limit,))]

    def forget(self, fact_id: int) -> None:
        self._x("DELETE FROM facts WHERE id=?", (fact_id,))

    def search_facts(self, text: str, limit: int = 8) -> list[dict]:
        words = [w for w in text.lower().split() if len(w) > 3][:8]
        if not words:
            return self.facts(limit)
        clause = " OR ".join(["key LIKE ? OR value LIKE ?"] * len(words))
        params: list[Any] = []
        for w in words:
            params += [f"%{w}%", f"%{w}%"]
        rows = self._q(f"SELECT * FROM facts WHERE {clause} ORDER BY updated_at DESC LIMIT ?", params + [limit])
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ reminders
    def add_reminder(self, text: str, due_at: float) -> int:
        cur = self._x("INSERT INTO reminders(text,due_at,status,created_at) VALUES(?,?, 'pending', ?)",
                      (text, due_at, _now()))
        return int(cur.lastrowid)

    def reminders(self, status: str | None = None) -> list[dict]:
        if status:
            return [dict(r) for r in self._q("SELECT * FROM reminders WHERE status=? ORDER BY due_at", (status,))]
        return [dict(r) for r in self._q("SELECT * FROM reminders ORDER BY due_at DESC LIMIT 200")]

    def due_reminders(self, now: float | None = None) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM reminders WHERE status='pending' AND due_at<=?",
                                         (now or _now(),))]

    def set_reminder_status(self, rid: int, status: str) -> None:
        self._x("UPDATE reminders SET status=? WHERE id=?", (status, rid))

    def delete_reminder(self, rid: int) -> None:
        self._x("DELETE FROM reminders WHERE id=?", (rid,))

    # ----------------------------------------------------------------- tasks
    def upsert_task(self, tid: str, **fields: Any) -> None:
        existing = self._q("SELECT id FROM tasks WHERE id=?", (tid,))
        if "result" in fields and not isinstance(fields["result"], (str, type(None))):
            fields["result"] = json.dumps(fields["result"], ensure_ascii=False, default=str)
        fields["updated_at"] = _now()
        if existing:
            sets = ", ".join(f"{k}=?" for k in fields)
            self._x(f"UPDATE tasks SET {sets} WHERE id=?", list(fields.values()) + [tid])
        else:
            fields.setdefault("created_at", _now())
            cols = ["id"] + list(fields)
            self._x(f"INSERT INTO tasks({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                    [tid] + list(fields.values()))

    def tasks(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))]

    # ------------------------------------------------------- pending actions
    def add_pending(self, tool: str, args: dict, cid: str | None, origin: str, summary: str, reason: str,
                    ttl: float) -> str:
        aid = uuid.uuid4().hex[:12]
        self._x("INSERT INTO pending_actions VALUES(?,?,?,?,?,?,?,?,?,?)",
                (aid, tool, json.dumps(args, ensure_ascii=False, default=str), cid, origin, summary, reason,
                 "pending", _now(), _now() + ttl))
        return aid

    def get_pending(self, aid: str) -> dict | None:
        rows = self._q("SELECT * FROM pending_actions WHERE id=?", (aid,))
        if not rows:
            return None
        d = dict(rows[0])
        d["args"] = json.loads(d["args"])
        return d

    def list_pending(self, cid: str | None = None) -> list[dict]:
        self._x("UPDATE pending_actions SET status='expired' WHERE status='pending' AND expires_at<?", (_now(),))
        if cid:
            rows = self._q("SELECT * FROM pending_actions WHERE status='pending' AND conversation_id=? "
                           "ORDER BY created_at", (cid,))
        else:
            rows = self._q("SELECT * FROM pending_actions WHERE status='pending' ORDER BY created_at")
        out = []
        for r in rows:
            d = dict(r)
            d["args"] = json.loads(d["args"])
            out.append(d)
        return out

    def set_pending_status(self, aid: str, status: str) -> bool:
        cur = self._x("UPDATE pending_actions SET status=? WHERE id=? AND status='pending'", (status, aid))
        return cur.rowcount > 0

    def cancel_all_pending(self) -> int:
        return self._x("UPDATE pending_actions SET status='cancelled' WHERE status='pending'").rowcount

    # ----------------------------------------------------------------- audit
    def audit(self, tool: str, args: dict, decision: str, outcome: str, origin: str, details: str = "") -> None:
        with self._lock:
            prev = self._q("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
            prev_hash = prev[0]["hash"] if prev else "GENESIS"
            ts = _now()
            args_s = redact_secrets(json.dumps(args, ensure_ascii=False, default=str))[:4000]
            details = redact_secrets(details or "")[:4000]
            h = hashlib.sha256(
                f"{prev_hash}|{ts}|{tool}|{args_s}|{decision}|{outcome}|{origin}|{details}".encode()
            ).hexdigest()
            self._x("INSERT INTO audit(ts,tool,args,decision,outcome,origin,details,prev_hash,hash) "
                    "VALUES(?,?,?,?,?,?,?,?,?)", (ts, tool, args_s, decision, outcome, origin, details, prev_hash, h))

    def audit_log(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        prev_hash = "GENESIS"
        for r in self._q("SELECT * FROM audit ORDER BY id"):
            h = hashlib.sha256(
                f"{prev_hash}|{r['ts']}|{r['tool']}|{r['args']}|{r['decision']}|{r['outcome']}|{r['origin']}|"
                f"{r['details']}".encode()
            ).hexdigest()
            if r["prev_hash"] != prev_hash or r["hash"] != h:
                return False, r["id"]
            prev_hash = h
        return True, None

    # ------------------------------------------------------------ doc index
    def doc_needs_index(self, path: str, mtime: float, size: int) -> bool:
        rows = self._q("SELECT mtime,size FROM doc_files WHERE path=?", (path,))
        return not rows or rows[0]["mtime"] != mtime or rows[0]["size"] != size

    def index_doc(self, path: str, name: str, content: str, mtime: float, size: int, ext: str) -> None:
        with self._lock:
            self._x("DELETE FROM doc_fts WHERE path=?", (path,))
            self._x("INSERT INTO doc_fts(path,name,content) VALUES(?,?,?)", (path, name, content))
            self._x("INSERT OR REPLACE INTO doc_files VALUES(?,?,?,?,?)", (path, mtime, size, ext, _now()))

    def remove_doc(self, path: str) -> None:
        self._x("DELETE FROM doc_fts WHERE path=?", (path,))
        self._x("DELETE FROM doc_files WHERE path=?", (path,))

    def indexed_paths(self) -> list[str]:
        return [r["path"] for r in self._q("SELECT path FROM doc_files")]

    def search_docs(self, query: str, limit: int = 20) -> list[dict]:
        fts_q = _fts_query(query)
        if not fts_q:
            return []
        rows = self._q(
            "SELECT path, name, snippet(doc_fts, 2, '«', '»', ' … ', 18) AS snip, bm25(doc_fts) AS score "
            "FROM doc_fts WHERE doc_fts MATCH ? ORDER BY score LIMIT ?",
            (fts_q, limit),
        )
        return [{"path": r["path"], "name": r["name"], "snippet": r["snip"], "score": r["score"]} for r in rows]

    def doc_count(self) -> int:
        return int(self._q("SELECT COUNT(*) AS n FROM doc_files")[0]["n"])


def _fts_query(query: str) -> str:
    """Build a safe FTS5 query: the whole phrase OR all tokens (AND)."""
    tokens = [t for t in "".join(c if c.isalnum() or c in "-." else " " for c in query).split() if t]
    if not tokens:
        return ""
    quoted = ['"' + t.replace('"', "") + '"' for t in tokens]
    phrase = '"' + " ".join(t.replace('"', "") for t in tokens) + '"'
    if len(tokens) == 1:
        return quoted[0]
    return f"({phrase}) OR ({' AND '.join(quoted)})"
