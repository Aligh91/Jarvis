# NEXT SESSION — read first
Do not redo the audit in CAPABILITIES_MATRIX.md or the investigation in CLOUD_EXECUTION.md.

## State
Phases 0–4 + phase 2 (auth, sandbox, visuals, independent-plane simulation, docs) done and pushed. 66 unit tests, UI, login, live Claude and live security suites pass **on Linux**. See TEST_RESULTS.md.

## First actions on the Alienware (owner present)
1. Follow INSTALL_WINDOWS.md; record every failure in TEST_RESULTS.md (Windows is entirely untested).
2. `python -m hq selftest-security`; `ALIHQ_LIVE=1 python tests\live_claude.py` (TEST39b/c verify the `//c/...` path rules on Windows).
3. Decide Bash policy on Windows: (a) no Bash agents (current), (b) run worker in WSL2.
4. `python -m hq set-password`.

## Open items / ideas (all $0)
- Pick the always-on host for the control plane (see deploy/README.md); test Tailscale serve with the owner; then run `sim_independent_plane.py`-style test against it.
- Optionally implement a `routine` executor using the official Routines `/fire` API (owner creates token in claude.ai; never commit it). Result retrieval is the open design problem.
- Remote-worker uploads capped at 8 MB per file; chunked upload if needed.
- Hook install on the PC via `scripts/install_hooks.py` (dry-run first) — still needs owner approval.
- Remaining 7 agents are NOT_CONFIGURED on purpose.
