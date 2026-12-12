# Deploying the ALI HQ control plane off the Alienware

STATUS: kit prepared; **nothing here was deployed or built in the authoring environment**. What WAS tested is the architecture on one machine:
`python3 tests/sim_independent_plane.py` (13/13) — separate processes + separate homes, owner login, worker token, SIGKILL worker, create tasks, history, control-plane restart, reconnect.
That is a **simulation, not a cloud deployment**.

## Recommended ($0) path
1. Pick an always-on Linux device you already own (Raspberry Pi, mini PC, the Home Assistant host if it allows a Python process) — or a free VM (Oracle Always Free: terms/capacity changed in 2026, NOT_VERIFIED, idle reclamation risk).
2. `git clone` repo, `cd ali-hq`, `ALIHQ_HOME=/var/lib/ali-hq python3 -m hq set-password` (owner password, min 12 chars).
3. Run `deploy/ali-hq.service` (binds 127.0.0.1) and expose it ONLY through one of:
   - `tailscale serve --https=443 http://127.0.0.1:8765` (tailnet-only; iPhone installs Tailscale) — preferred; or
   - Cloudflare Tunnel (outbound-only; quick tunnels have no SLA; named tunnels need a domain) — optional, not verified.
   Set `ALIHQ_ALLOWED_HOSTS=<your tailnet host>`. `--behind-https-proxy` makes cookies `Secure` and refuses plain-HTTP non-loopback binds.
4. Register the Alienware as a worker: in the UI (Ops → Security) or `POST /api/workers/create {"worker_id":"alienware","env":"local"}`; save the token (shown once) to a file on the PC;
   `python -m hq worker --url https://<host> --id alienware --token-file C:\Users\you\.ali-hq\worker.token`.
   Non-loopback workers upload deliverable bytes (≤8 MB each) to the control plane; sensitive data classes are never routed to cloud workers.
5. When the PC is off: UI, history, task creation, approvals keep working; tasks wait (READY/WAITING_FOR_PC) until a worker connects.

## What the control plane does NOT do
Execute Claude. Claude runs only on workers. Cloud Claude options: see `../CLOUD_EXECUTION.md`.
