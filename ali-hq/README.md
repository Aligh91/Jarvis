# ALI HQ — AI Agent Headquarters

Virtual AI company: an isometric office UI on top of a **real** task/agent control plane. Python 3.9+ stdlib only (no pip installs, no Node, no Docker). SQLite storage. Localhost-only by default.

> Built in a Linux cloud container, not on the Alienware. Windows launchers (`*.bat`) are **written but NOT TESTED**. See `IMPLEMENTATION_STATUS.md`.

## Launch (Windows)
1. `START-ALI-HQ.bat` → control plane `http://127.0.0.1:8765` + local worker, opens the browser.
2. `STOP-ALI-HQ.bat` stops only what START recorded (by PID). `DIAGNOSE-ALI-HQ.bat` runs health checks.

Any OS: `python -m hq serve` and, in another terminal, `python -m hq worker`.

## Enable real Claude execution (off by default)
Create `~/.ali-hq/config.json` (never committed): `{"claude_enabled": true}`. The worker then runs tasks via `claude -p` using your existing Claude Code login (no API key). Per-project extra directories: `{"authorized_dirs": {"<project_id>": ["C:/path"]}}`.

## Views
Office (isometric, 10 rooms, 12 agents) · Command (goal → plan → approve) · Tasks · Projects · Ops · Inbox. `LIVE`/`DEMO` toggle (DEMO is in-memory, bannered, never writes).

## Tests
`python -m unittest discover -s tests -p "test_*.py"` · `node tests/ui_check.js <url> <outdir>` · `ALIHQ_LIVE=1 python tests/live_claude.py` (real Claude sessions). Results: `TEST_RESULTS.md`.

Docs: ARCHITECTURE · AGENTS · SECURITY · CAPABILITIES_MATRIX · HYBRID_ARCHITECTURE · CLOUD_OPTIONS · POWER_MANAGEMENT · COST_ANALYSIS · ROADMAP · IMPLEMENTATION_STATUS · NEXT_SESSION.


## Phase 2 additions
Owner login, Bash sandbox, `deploy/` kit, `INSTALL_WINDOWS.md`, `CLOUD_EXECUTION.md`, `python -m hq selftest-security`, screenshots/video in `docs/media/`. Run `python -m hq set-password` before any non-loopback use.
