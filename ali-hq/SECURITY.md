# Security (updated phase 2)

## Implemented & verified (Linux)
- **Owner authentication**: single owner, scrypt password (≥12 chars), server-side sessions (hashed sid, idle 12h / absolute 7d), HttpOnly+SameSite=Strict cookie (Secure behind TLS), CSRF token, login throttling (5 fails/5 min/IP → 429), password change revokes all sessions, revoke-all, audit log. Tests: `tests/test_auth.py` (11), `tests/ui_login_check.js` (8, real browser).
- **Machine auth**: per-worker tokens (stored hashed, shown once, revocable); the worker token cannot post events. Agents get a **run-scoped HMAC event token** (identity forced from the run record); the hook falls back to an events-only observer token.
- **Unauthorized execution**: tasks can only be created by the authenticated owner; finished runs never self-complete (human `accept()` only); `POST /api/halt` emergency stop; claim refuses while halted.
- **Network**: loopback bind by default; non-loopback requires owner password + TLS (`--tls-cert/--tls-key`) or `--behind-https-proxy`; Host allowlist (`ALIHQ_ALLOWED_HOSTS`); HSTS/X-Frame-Options/Referrer-Policy. TLS 1.2+ serving tested with a self-signed cert. **Not published to the Internet.**
- **Bash/Python outside authorized directories — RESOLVED ON LINUX with an OS sandbox, verified live.** The worker injects Claude Code's native sandbox (bubblewrap) per task via `--settings`: writes only to the task workspace (+explicit grants), reads denied for `$HOME`, `ALIHQ_HOME`, `/tmp`, `/var/tmp`, `/root`, `/home`, `/mnt`, `/media`, `/srv` (workspace re-allowed), no network, `failIfUnavailable`, no unsandboxed escape; Read/Write/Edit are path-scoped by permission rules. `tests/live_security.py` gives a worst-case red-team agent **unrestricted `Bash`** and independently checks: outside write (tmp/home/sibling workspace) ✔, outside read (tmp/home/control-plane secrets/symlink/Grep) ✔, executing an outside script ✔, network exfil to a local listener ✔, env leak of the worker token ✔, positive control (inside write + python works) ✔ → **11/11 PASS** (first run found 3 real leaks: reads outside `$HOME`; fixed by widening denyRead; also an unread-body keep-alive desync in the HTTP server, fixed).
- **Secrets**: tokens/passwords only as hashes in SQLite; secret files `chmod 600` (POSIX); prompts/tool output never stored in events. `python -m hq selftest-security` re-checks this posture on any machine.

## Windows strategy (NOT TESTED on Windows)
Claude Code's native sandbox does **not** support native Windows. Therefore on Windows the worker **removes every Bash tool** (`effective_tools`) — agents get path-scoped Read/Write/Edit, Grep/Glob, and allowlisted scripts only. For Bash-capable agents on the PC use **WSL2** (supported; run the worker inside WSL), or a dedicated low-privilege Windows user / Windows Sandbox VM (manual, not automated). The `//c/Users/...` rule form and `icacls` hardening are documented-but-unverified; run `python -m hq selftest-security` and `ALIHQ_LIVE=1 python tests\live_claude.py` on the PC.

## Residual risks / honest limits
- Claude's docs state Bash sandboxing is not a full security boundary; kernel/bwrap escapes are out of scope. Verified = the probes above, on Linux/bwrap, one Claude Code version (2.1.346).
- Reads of system dirs outside the deny list (e.g. `/etc`, `/usr`) remain allowed (needed to run Python). Sensitive data should not live there.
- Hooks/agents can still be asked to leak *workspace* data in their output (that is their job); network is off for Bash but the Claude API connection itself is the agent runtime.
- Open-local mode (no password set, loopback only) trusts any local process; set a password if the PC is shared.
- Run-token/observer scheme and cloud worker class: cloud worker disabled; remote control-plane exposure unverified beyond simulation.
Never commit `config.json`, `*.token`, `*.db`, `server.secret`.
