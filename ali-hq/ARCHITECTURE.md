# Architecture
```
Browser/iPhone (UI) ──HTTP/SSE──► Control plane (hq/server.py, hq/core.py, SQLite WAL)  ◄──HTTPS-ready bearer──  Worker(s) (hq/worker.py)
                                        ▲ events (hooks, spool)                                   └─ claude -p (per task, own workspace, hooks → events)
```
- **Control plane**: loopback-only HTTP server, REST + SSE. Owns agents registry (from `agents/*.json`), projects, tasks, router, events, notifications, audit.
- **DB** (`hq/db.py`): SQLite WAL, one serialized connection; `BEGIN IMMEDIATE` for claims. Schema is plain SQL → portable to Postgres/D1 (Phase 6).
- **Task state machine** (`core.py`): QUEUED → READY / WAITING_FOR_PC / WAITING_FOR_APPROVAL / WAITING_FOR_DEPENDENCY / BLOCKED (derived by `schedule()`) → RUNNING (lease) → EXECUTION_FINISHED → REVIEW_REQUIRED → COMPLETED (human only). FAILED / INTERRUPTED / CANCELLED are terminal-ish with limited retries.
- **Distinctions**: *profile* (`agents/*.json`) ≠ *instance* (`instance_id` per run) ≠ *Claude session* (`session_id` from hooks) ≠ *task* ≠ *project* ≠ *worker* (`workers` table).
- **Router** (`HQ.eligible`): policy + requirements (windows/gpu/vram/autocad/tools/local files) + data class (sensitive never → cloud). Agent role does not fix location.
- **Events**: append-only `events` table, `dedup_key` UNIQUE, hook script → HTTP, spool file fallback when server is down, ingested on start/10 s.
- **Worker**: polls claim, runs `claude -p` (`--permission-mode dontAsk`, explicit `--allowedTools`, own cwd workspace, `--settings` injecting hooks only for that session) or allowlisted scripts. Heartbeats; reports finish; survives control-plane outages; reconciles on reconnect.
- **UI**: `web/office.js` (isometric Canvas, BFS pathfinding, procedural art), `web/app.js` (views), `web/demo.js` (isolated simulation). PWA manifest + service worker (shell only).
Decisions: stdlib Python (listed as installed; zero setup), Canvas 2D (light), polling+SSE nudge, per-task workspaces instead of worktrees (git worktrees reserved for shared-repo tasks, Phase 4+).
