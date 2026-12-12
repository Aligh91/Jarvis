# Test results (2026-12-12, Linux container, Claude Code 2.1.346). Evidence = test files + logs reproduced by the commands in README.
Automated: `python -m unittest discover -s tests` → **53 tests OK** (core state machine, HTTP, worker E2E with real HTTP + real subprocess). UI: `node tests/ui_check.js` → all PASS (Chromium). Live: `ALIHQ_LIVE=1 python tests/live_claude.py` → all PASS (real `claude -p` sessions via worker + hooks; ~$0.44 API-equivalent, not billed).
| Test | Result | Method / actual result / limits |
|---|---|---|
|01 App starts|PASS|`hq serve`, `/api/health`, UI served|
|02 DB init|PASS|schema + 12 agents synced (unit)|
|03 Real Claude session detected|PASS|7 managed sessions via real hooks (live) + 1 unmanaged real session shown `managed=0`|
|04 Real subagent detected|PASS|Explore subagent: SubagentStart/Stop → `subagents` table (manual run against server)|
|05 Real events stored|PASS|13 event types incl. PostToolUseFailure|
|06 Session end detected|PASS|sessions → ENDED; task NOT completed|
|07 Restart keeps history|PASS (DB level)|second `HQ()` on same file; full process-restart not separately run|
|08 Duplicate events|PASS|unit + hook sent twice → 1 row|
|09/10 10 rooms / 12 characters|PASS|Playwright|
|11 Agent selection|PASS (panel); canvas click hit-test not asserted|
|12 Real status|PASS|UI states == API states; NOT_CONFIGURED / OFFLINE shown honestly|
|13 Zoom/nav|PASS (calls + screenshots); fullscreen not tested|
|14 Mobile|PASS|390px: bottom nav, no overflow|
|15 Demo isolation|PASS|0 POSTs in DEMO, no demo rows in DB|
|16 Chief plan|PASS|real Claude produced valid plan.json (6 tasks), validated, shown as proposal. Quality caveat: plan used civil-engineer ×3|
|17 Dev deliverable|PASS|slugify + tests; independently re-ran tests rc=0|
|18 QA review|PASS|reviewer ≠ author, review.md with VERDICT|
|19 Civil calc|PASS|Rational method Q=4.0 cfs, PRELIMINARY, test inputs only|
|20 Automation workflow|PASS|Claude-run workflow + script-executor E2E. (First attempt failed: agent's Bash was denied → honest report; fixed by explicit command)|
|21 Assignment|PASS|22 deps · 23 two agents concurrently, separate workspaces (live) · 24 controlled error · 25 interrupted ≠ completed · 26 duplicate prevented · 27 retry limit · 28 approvals · 29 deliverables · 30 history persists: all PASS (unit/E2E)|
|31 heartbeat · 32 disconnect · 33 stays queued · 34 GPU routing · 35 plane w/o worker · 36 reconnect reconcile|PASS|simulated with real DB/clock manipulation, not real network outage|
|37 Internet interruption|PARTIAL|worker retry path coded, not fault-injected|
|38 Local mode, no paid cloud|PASS|nothing external used|
|39 Dir isolation|PASS|server-side deliverable check; Claude-level Write/Read outside workspace denied (**initially FAILED**, fixed). Bash gap remains — see SECURITY|
|40 No auto transfer sensitive|PASS (router)|41 cost>budget needs approval PASS · 42 existing Claude config untouched PASS (no global changes) · 43 secrets not in events/git PASS · 44 unauthorized worker rejected PASS|
|45–50 iPhone, WoL, boot worker, PC-off plane, cloud worker, safe shutdown live|NOT TESTED|50: gate logic unit-checked only (always refuses)|
Not tested at all: Windows (`*.bat`, Windows hook/permission path syntax), real GPU, AutoCAD, Home Assistant, PWA install on iOS.


---
# Phase 2 results (continuation) — run in the Linux cloud container, NOT on the Alienware
| Suite | Command | Result |
|---|---|---|
| Unit + HTTP + auth + upload | `python -m unittest discover -s tests -p "test_*.py"` | **66/66 PASS** (adds 11 auth/TLS tests, 2 remote-upload tests, scoped event tokens) |
| UI (Playwright) | `node tests/ui_check.js <url> <out>` | **PASS all** (TEST09–15, MOVE, NOERR, TEST14 mobile). Found+fixed: `ses is not defined` JS error in Ops view |
| Browser login flow | `node tests/ui_login_check.js` | **8/8 PASS** (401 w/o cookie, modal, wrong pw, login, cookie flags, logout, 401 after logout, no JS errors). Found+fixed: unread POST body desynced keep-alive connections |
| Live Claude (real agents, now under the Bash sandbox) | `ALIHQ_LIVE=1 python tests/live_claude.py` | **ALL PASS** (TEST03/05/06/16/17/17b/18/19/20/23a/23b/39b/39c, USAGE, 43b, NO_AUTOCOMPLETE). API-equivalent ≈ $0.72, actually billed UNAVAILABLE |
| Live isolation red-team | `ALIHQ_LIVE=1 python tests/live_security.py` | **11/11 PASS** after fix. First run: SEC04, SEC06, SEC10/11 FAIL (reads outside `$HOME` leaked; agent hit max_turns) → denyRead widened, test strengthened (SEC09 now requires non-empty env dump) |
| Independent control plane simulation | `python tests/sim_independent_plane.py` | **13/13 PASS** — *single-machine simulation, separate processes/homes; NOT a cloud deployment*. Found+fixed: deliverables assumed a shared disk → remote workers now upload bytes |
| Security self-check | `python -m hq selftest-security` | Linux: PASS (WARN: no owner password in the fresh container) |
| Visual evidence | `node tests/capture_media.js docs/media` | 24 real Playwright captures + walkthrough video (webm+mp4) in `docs/media/` |

## Not tested / open
- **Windows: nothing tested** (bat scripts, icacls, `//c/...` rule form, hook install, doctor). No native Windows Bash sandbox → Bash removed (WSL2 recommended).
- Real cloud/off-machine deployment, Tailscale/Cloudflare, Docker build, systemd unit: files prepared, **never executed**.
- Routines `/fire` API and any cloud Claude execution: researched only (CLOUD_EXECUTION.md), not implemented.
- Sandbox verified with one Claude Code version (2.1.346) on Linux/bwrap only.
- Cosmetic: ResourceWarnings from unclosed sqlite connections in unittest output.
