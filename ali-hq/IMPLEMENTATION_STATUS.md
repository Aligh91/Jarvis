# Implementation status
| Area | Status |
|---|---|
|Control plane, SQLite, event log, tasks/projects/approvals, router, leases, retries, notifications, audit|✅ working, tested|
|Local worker + hooks + Claude executor (path-scoped perms, per-session hooks)|✅ working on Linux; Windows UNTESTED|
|Isometric office (10 rooms, 12 chars, BFS, states, zoom/pan, mobile, demo/live)|✅ working|
|Command Center (goal → template or Chief plan → approve), tasks, projects, ops, inbox|✅|
|5 functional agents (Chief, Civil, QA, Dev, Automation) / 7 NOT_CONFIGURED|✅ / profiles only|
|Resource monitor (CPU/RAM/disk/GPU via nvidia-smi), usage labels MEASURED/API-equivalent/UNAVAILABLE|✅ (GPU path untested)|
|Backups (`hq backup`), doctor, START/STOP/DIAGNOSE .bat|✅ backup/doctor tested; .bat UNTESTED|
|Auth/TLS for remote, push/HA/email notifications, WoL/power, cloud worker, DB migration, CAD/video/finance agents|⛔ not built (need approval / PC access)|
|Simulated: DEMO mode only (web/demo.js). Wall screens in non-ops rooms are decorative (labelled "(decor)")|
Known issues: template planner is crude; Chief plans may over-use one agent; `Bash` agents not path-sandboxed; UI has no login (loopback only); characters small at fit zoom; spool/stale-session reconciliation from transcript JSONL not implemented (sessions stale-detect by Stop/SessionEnd only).


## Phase 2 status (continuation)
| Area | Status |
|---|---|
| Persistence | Everything committed & pushed to `Aligh91/Jarvis` branch `claude/ali-hq-agent-system-8guwce` (subfolder `ali-hq/`); data in `~/.ali-hq` is outside git |
| Visuals | Upgraded office art (furniture, outlined characters with hair/ties, windows, readable wall screens); real screenshots + video in `docs/media/` |
| Bash/Python isolation | **Verified on Linux** (11/11 live probes). Windows: Bash stripped, WSL2 recommended — NOT TESTED |
| Auth | Owner login/sessions/CSRF/throttle/revocation/worker+run tokens/audit/halt/TLS — verified. Not exposed to the Internet |
| Independent control plane | Deploy kit in `deploy/`; behaviour verified by single-machine simulation only |
| Cloud Claude | Investigated (`CLOUD_EXECUTION.md`); not implemented; cloud worker disabled |
| Windows readiness | `INSTALL_WINDOWS.md`, `selftest-security`, START bat fixed (logs dir). All UNTESTED on Windows |
