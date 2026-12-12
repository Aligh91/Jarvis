# Running Claude from ALI HQ without the Alienware — investigation

Sources: official Claude Code / Anthropic docs as reported by a research pass in this session (model-written summaries of the docs; **not independently re-verified byte-for-byte**). Anything marked NOT_VERIFIED must be re-checked against current docs before relying on it. This session's own ability to run Claude Code says NOTHING about whether ALI HQ may do it permanently.

| Option | What it is | Billing | Fit for ALI HQ | Status |
|---|---|---|---|---|
| A. Local worker (`claude -p`) on the Alienware | Unmodified Claude Code binary, owner's own login | Plan usage limits (subscription login) | **Current design.** Needs PC on | Tested live on Linux (tests/live_claude.py). Windows NOT TESTED |
| B. Same worker on any always-on machine the owner controls | Install Claude Code + login there; run `python -m hq worker` | Plan usage | Simple, $0 extra; machine must stay on | Not tested off-Linux-container |
| C. Claude Code on the web / `claude --cloud` | Anthropic-hosted sessions | Counts toward plan limits, no VM charge | Interactive/manual use; no documented API for ALI HQ to start one | Manual only |
| D. Routines / cloud scheduled tasks `POST /v1/claude_code/routines/<id>/fire` | Official external trigger, bearer token made in web UI, beta header | Plan usage; ~100 runs/h cap (NOT_VERIFIED) | **Best official bridge**: ALI HQ could fire a pre-defined routine when the PC is off. Research preview, claude.ai accounts; results live in that routine's session, not in ALI HQ's DB | NOT implemented (needs a token the owner must create; do not store in git) |
| E. GitHub Actions + Claude Code | Runs in CI | `CLAUDE_CODE_OAUTH_TOKEN` (plan) or API key + Actions minutes | Possible for repo-centric tasks; code leaves the machine | Not implemented |
| F. Agent SDK / `claude -p` with API key | Programmatic, pay-per-token | **Real API charges** | Most flexible; violates the $0 rule | **Not enabled; needs explicit approval** |
| G. Agent SDK / automation using subscription login on a server for others | Third parties routing subscription credentials | — | Anthropic terms disallow third-party apps routing requests via subscription credentials on behalf of users. Personal-script use of `setup-token`: unresolved in docs | **Do not do** until clarified |
| H. Remote Control (`claude remote-control`) | Phone drives a session on the PC | Plan usage | Needs PC on | Not used |

## Conclusions
- With the PC off, ALI HQ (control plane) stays up and queues work; **Claude execution requires a machine running Claude Code (A/B) or the official Routines trigger (D)**.
- No official source was found for a separate "Agent SDK credit" on subscriptions (one FAQ says it is not available). Do not assume free programmatic cloud usage.
- ALI HQ's `cloud` worker class remains **disabled**; sensitive data is never routed there.
- Subscription % remaining is never displayed (not exposed). Usage shows MEASURED tokens and API-equivalent cost only.
- Next verification (owner action, $0): create one Routine in the claude.ai UI and test `/fire` with curl from the owner's machine; then decide whether to add a `routine` executor (result retrieval is the open design problem).
