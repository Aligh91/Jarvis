"""Add ALI HQ monitoring hooks to a Claude Code settings.json WITH backup + rollback. Never runs automatically.
  python scripts/install_hooks.py --settings <path> [--apply]     (default: dry run, prints the diff)
  python scripts/install_hooks.py --settings <path> --rollback
Existing hooks are preserved; ALI HQ entries are tagged by the hook script path so they can be removed cleanly."""
import argparse, json, shutil, sys, time
from pathlib import Path
HOOK = str(Path(__file__).resolve().parent.parent / "hooks" / "ali_hq_hook.py")
EVENTS = ["SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStart", "SubagentStop", "Notification", "PermissionRequest", "Stop"]
ap = argparse.ArgumentParser(); ap.add_argument("--settings", required=True); ap.add_argument("--apply", action="store_true"); ap.add_argument("--rollback", action="store_true")
a = ap.parse_args(); f = Path(a.settings).expanduser()
if a.rollback:
    bk = sorted(f.parent.glob(f.name + ".alihq-backup-*"))
    if not bk: sys.exit("no backup found")
    shutil.copy2(bk[-1], f); print("restored", bk[-1]); sys.exit(0)
cfg = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
new = json.loads(json.dumps(cfg)); hooks = new.setdefault("hooks", {})
cmd = f'"{sys.executable}" "{HOOK}"'
for ev in EVENTS:
    lst = hooks.setdefault(ev, [])
    if not any(HOOK in h.get("command", "") for g in lst for h in g.get("hooks", [])):
        lst.append({"hooks": [{"type": "command", "command": cmd}]})
print(json.dumps(new, indent=2)[:3000])
if not a.apply: sys.exit("\n(dry run: nothing written; add --apply)")
if f.exists(): shutil.copy2(f, f.parent / (f.name + ".alihq-backup-" + time.strftime("%Y%m%d%H%M%S")))
f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(new, indent=2), encoding="utf-8"); print("applied; backup written")
