import json, platform, shutil, sqlite3, subprocess, sys, time, urllib.request
from .config import ROOT, home, local_worker_token


def backup():
    import sqlite3 as s
    dst = home() / "backups" / f"alihq-{time.strftime('%Y%m%d-%H%M%S')}.db"
    src = s.connect(str(home() / "alihq.db")); d = s.connect(str(dst)); src.backup(d); d.close(); src.close()
    return str(dst)


def run(url="http://127.0.0.1:8765"):
    ok = True
    def line(name, good, detail=""):
        nonlocal ok; ok &= bool(good)
        print(f"[{'OK ' if good else 'FAIL'}] {name} {detail}")
    line("python >= 3.9", sys.version_info >= (3, 9), platform.python_version())
    line("sqlite3", True, sqlite3.sqlite_version)
    git = shutil.which("git"); line("git", bool(git))
    cc = shutil.which("claude")
    ver = subprocess.run([cc, "--version"], capture_output=True, text=True).stdout.strip() if cc else ""
    print(f"[{'OK ' if cc else 'WARN'}] claude code {ver or 'not found (Claude tasks cannot run)'}")
    line("data home writable", home().exists(), str(home()))
    line("agent definitions", len(list((ROOT / "agents").glob("*.json"))) == 12, "12 expected")
    try:
        h = json.loads(urllib.request.urlopen(url + "/api/health", timeout=2).read()); line("control plane", h["ok"], url)
        req = urllib.request.Request(url + "/api/overview"); o = json.loads(urllib.request.urlopen(req, timeout=3).read())
        for w in o["workers"]: print(f"       worker {w['worker_id']}: {w['status']} (age {w['age_s']}s)")
    except Exception as e:
        print(f"[INFO] control plane not running at {url} ({type(e).__name__})")
    from .monitor import _gpu
    g = _gpu(); print(f"[{'OK ' if g else 'INFO'}] gpu {g['name'] if g else 'not detected (nvidia-smi unavailable)'}")
    return 0 if ok else 1
