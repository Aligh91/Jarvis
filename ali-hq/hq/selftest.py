"""`python -m hq selftest-security` — fast, offline, no-Claude checks of the isolation/auth posture on THIS machine.
It does NOT replace tests/live_security.py (real agent red-team). Exit code 1 if any FAIL."""
import json, os, platform, shutil, stat, sys, tempfile
from pathlib import Path
from . import worker as W
from .config import home


def run():
    res = []
    def ck(name, ok, detail="", warn=False):
        res.append(ok or warn); print(("PASS " if ok else ("WARN " if warn else "FAIL ")) + name + (" :: " + detail if detail else ""))
    sysname = platform.system()
    ws = Path(tempfile.mkdtemp(prefix="alihq-st-"))
    # 1. Bash is only ever offered inside a verified OS sandbox
    sup = W.native_sandbox_supported()
    ck("SELF01 native Bash sandbox available", sup, "Linux needs bubblewrap+socat; native Windows has none -> Bash tools are removed (use WSL2 for Bash agents)", warn=not sup)
    eff = W.effective_tools(["Read", "Bash", "Bash(python3:*)"], sup)
    ck("SELF02 Bash stripped when no sandbox", sup or all(not t.startswith("Bash") for t in eff), str(eff))
    # 2. File tools are path-scoped
    sc = W.scoped_tools(["Read", "Write", "Edit", "Grep"], [str(ws)])
    ck("SELF03 Read/Write/Edit are path-scoped", all("(" in t for t in sc if t.split("(")[0] in ("Read", "Write", "Edit")), str(sc))
    rp = W.rule_path(str(ws))
    ck("SELF04 rule path form", rp.startswith("//"), rp + ("  (Windows //c/... form is documented but UNVERIFIED here)" if sysname == "Windows" else ""))
    # 3. sandbox settings deny the sensitive roots
    s = W.sandbox_settings(ws, [])["sandbox"]; deny = s["filesystem"]["denyRead"]
    ck("SELF05 sandbox denies home + ALIHQ_HOME + tmp reads", all(os.path.realpath(p) in deny for p in (str(Path.home()), str(home()), tempfile.gettempdir())), str(deny))
    ck("SELF06 sandbox fail-closed, no unsandboxed escape, no network", s["failIfUnavailable"] and not s["allowUnsandboxedCommands"] and s["network"]["allowedDomains"] == [])
    # 4. secret files are owner-only (POSIX)
    from .config import local_worker_token; local_worker_token()
    bad = []
    if sysname != "Windows":
        for f in home().glob("*.token"):
            if f.stat().st_mode & 0o077: bad.append(f.name)
        sec = home() / "server.secret"
        if sec.exists() and sec.stat().st_mode & 0o077: bad.append(sec.name)
    ck("SELF07 secret files owner-only", not bad, ("loose: " + ",".join(bad)) if bad else ("POSIX modes checked" if sysname != "Windows" else "Windows ACL (icacls) not verifiable here"), warn=(sysname == "Windows"))
    # 5. owner auth
    try:
        from .core import HQ; from .auth import Auth
        a = Auth(HQ().db); ck("SELF08 owner password configured", a.configured(), "run `python -m hq set-password` before any non-loopback exposure", warn=not a.configured())
    except Exception as e: ck("SELF08 owner auth importable", False, str(e))
    print(f"\nplatform={sysname}  result={'OK' if all(res) else 'FAILURES'}  (live agent isolation: ALIHQ_LIVE=1 python tests/live_security.py)")
    shutil.rmtree(ws, ignore_errors=True); return 0 if all(res) else 1
