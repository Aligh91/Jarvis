"""Single-owner authentication: scrypt password, server-side sessions (hashed tokens), CSRF tokens, login throttling,
scoped per-run event tokens (HMAC), observer token. Stdlib only. Everything security-relevant is audited."""
import hashlib, hmac, json, os, secrets, stat, subprocess, sys, time
from .config import home
from .db import now

SESSION_IDLE_S = 12 * 3600
SESSION_ABS_S = 7 * 86400
MAX_FAILS, FAIL_WINDOW_S, LOCK_S = 5, 300, 300


def _restrict(path):
    """Owner-only permissions. POSIX chmod; Windows icacls (best effort, UNTESTED here)."""
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    if os.name == "nt":
        try:
            user = os.environ.get("USERNAME", "")
            subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"], capture_output=True, timeout=10)
        except Exception:
            pass


def secret_file(name, nbytes=32):
    f = home() / name
    if not f.exists():
        f.write_text(secrets.token_urlsafe(nbytes)); _restrict(f)
    return f.read_text().strip()


def server_secret(): return secret_file("server.secret", 48)
def observer_token(): return secret_file("observer.token")


def run_token(run_id, task_id):
    """Events-only credential for ONE run. Useless for claim/finish/UI. Handed to the agent's environment."""
    mac = hmac.new(server_secret().encode(), f"run|{run_id}|{task_id}".encode(), hashlib.sha256).hexdigest()[:40]
    return f"run.{run_id}.{mac}"


def verify_run_token(tok):
    """-> run_id or None"""
    try:
        kind, run_id, mac = tok.split(".", 2)
    except ValueError:
        return None
    if kind != "run":
        return None
    return run_id, mac


def hash_password(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$14$8$1${salt.hex()}${h.hex()}"


def check_password(pw, stored):
    try:
        _, n, r, p, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


class Auth:
    def __init__(self, db):
        self.db = db
        db.x("CREATE TABLE IF NOT EXISTS owner(id INTEGER PRIMARY KEY CHECK(id=1), pw_hash TEXT, created REAL, changed REAL)")
        db.x("CREATE TABLE IF NOT EXISTS ui_sessions(sid_hash TEXT PRIMARY KEY, csrf TEXT, created REAL, last_seen REAL, expires REAL, ip TEXT, ua TEXT, revoked INT DEFAULT 0)")
        db.x("CREATE TABLE IF NOT EXISTS login_fails(ip TEXT, ts REAL)")

    def configured(self): return self.db.one("SELECT 1 x FROM owner") is not None

    def set_password(self, pw, actor="cli"):
        if len(pw) < 12:
            raise ValueError("password must be at least 12 characters")
        h = hash_password(pw)
        self.db.x("INSERT INTO owner(id,pw_hash,created,changed) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET pw_hash=excluded.pw_hash, changed=excluded.changed", (h, now(), now()))
        self.db.x("UPDATE ui_sessions SET revoked=1")              # a password change kills every session
        self.db.audit(actor, "owner_password_set", "owner")

    def _locked(self, ip):
        self.db.x("DELETE FROM login_fails WHERE ts<?", (now() - FAIL_WINDOW_S,))
        r = self.db.one("SELECT COUNT(*) n, MAX(ts) t FROM login_fails WHERE ip=?", (ip,))
        return r["n"] >= MAX_FAILS and now() - r["t"] < LOCK_S

    def login(self, pw, ip="?", ua=""):
        if not self.configured():
            return None, "no owner password configured (run: python -m hq set-password)"
        if self._locked(ip):
            self.db.audit("anon", "login_locked", ip); return None, "too many attempts; try again later"
        row = self.db.one("SELECT pw_hash FROM owner")
        if not check_password(pw or "", row["pw_hash"]):
            self.db.x("INSERT INTO login_fails VALUES(?,?)", (ip, now())); self.db.audit("anon", "login_failed", ip); time.sleep(0.4)
            return None, "invalid credentials"
        self.db.x("DELETE FROM login_fails WHERE ip=?", (ip,))
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        self.db.x("INSERT INTO ui_sessions VALUES(?,?,?,?,?,?,?,0)", (hashlib.sha256(sid.encode()).hexdigest(), csrf, now(), now(), now() + SESSION_ABS_S, ip, ua[:120]))
        self.db.audit("owner", "login", ip)
        return {"sid": sid, "csrf": csrf}, None

    def session(self, sid):
        if not sid: return None
        h = hashlib.sha256(sid.encode()).hexdigest()
        s = self.db.one("SELECT * FROM ui_sessions WHERE sid_hash=?", (h,))
        if not s or s["revoked"] or s["expires"] < now() or now() - s["last_seen"] > SESSION_IDLE_S:
            return None
        if now() - s["last_seen"] > 60: self.db.x("UPDATE ui_sessions SET last_seen=? WHERE sid_hash=?", (now(), h))
        return s

    def logout(self, sid):
        self.db.x("UPDATE ui_sessions SET revoked=1 WHERE sid_hash=?", (hashlib.sha256(sid.encode()).hexdigest(),)); self.db.audit("owner", "logout", "")

    def sessions(self):
        return [{k: r[k] for k in ("sid_hash", "created", "last_seen", "expires", "ip", "ua", "revoked")} for r in
                self.db.q("SELECT * FROM ui_sessions WHERE revoked=0 AND expires>? ORDER BY last_seen DESC", (now(),))]

    def revoke(self, sid_hash=None):
        if sid_hash: self.db.x("UPDATE ui_sessions SET revoked=1 WHERE sid_hash=?", (sid_hash,))
        else: self.db.x("UPDATE ui_sessions SET revoked=1")
        self.db.audit("owner", "session_revoke", sid_hash or "ALL")
