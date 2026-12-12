import argparse, json, sys
from . import __version__


def main():
    ap = argparse.ArgumentParser(prog="alihq")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8765); s.add_argument("--host", default="127.0.0.1")
    w = sub.add_parser("worker"); w.add_argument("--url", default="http://127.0.0.1:8765"); w.add_argument("--id", default="alienware-local")
    sub.add_parser("doctor"); sub.add_parser("sync-agents"); sub.add_parser("backup")
    t = sub.add_parser("worker-token"); t.add_argument("worker_id"); t.add_argument("--env", default="local")
    r = sub.add_parser("revoke-worker"); r.add_argument("worker_id")
    a = ap.parse_args()
    if a.cmd == "serve":
        from .server import serve; serve(a.host, a.port)
    elif a.cmd == "worker":
        from .worker import Worker; Worker(a.url, a.id).run_forever()
    elif a.cmd == "doctor":
        from .doctor import run; sys.exit(run())
    elif a.cmd == "sync-agents":
        from .agentsync import sync; print(sync())
    elif a.cmd == "backup":
        from .doctor import backup; print(backup())
    elif a.cmd == "worker-token":
        import secrets
        from .core import HQ
        tok = secrets.token_urlsafe(32); HQ().register_worker(a.worker_id, tok, a.env)
        print(f"worker {a.worker_id} ({a.env}) registered. Token (shown once):\n{tok}")
    elif a.cmd == "revoke-worker":
        from .core import HQ; HQ().revoke_worker(a.worker_id); print("revoked")


main()
