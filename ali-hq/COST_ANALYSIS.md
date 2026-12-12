# Cost analysis
Authorized extra budget: **$0.00**. Current recurring cost: **$0** (stdlib, local SQLite, no hosted service).
- Claude usage through the worker consumes your existing subscription via your logged-in Claude Code. The `total_cost_usd` Claude Code prints is **API-list-price equivalent**, stored as `api_equiv_usd` and labelled API COST EQUIVALENT; `billed_usd` is NULL/UNAVAILABLE. Remaining-quota % is not exposed and is never shown.
- Secondary sources (June–July 2026) disagree on whether `claude -p`/Agent SDK/Actions usage draws from the normal subscription pool or a separate monthly credit → **verify on Anthropic's billing page before heavy automation**. Interactive-vs-programmatic accounting could change what "included" means. Treat large unattended runs as potentially billable until confirmed.
- Guards: tasks with estimated cost > budget need approval; rate-limit pause; concurrency default 2 (proposed, not an Anthropic limit); max turns per agent.
- Live test run used ~$X API-equivalent (see TEST_RESULTS.md).
