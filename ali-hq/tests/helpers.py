import json, os, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


_HOME = None


def fresh_home():
    """One ALIHQ_HOME per test process (tests isolate state via separate DB files)."""
    global _HOME
    if _HOME is None:
        _HOME = tempfile.mkdtemp(prefix="alihq-test-")
        os.environ["ALIHQ_HOME"] = _HOME
    return _HOME


def start_server(hq):
    from hq.server import make_handler, LOCAL_WORKER_ID
    from hq.config import local_worker_token
    hq.register_worker(LOCAL_WORKER_ID, local_worker_token(), "local", {})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(hq)); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def api(url, path, body=None, headers=None, method=None):
    h = {"X-ALIHQ": "1", "Content-Type": "application/json"}; h.update(headers or {})
    req = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=h,
                                 method=method or ("POST" if body is not None else "GET"))
    try:
        r = urllib.request.urlopen(req, timeout=10); return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait(fn, t=20, step=0.2):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(step)
    return None
