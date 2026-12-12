# Hybrid architecture
Today: control plane + worker both local (same PC). Already separated by an authenticated HTTP boundary (`/api/worker/*`, bearer token + worker id), so they can run on different machines.
- **Control plane without worker** works (tested: TEST35): tasks queue as WAITING_FOR_PC, UI/API fully usable.
- **Worker disconnect** → UNREACHABLE (>30 s) → OFFLINE (>120 s), *cause unknown* is stated. Running tasks lose lease → INTERRUPTED (never COMPLETED). Reconnect heartbeat reconciles: tasks the worker still runs are resumed, tasks it lost are INTERRUPTED; stale finish reports are ignored (no double effects).
- Worker rides out control-plane outages (retries `finish` for ~2.5 min).
- **Missing for true PC-off operation** (Phase 6–8, needs approval): host the control plane off the PC (DB migration SQLite→hosted), TLS + user auth, outbound-only worker connection, remote worker token issuance (`python -m hq worker-token <id> --env cloud`).
- Cloud worker interface = same worker protocol with `env=cloud`; sensitive data is never routed there (enforced in router). Cloud worker: **disabled/not implemented**.


> Phase 2: control plane/worker separation is exercised by `tests/sim_independent_plane.py` (simulation, one machine) and packaged in `deploy/`. Remote workers upload deliverable bytes (≤8 MB). See CLOUD_EXECUTION.md for what can run Claude without the PC.
