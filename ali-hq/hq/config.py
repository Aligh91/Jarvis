import json, os, secrets, stat
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def home() -> Path:
    p = Path(os.environ.get("ALIHQ_HOME") or (Path.home() / ".ali-hq"))
    for sub in ("", "spool", "workspaces", "backups", "logs"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def _token_file(name: str) -> Path:
    f = home() / name
    if not f.exists():
        f.write_text(secrets.token_urlsafe(32))
        try:
            os.chmod(f, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    return f


def local_worker_token() -> str:
    return _token_file("worker_local.token").read_text().strip()


def user_config() -> dict:
    """Optional ~/.ali-hq/config.json (never committed). Keys: authorized_dirs, claude_enabled, claude_bin."""
    f = home() / "config.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


DEFAULTS = {
    "concurrency_default": 2, "concurrency_normal_max": 4, "concurrency_experimental_max": 6,
    "experimental_enabled": False, "additional_budget_usd": 0.0,
    "worker_online_s": 30, "worker_unreachable_s": 120, "lease_s": 120,
    "max_delegation_depth": 3, "max_tasks_per_project": 40, "default_max_retries": 2,
    "power_mode": "MANUAL", "mode": "LIVE", "halt": False,
}
