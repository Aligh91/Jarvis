import argparse, json, sys
from . import __version__


def main():
    ap = argparse.ArgumentParser(prog="alihq")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8765); s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--tls-cert"); s.add_argument("--tls-key"); s.add_argument("--behind-https-proxy", action="store_true")
    sub.add_parser("set-password", help="set/change the single owner password (prompts; or ALIHQ_NEW_PASSWORD_FILE)")
    w = sub.add_parser("worker"); w.add_argument("--url", default="http://127.0.0.1:8765"); w.add_argument("--id", default="alienware-local"); w.add_argument("--token-file", help="file with this worker's token (remote control planes)")
    sub.add_parser("doctor"); sub.add_parser("selftest-security"); sub.add_parser("sync-agents"); sub.add_parser("backup")
    t = sub.add_parser("worker-token"); t.add_argument("worker_id"); t.add_argument("--env", default="local")
    r = sub.add_parser("revoke-worker"); r.add_argument("worker_id")
    a = ap.parse_args()
    if a.cmd == "serve":
        from .server import serve; serve(a.host, a.port, tls_cert=a.tls_cert, tls_key=a.tls_key, behind_proxy=a.behind_https_proxy)
    elif a.cmd == "worker":
        from .worker import Worker
        tok = open(a.token_file).read().strip() if a.token_file else None
        Worker(a.url, a.id, token=tok).run_forever()
    elif a.cmd == "set-password":
        import getpass, os
        from .core import HQ; from .auth import Auth
        f = os.environ.get("ALIHQ_NEW_PASSWORD_FILE")
        pw = open(f).read().strip() if f else getpass.getpass("New owner password (min 12 chars): ")
        if not f and getpass.getpass("Repeat: ") != pw: sys.exit("passwords differ")
        try: Auth(HQ().db).set_password(pw)
        except ValueError as e: sys.exit(str(e))
        print("owner password set; all existing sessions revoked")
    elif a.cmd == "selftest-security":
        from .selftest import run; sys.exit(run())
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
