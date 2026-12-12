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
