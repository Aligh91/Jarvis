# Agents
Profiles: `agents/NN-<id>.json` (regenerate skeleton with `scripts/gen_agents.py`; edit JSON afterwards). `python -m hq sync-agents` writes official Claude Code subagent files to `.claude/agents/` for configured agents.

| # | Agent | Dept | Status | Default policy |
|---|---|---|---|---|
|01|Atlas — Chief of Staff|Executive|**CONFIGURED, functional (tested live)**|ANY|
|02|Marina — Civil Engineering Assistant|Engineering|**functional (tested live)**|ANY|
|03|Dexter — CAD Specialist|Engineering|NOT_CONFIGURED|LOCAL_ONLY (needs AutoCAD)|
|04|Quinn — QA/QC Reviewer|Engineering|**functional (tested live)**|ANY|
|05|Reg — Regulatory Researcher|Engineering|NOT_CONFIGURED|ANY|
|06|Dev — Software Developer|Technology|**functional (tested live)**|ANY|
|07|Auto — Automation Engineer|Technology|**functional (tested live)**|ANY|
|08|Sentinel — IT & Security|Technology|NOT_CONFIGURED|LOCAL_ONLY|
|09|Nova — Content Strategist|Creative|NOT_CONFIGURED|ANY|
|10|Reel — Video Producer|Creative|NOT_CONFIGURED|LOCAL_ONLY (GPU 8 GB)|
|11|Penny — Financial Analyst|Admin|NOT_CONFIGURED|LOCAL_ONLY, sensitive|
|12|Iris — Personal Exec. Assistant|Admin|NOT_CONFIGURED|LOCAL_PREFERRED, sensitive|

Each profile holds: id, name, role, department, system instructions, authorized tools, authorized directories (task workspace only), capabilities, security restrictions, output format, acceptance criteria, execution policy, model, max turns, concurrency (1/agent), cost cap ($0). Tasks assigned to NOT_CONFIGURED agents become BLOCKED. To activate one: set `"status":"CONFIGURED","functional":true`, review tools, add a live test.
