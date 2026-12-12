# Cloud options (research date 2026-12; secondary search snippets + official doc URLs, **prices not independently verified** → classification conservative)
Separate layers: hosting UI/API ≠ DB ≠ orchestration ≠ **running agents** (needs Claude Code + auth + billing; a free web host does not give free agents).
| Option | Layer | Class | Notes |
|---|---|---|---|
|Cloudflare Workers + D1 (+Pages)|frontend/backend/DB|FREE_WITH_LIMITATIONS|D1 free: 5 M rows read/day, 100 k written/day, 10 DBs, 500 MB each, 5 GB total; free-tier queries fail once exceeded (changelog 2026-09-01). Sufficient for a single-user task queue. Code is JS/TS → would need a rewrite of `hq/server.py` (NOT_VERIFIED effort). Source: developers.cloudflare.com/d1/platform/limits, /pricing|
|Supabase / Firebase / Vercel / Render|DB / backend|NOT_VERIFIED|free tiers exist but pausing/sleeping/quotas not checked this session|
|Oracle Cloud Always Free VM|backend (could run `hq` as-is)|NOT_VERIFIED|would run Python unchanged; requires card/signup; reclaim risk unverified|
|GitHub (private repo as queue / Actions)|orchestration|FREE_WITH_LIMITATIONS|Actions minutes capped; a Claude Code session reportedly exhausted a monthly allotment (anthropics/claude-code issue). Not for long agent runs|
|Claude Code on the web / scheduled tasks ("routines")|agent execution|INCLUDED_IN_EXISTING_SUBSCRIPTION (per docs: runs count against account usage; research preview)|Official, needs GitHub repo access; no programmatic hook into ALI HQ verified → **cloud worker stays disabled**|
|Tailscale (remote access to local control plane)|access|NOT_VERIFIED (free personal tier believed)|simplest path to iPhone access without open ports; needs approval|
Recommendation (needs approval): Phase 7 = Tailscale to the PC; Phase 8 = move only control plane+DB to a free host, keep execution on the PC; consider Claude Code scheduled tasks for public-research jobs after verifying billing. No service activated.


> Phase 2 recommendation: run the (Claude-less) control plane on an always-on device you own + Tailscale serve ($0). Oracle Always Free is NOT_VERIFIED/risky; Cloudflare D1/Workers would require rewriting the control plane (not stdlib Python). Claude execution options: CLOUD_EXECUTION.md. Prices/free tiers here come from secondary sources and must be re-checked.
