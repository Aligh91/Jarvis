"""Generate official Claude Code custom subagent files (.claude/agents/*.md) from agents/*.json for configured agents."""
import json
from .config import ROOT


def sync():
    out = ROOT / ".claude" / "agents"; out.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted((ROOT / "agents").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        p = out / f"{d['agent_id']}.md"
        if not d["functional"]:
            p.unlink(missing_ok=True); continue
        tools = ", ".join(d["authorized_tools"])
        desc = f"{d['role']} of ALI HQ ({d['department']}). " + "; ".join(d["required_capabilities"])
        p.write_text(f"---\nname: {d['agent_id']}\ndescription: {desc}\ntools: {tools}\nmodel: {d['model']}\n---\n{d['system_instructions']}\n", encoding="utf-8")
        n += 1
    return f"wrote {n} subagent definitions to {out}"
