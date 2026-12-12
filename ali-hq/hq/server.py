"""ALI HQ control plane HTTP server. Binds to loopback only. Stdlib only."""
import json, mimetypes, re, secrets, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import hmac, os, ssl
from http.cookies import SimpleCookie
from . import __version__, monitor, auth as authmod
from .auth import Auth
from .config import ROOT, home, local_worker_token
from .core import HQ, HQError

WEB = ROOT / "web"
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
LOCAL_WORKER_ID = "alienware-local"


def make_handler(hq: HQ, secure_cookie=False, extra_hosts=()):
    auth = Auth(hq.db)
    hosts = set(ALLOWED_HOSTS) | {h.strip().lower() for h in os.environ.get("ALIHQ_ALLOWED_HOSTS", "").split(",") if h.strip()} | set(extra_hosts)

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
            self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("X-Frame-Options", "DENY"); self.send_header("Referrer-Policy", "no-referrer")
            if secure_cookie: self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'")
            for k, v in (extra or {}).items(): self.send_header(k, v)
            self.end_headers(); self.wfile.write(data)

        def _host_ok(self):
            raw = (self.headers.get("Host") or "").lower()
            h = "[::1]" if raw.startswith("[") else raw.rsplit(":", 1)[0]
            return h in hosts     # defeats DNS rebinding

        def _bearer(self):
            a = self.headers.get("Authorization", "")
            return a[7:] if a.startswith("Bearer ") else ""

        def _ip(self): return self.client_address[0]

        def _sid(self):
            c = SimpleCookie(self.headers.get("Cookie") or "")
            return c["alihq_sid"].value if "alihq_sid" in c else ""

        def _origin_ok(self):
            o = self.headers.get("Origin")
            if not o: return True
            h = (urlparse(o).hostname or "").lower()
            return h in {x.strip("[]") for x in hosts} or h in ("127.0.0.1", "localhost", "::1")

        def _ui_ok(self, sess):
            """Mutations from the browser UI: same-origin + (session CSRF token | local-open-mode header)."""
            if not self._origin_ok(): return False
            if sess: return hmac.compare_digest(self.headers.get("X-CSRF", ""), sess["csrf"])
            return self.headers.get("X-ALIHQ") == "1"

        def _json(self):
            raw = self._rawbody
            return json.loads(raw) if raw else {}

        def _worker(self):
            wid = self.headers.get("X-Worker-Id", "")
            w = hq.auth_worker(wid, self._bearer())
            if not w: raise HQError("unauthorized worker", 401)
            return w

        def do_GET(self): self._route("GET")
        def do_POST(self): self._route("POST")

        def _route(self, method):
            self._rawbody = b""
            try:
                n = int(self.headers.get("Content-Length") or 0)       # always drain the body: keep-alive must not desync
                if n > (12_000_000 if self.path.startswith("/api/worker/finish") else 1_000_000): self.close_connection = True; raise HQError("body too large", 413)
                if n: self._rawbody = self.rfile.read(n)
                if not self._host_ok():
                    return self._send(403, {"error": "bad host"})
                u = urlparse(self.path); path = u.path; qs = {k: v[0] for k, v in parse_qs(u.query).items()}
                if not path.startswith("/api/"):
                    return self._static(path)
                machine = path.startswith("/api/worker/") or (path == "/api/events" and method == "POST")
                public = path in ("/api/health", "/api/auth/login", "/api/auth/status")
                self.sess = None
                if not machine and not public:
                    if auth.configured():
                        self.sess = auth.session(self._sid())
                        if not self.sess:
                            return self._send(401, {"error": "authentication required", "login": True})
                    # else: local open mode (loopback only; serve() refuses remote binds without an owner)
                    if method == "POST" and not self._ui_ok(self.sess):
                        hq.db.audit("anon", "csrf_rejected", path)
                        return self._send(403, {"error": "forbidden (CSRF/origin check failed)"})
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
            if p == "/api/auth/status": return {"configured": auth.configured(), "open_local_mode": not auth.configured(), "secure": secure_cookie}
            if p == "/api/auth/login" and m == "POST":
                if not self._origin_ok(): raise HQError("bad origin", 403)
                b = self._json(); res, err = auth.login(b.get("password", ""), self._ip(), self.headers.get("User-Agent", ""))
                if err: raise HQError(err, 429 if "many" in err else 401)
                ck = f"alihq_sid={res['sid']}; HttpOnly; SameSite=Strict; Path=/; Max-Age={authmod.SESSION_ABS_S}" + ("; Secure" if secure_cookie else "")
                self._send(200, {"ok": True, "csrf": res["csrf"]}, extra={"Set-Cookie": ck}); return None
            if p == "/api/auth/logout" and m == "POST":
                auth.logout(self._sid()); self._send(200, {"ok": True}, extra={"Set-Cookie": "alihq_sid=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"}); return None
            if p == "/api/auth/me": return {"csrf": self.sess["csrf"] if self.sess else None, "authenticated": bool(self.sess), "open_local_mode": not auth.configured()}
            if p == "/api/auth/sessions": return {"sessions": auth.sessions()}
            if p == "/api/auth/revoke" and m == "POST":
                b = self._json(); auth.revoke(None if b.get("all") else b.get("sid_hash")); return {"ok": True}
            if p == "/api/auth/password" and m == "POST":
                b = self._json(); row = hq.db.one("SELECT pw_hash FROM owner")
                if not authmod.check_password(b.get("old", ""), row["pw_hash"]): raise HQError("old password incorrect", 403)
                try: auth.set_password(b.get("new", ""), "owner")
                except ValueError as e: raise HQError(str(e))
                return {"ok": True, "note": "all sessions revoked; log in again"}
            if p == "/api/workers/create" and m == "POST":
                b = self._json(); tok = secrets.token_urlsafe(32); hq.register_worker(b.get("worker_id", ""), tok, b.get("env", "local"))
                return {"worker_id": b["worker_id"], "token": tok, "note": "shown once; store it in the worker's config"}
            r = re.fullmatch(r"/api/workers/([\w.-]+)/revoke", p)
            if r and m == "POST": hq.revoke_worker(r.group(1)); return {"ok": True}
            if p == "/api/halt" and m == "POST":
                on = bool(self._json().get("on", True)); hq.set_setting("halt", on, "owner"); hq.db.audit("owner", "halt" if on else "resume", ""); return {"halt": on}
            if p == "/api/events" and m == "POST":
                ev = self._json(); tok = self._bearer(); parsed = authmod.verify_run_token(tok)
                if parsed:                                   # scoped run token: forces identity from the run record
                    run_id, mac = parsed; run = hq.db.one("SELECT * FROM task_runs WHERE run_id=?", (run_id,))
                    if not run or not hmac.compare_digest(authmod.run_token(run_id, run["task_id"]), tok) or (run["ended"] and run["ended"] < time.time() - 600):
                        hq.db.audit("anon", "event_token_rejected", self._ip()); raise HQError("unauthorized", 401)
                    t = hq.task(run["task_id"]); ev.update(task_id=t["task_id"], project_id=t["project_id"], agent_id=t["assigned_agent"], instance_id=run["instance_id"], worker_id=run["worker_id"], managed=True)
                elif hmac.compare_digest(tok, authmod.observer_token()):   # observer: can only report unmanaged sessions
                    for k in ("task_id", "project_id", "agent_id", "instance_id", "worker_id"): ev[k] = None
                    ev["managed"] = False
                else:
                    hq.db.audit("anon", "event_token_rejected", self._ip()); raise HQError("unauthorized", 401)
                return {"stored": hq.ingest_event(ev)}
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
            if p == "/api/worker/claim":
                c = hq.claim(w)
                if c.get("task"): c["event_token"] = authmod.run_token(c["run_id"], c["task"]["task_id"])
                return c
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


def serve(host="127.0.0.1", port=8765, hq=None, tls_cert=None, tls_key=None, behind_proxy=False):
    hq = hq or HQ()
    loop = host in ("127.0.0.1", "localhost", "::1")
    if not loop:
        if not Auth(hq.db).configured():
            raise SystemExit("Refusing non-loopback bind: set the owner password first (python -m hq set-password).")
        if not (tls_cert and tls_key) and not behind_proxy:
            raise SystemExit("Refusing non-loopback bind without HTTPS: pass --tls-cert/--tls-key or --behind-https-proxy.")
    hq.register_worker(LOCAL_WORKER_ID, local_worker_token(), "local", {}) if loop else None
    srv = ThreadingHTTPServer((host, port), make_handler(hq, secure_cookie=bool(tls_cert or behind_proxy)))
    srv.daemon_threads = True
    if tls_cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version = ssl.TLSVersion.TLSv1_2; ctx.load_cert_chain(tls_cert, tls_key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)

    def bg():
        while True:
            time.sleep(10)
            try: hq.ingest_spool(); hq.sweep(); hq.schedule()
            except Exception as e: print("bg error", e, file=sys.stderr)
    threading.Thread(target=bg, daemon=True).start()
    mode = "HTTPS" if tls_cert else ("behind HTTPS proxy" if behind_proxy else "HTTP loopback")
    print(f"ALI HQ {__version__} listening on {host}:{port} [{mode}] auth={'owner' if Auth(hq.db).configured() else 'OPEN LOCAL MODE (no owner password)'} home={home()}", flush=True)
    srv.serve_forever()
    return srv
