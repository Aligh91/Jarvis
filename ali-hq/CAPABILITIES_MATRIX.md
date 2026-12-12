# Capabilities matrix (verified in this session unless noted)
**Environment audited: Linux cloud container (NOT the Alienware).** Windows PC facts (Civil 3D, AutoCAD, WanGP, Home Assistant, SonicWall, GPU) are **UNVERIFIED — must be audited on the PC** (`python -m hq doctor`, worker caps detect GPU via nvidia-smi / AutoCAD folder).
| Item | Result |
|---|---|
|Claude Code|2.1.346; `claude -p --output-format json` works (authenticated here); flags used: `--permission-mode dontAsk`, `--allowedTools`, `--settings`, `--append-system-prompt`, `--model`, `--add-dir`, `--max-turns`|
|Python / SQLite / Git|3.13 / 3.53 / 2.43 (PC versions unverified; code needs ≥3.9, sqlite ≥3.24)|
|Hook events **observed firing** (real payloads)|SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, SubagentStart, SubagentStop, Stop, SessionEnd, PostToolUseFailure (seen when a tool was permission-denied)|
|Hook events registered but **not observed**|Notification, PermissionRequest, TaskCompleted (unverified; handled defensively)|
|Payload fields|session_id, transcript_path, cwd, prompt_id, model, tool_name/tool_use_id/tool_input (+tool_response on Post), agent_id/agent_type (subagents), reason (SessionEnd), last_assistant_message (Stop). Prompt, tool_response, last message are **dropped** by ALI HQ|
|Usage data|`claude -p` JSON gives tokens + `total_cost_usd` (= API-list-price equivalent, not billing). Subscription % remaining: **not available**|
|Custom subagents|`.claude/agents/*.md` generated for 5 agents|
|Agent Teams / Agent SDK|not used (not needed; avoids API billing risk)|
|Official cloud execution|Claude Code on the web + scheduled tasks exist (see CLOUD_OPTIONS). Programmatic use/billing rules reported inconsistently → **NOT_VERIFIED**, cloud worker stays disabled|
|MCP integrations on PC / existing skills / Home Assistant / WoL|**UNVERIFIED** (not reachable from this container)|
|GPU|none here; worker detects via nvidia-smi|
