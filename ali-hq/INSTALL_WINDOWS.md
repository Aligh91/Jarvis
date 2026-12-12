# Installing ALI HQ on the Alienware (Windows 11)

**Everything below is UNTESTED on Windows** (built and tested on Linux). Run the diagnostics at the end and report results; do not assume it works.

1. Install Python 3.9+ from python.org (tick "Add to PATH"). Install Git. Install Claude Code and log in (`claude`).
2. `git clone https://github.com/Aligh91/Jarvis.git`, `cd Jarvis`, `git checkout claude/ali-hq-agent-system-8guwce`, `cd ali-hq`.
3. `python -m unittest discover -s tests -p "test_*.py"` — Windows results must be recorded in TEST_RESULTS.md (some path/permission tests may fail first time; that is useful data).
4. `python -m hq set-password` (owner password ≥12 chars; the UI asks for it once set).
5. `python -m hq selftest-security` — expected on native Windows: **WARN SELF01** (no native Bash sandbox ⇒ the worker strips every Bash tool; agents run with path-scoped Read/Write/Edit only, or allowlisted scripts). For Bash-capable agents use **WSL2** (sandbox supported there): install the repo + Claude Code inside WSL and run the worker in WSL.
6. `python -m hq doctor`, then `DIAGNOSE-ALI-HQ.bat`.
7. Hooks: `python scripts/install_hooks.py` (dry run shows the diff) → review → `--apply` (creates a backup, `--rollback` restores). Never edit `~/.claude/settings.json` by hand-pasting.
8. `START-ALI-HQ.bat` (loopback only, no auto-start with Windows). Open http://127.0.0.1:8765.
9. Worker config `%USERPROFILE%\.ali-hq\config.json`: `{"claude_enabled": true, "authorized_dirs": ["C:\\Users\\you\\Projects"]}`. Remote control plane: `python -m hq worker --url https://<host> --id alienware --token-file %USERPROFILE%\.ali-hq\worker.token`.

## Known Windows risks (open)
- Path-rule form `//c/Users/...` for Read/Write/Edit scoping is from docs, **not verified on Windows** → run `ALIHQ_LIVE=1 python tests\live_claude.py` (TEST39b/39c) and `tests\live_security.py` (SEC probes needing Bash will be skipped/stripped).
- File permissions use `icacls` best-effort (`hq/auth.py:_restrict`) — unverified.
- `.bat` start/stop scripts use PowerShell Start-Process + PID files — unverified.
- Windows Defender/SmartScreen may flag nothing, but Python subprocess spawning is untested.
