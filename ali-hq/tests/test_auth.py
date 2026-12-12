import json, os, shutil, ssl, subprocess, sys, threading, time, unittest, urllib.request, http.cookiejar
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(__file__)); from helpers import *
fresh_home()
from hq.core import HQ
from hq.db import DB
from hq.auth import Auth, observer_token, run_token, hash_password, check_password
from hq.server import make_handler, serve

PW = "correct horse battery staple"


def boot(tls=None):
    hq = HQ(DB(os.path.join(fresh_home(), f"auth{time.time_ns()}.db"))); Auth(hq.db).set_password(PW)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(hq)); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return hq, srv, f"http://127.0.0.1:{srv.server_address[1]}"


class Client:
    def __init__(self, url):
        self.url, self.jar = url, http.cookiejar.CookieJar(); self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar)); self.csrf = None

    def req(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json"}; h.update(headers or {})
        if body is not None and self.csrf and "X-CSRF" not in h: h["X-CSRF"] = self.csrf
        r = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=h, method="POST" if body is not None else "GET")
        try:
            x = self.op.open(r, timeout=10); return x.status, json.loads(x.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def login(self, pw=PW):
        s, b = self.req("/api/auth/login", {"password": pw})
        if s == 200: self.csrf = b["csrf"]
        return s, b


class AuthTests(unittest.TestCase):
    def test_password_hash(self):
        h = hash_password("abcdefghijkl"); self.assertTrue(check_password("abcdefghijkl", h)); self.assertFalse(check_password("x", h)); self.assertNotIn("abcdefghijkl", h)
        with self.assertRaises(ValueError): Auth(DB(os.path.join(fresh_home(), "pw.db"))).set_password("short")

    def test_everything_requires_login(self):
        hq, srv, url = boot(); c = Client(url)
        for p in ("/api/overview", "/api/tasks", "/api/agents", "/api/audit", "/api/stream", "/api/projects", "/api/usage"):
            self.assertEqual(c.req(p)[0], 401, p)
        self.assertEqual(c.req("/api/tasks", {"title": "x", "project_id": "p"})[0], 401)         # unauthorized task creation
        self.assertEqual(c.req("/api/health")[0], 200); self.assertEqual(c.req("/api/auth/status")[1]["configured"], True)

    def test_login_session_csrf_logout(self):
        hq, srv, url = boot(); c = Client(url)
        self.assertEqual(c.login("wrong")[0], 401); s, _ = c.login(); self.assertEqual(s, 200)
        ck = [x for x in c.jar if x.name == "alihq_sid"][0]; self.assertTrue(ck.has_nonstandard_attr("HttpOnly")); self.assertEqual(ck.get_nonstandard_attr("SameSite"), "Strict")
        self.assertEqual(c.req("/api/overview")[0], 200)
        self.assertEqual(c.req("/api/projects", {"name": "P"}, headers={"X-CSRF": "bad"})[0], 403)            # CSRF
        self.assertEqual(c.req("/api/projects", {"name": "P"}, headers={"Origin": "http://evil.com"})[0], 403)
        self.assertEqual(c.req("/api/projects", {"name": "P", "category": "Research"})[0], 200)
        self.assertEqual(c.req("/api/auth/logout", {})[0], 200); self.assertEqual(c.req("/api/overview")[0], 401)
        self.assertNotIn(PW, json.dumps(hq.db.q("SELECT * FROM audit")))                                     # no secret in audit
        self.assertNotIn(PW, json.dumps(hq.db.q("SELECT * FROM ui_sessions")))

    def test_throttle_lockout(self):
        hq, srv, url = boot(); c = Client(url)
        codes = [c.login("bad%d" % i)[0] for i in range(7)]
        self.assertIn(429, codes); self.assertEqual(c.login()[0], 429)                                        # even correct pw locked
        self.assertTrue([a for a in hq.db.q("SELECT * FROM audit") if a["action"] == "login_locked"])

    def test_revocation_and_password_change(self):
        hq, srv, url = boot(); a, b = Client(url), Client(url); a.login(); b.login()
        sess = a.req("/api/auth/sessions")[1]["sessions"]; self.assertEqual(len(sess), 2)
        a.req("/api/auth/revoke", {"all": True}); self.assertEqual(b.req("/api/overview")[0], 401); self.assertEqual(a.req("/api/overview")[0], 401)
        a.login(); self.assertEqual(a.req("/api/auth/password", {"old": "nope", "new": "another long password!"})[0], 403)
        self.assertEqual(a.req("/api/auth/password", {"old": PW, "new": "another long password!"})[0], 200); self.assertEqual(a.req("/api/overview")[0], 401)
        self.assertEqual(Client(url).login("another long password!")[0], 200)

    def test_worker_admin_and_revocation(self):
        hq, srv, url = boot(); c = Client(url); c.login()
        s, b = c.req("/api/workers/create", {"worker_id": "w-new", "env": "local"}); self.assertEqual(s, 200)
        h = {"X-Worker-Id": "w-new", "Authorization": "Bearer " + b["token"]}
        self.assertEqual(c.req("/api/worker/heartbeat", {"caps": {}, "running": []}, headers=h)[0], 200)
        c.req("/api/workers/w-new/revoke", {}); self.assertEqual(c.req("/api/worker/heartbeat", {"caps": {}, "running": []}, headers=h)[0], 401)
        self.assertTrue([a for a in hq.db.q("SELECT * FROM audit") if a["action"] == "worker_revoke"])

    def test_emergency_halt(self):
        hq, srv, url = boot(); c = Client(url); c.login()
        hq.register_worker("hw", "tok", "local", {"os": "linux", "claude": True, "scripts": ["selftest_report"]}); w = hq.auth_worker("hw", "tok"); hq.worker_heartbeat(w, w["caps"], [])
        p = c.req("/api/projects", {"name": "H", "category": "Research"})[1]
        c.req("/api/tasks", {"title": "t", "project_id": p["project_id"], "agent": "software-developer"})
        c.req("/api/halt", {"on": True}); self.assertEqual(hq.claim(w)["reason"], "emergency halt active")
        c.req("/api/halt", {"on": False}); self.assertIsNotNone(hq.claim(w)["task"])

    def test_scoped_event_tokens(self):
        hq, srv, url = boot(); c = Client(url); c.login()
        hq.register_worker("ew", "tok", "local", {"os": "linux", "claude": True}); w = hq.auth_worker("ew", "tok"); hq.worker_heartbeat(w, w["caps"], [])
        p = hq.create_project("E", "Research"); t1 = hq.create_task("a", p["project_id"], agent="software-developer"); t2 = hq.create_task("b", p["project_id"], agent="civil-engineer")
        cl = hq.claim(w); tid = cl["task"]["task_id"]; tok = run_token(cl["run_id"], tid)
        ev = {"type": "PostToolUse", "session_id": "S1", "dedup_key": "z1", "task_id": t2["task_id"] if tid == t1["task_id"] else t1["task_id"], "agent_id": "chief-of-staff", "meta": {}}
        s, _ = c.req("/api/events", ev, headers={"Authorization": "Bearer " + tok}); self.assertEqual(s, 200)
        row = hq.db.one("SELECT * FROM events WHERE dedup_key='z1'"); self.assertEqual(row["task_id"], tid)       # forged identity overridden
        self.assertEqual(c.req("/api/worker/claim", {}, headers={"Authorization": "Bearer " + tok, "X-Worker-Id": "ew"})[0], 401)   # event token can't claim
        self.assertEqual(c.req("/api/events", ev, headers={"Authorization": "Bearer run." + cl["run_id"] + ".deadbeef"})[0], 401)
        s, _ = c.req("/api/events", dict(ev, dedup_key="z2"), headers={"Authorization": "Bearer " + observer_token()}); self.assertEqual(s, 200)
        self.assertIsNone(hq.db.one("SELECT * FROM events WHERE dedup_key='z2'")["task_id"])

    def test_remote_bind_requires_owner_and_https(self):
        hq = HQ(DB(os.path.join(fresh_home(), "rb.db")))
        with self.assertRaises(SystemExit) as e: serve("0.0.0.0", 0, hq)
        self.assertIn("owner password", str(e.exception))
        Auth(hq.db).set_password(PW)
        with self.assertRaises(SystemExit) as e: serve("0.0.0.0", 0, hq)
        self.assertIn("HTTPS", str(e.exception))

    def test_host_allowlist_env(self):
        os.environ["ALIHQ_ALLOWED_HOSTS"] = "hq.example.ts.net"
        try: hq, srv, url = boot()
        finally: del os.environ["ALIHQ_ALLOWED_HOSTS"]
        self.assertEqual(api(url, "/api/health", headers={"Host": "hq.example.ts.net"})[0], 200); self.assertEqual(api(url, "/api/health", headers={"Host": "evil.com"})[0], 403)

    @unittest.skipUnless(shutil.which("openssl"), "openssl missing")
    def test_tls_serving(self):
        d = fresh_home(); crt, key = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt, "-days", "1", "-subj", "/CN=localhost"], capture_output=True, check=True)
        hq = HQ(DB(os.path.join(d, "tls.db"))); Auth(hq.db).set_password(PW)
        import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        threading.Thread(target=serve, kwargs=dict(host="127.0.0.1", port=port, hq=hq, tls_cert=crt, tls_key=key), daemon=True).start(); time.sleep(1)
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        r = urllib.request.urlopen(urllib.request.Request(f"https://127.0.0.1:{port}/api/auth/login", data=json.dumps({"password": PW}).encode(), headers={"Content-Type": "application/json"}), context=ctx, timeout=10)
        self.assertIn("Secure", r.headers["Set-Cookie"]); self.assertIn("Strict-Transport-Security", r.headers)
        with self.assertRaises(Exception): urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3)    # plain HTTP refused


if __name__ == "__main__":
    unittest.main(verbosity=1)
