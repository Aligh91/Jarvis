"""Resource metrics (stdlib only). Every value carries a measure tag: MEASURED or UNAVAILABLE."""
import ctypes, os, platform, shutil, subprocess, time


def _m(v, unit=""):
    return {"value": v, "unit": unit, "measure": "MEASURED"} if v is not None else {"value": None, "unit": unit, "measure": "UNAVAILABLE"}


_last = {}


def _cpu():
    try:
        if platform.system() == "Linux":
            a = [int(x) for x in open("/proc/stat").readline().split()[1:]]
            idle, tot = a[3] + a[4], sum(a)
            p = _last.get("c"); _last["c"] = (idle, tot)
            if not p: return None
            d = tot - p[1]
            return round(100 * (1 - (idle - p[0]) / d), 1) if d > 0 else None
        if platform.system() == "Windows":
            class FT(ctypes.Structure): _fields_ = [("l", ctypes.c_uint32), ("h", ctypes.c_uint32)]
            i, k, u = FT(), FT(), FT()
            ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
            f = lambda x: (x.h << 32) | x.l
            idle, tot = f(i), f(k) + f(u)
            p = _last.get("c"); _last["c"] = (idle, tot)
            if not p: return None
            d = tot - p[1]
            return round(100 * (1 - (idle - p[0]) / d), 1) if d > 0 else None
    except Exception:
        return None


def _ram():
    try:
        if platform.system() == "Linux":
            m = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
            return round(100 * (1 - m["MemAvailable"] / m["MemTotal"]), 1), round(m["MemTotal"] / 1048576, 1)
        if platform.system() == "Windows":
            class MS(ctypes.Structure):
                _fields_ = [("len", ctypes.c_uint32), ("load", ctypes.c_uint32), ("tp", ctypes.c_uint64), ("ap", ctypes.c_uint64),
                            ("tf", ctypes.c_uint64), ("af", ctypes.c_uint64), ("tv", ctypes.c_uint64), ("av", ctypes.c_uint64), ("ae", ctypes.c_uint64)]
            s = MS(); s.len = ctypes.sizeof(s); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return float(s.load), round(s.tp / 2**30, 1)
    except Exception:
        pass
    return None, None


def _gpu():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        o = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=4).stdout.strip().splitlines()[0].split(",")
        return {"name": o[0].strip(), "util": float(o[1]), "vram_used_mb": float(o[2]), "vram_total_mb": float(o[3]), "temp_c": float(o[4])}
    except Exception:
        return None


def snapshot(path=None):
    ram, total = _ram()
    du = shutil.disk_usage(path or os.path.expanduser("~"))
    g = _gpu()
    return {
        "ts": time.time(), "host": platform.node(), "os": platform.system().lower(),
        "cpu_pct": _m(_cpu(), "%"), "ram_pct": _m(ram, "%"), "ram_total_gb": _m(total, "GB"),
        "disk_pct": _m(round(100 * du.used / du.total, 1), "%"), "disk_free_gb": _m(round(du.free / 2**30, 1), "GB"),
        "gpu": _m(g["util"], "%") if g else _m(None, "%"), "gpu_name": g["name"] if g else None,
        "vram_used_mb": _m(g["vram_used_mb"], "MB") if g else _m(None, "MB"),
        "vram_total_mb": _m(g["vram_total_mb"], "MB") if g else _m(None, "MB"),
        "gpu_temp_c": _m(g["temp_c"], "C") if g else _m(None, "C"),
    }


def safe_to_shutdown(hq) -> dict:
    """Conservative gate. Without a verified 'safe' answer from EVERY check, the answer is NO."""
    checks = {
        "no_running_tasks": hq.running_count() == 0,
        "no_active_claude_sessions": hq.db.one("SELECT COUNT(*) n FROM sessions WHERE state IN ('ACTIVE','IDLE') AND last_activity>?", (time.time() - 3600,))["n"] == 0,
        "gpu_idle_verified": (lambda g: g is not None and g["util"] < 5)(_gpu()),
        "autocad_not_running_verified": False,   # cannot verify yet -> always blocks
        "unsaved_files_verified": False,         # cannot verify yet -> always blocks
    }
    return {"safe": all(checks.values()), "checks": checks,
            "note": "Automatic shutdown stays disabled; unverifiable checks always block."}
