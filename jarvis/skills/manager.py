"""Skills: declarative macros (JSON) built from existing tools.

A skill is a JSON file in ``skills/`` (repo, built-in examples) or
``<JARVIS_HOME>/skills`` (user). It never contains code: every step is a
regular tool call that goes through the executor, so permissions, audit
and confirmations apply unchanged. Example::

    {
      "name": "morning_check",
      "description": "Estado del equipo y recordatorios",
      "triggers": ["^(buenos dias|morning check)$"],
      "steps": [{"tool": "system_status"}, {"tool": "list_reminders"}],
      "enabled": true
    }

Step args may reference regex groups from the trigger: ``"{1}"``.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from jarvis.config import jarvis_home, repo_root


@dataclass
class Skill:
    name: str
    description: str
    triggers: list[str]
    steps: list[dict]
    enabled: bool = True
    source: str = ""
    _compiled: list[re.Pattern] = field(default_factory=list, repr=False)

    def match(self, text: str) -> re.Match | None:
        for rx in self._compiled:
            m = rx.search(text)
            if m:
                return m
        return None


def skill_dirs() -> list[Path]:
    user = jarvis_home() / "skills"
    user.mkdir(parents=True, exist_ok=True)
    return [repo_root() / "skills", user]


class SkillManager:
    def __init__(self, disabled: list[str] | None = None) -> None:
        self.skills: dict[str, Skill] = {}
        self.errors: list[str] = []
        self.disabled = set(disabled or [])
        self.reload()

    def reload(self) -> None:
        self.skills.clear()
        self.errors.clear()
        for d in skill_dirs():
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.json")):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    sk = Skill(name=data["name"], description=data.get("description", ""),
                               triggers=list(data.get("triggers", [])), steps=list(data["steps"]),
                               enabled=bool(data.get("enabled", True)), source=str(f))
                    sk._compiled = [re.compile(t, re.I) for t in sk.triggers]
                    if any("tool" not in st for st in sk.steps):
                        raise ValueError("cada paso necesita 'tool'")
                    self.skills[sk.name] = sk
                except Exception as e:  # noqa: BLE001
                    self.errors.append(f"{f.name}: {e}")

    def match(self, text: str) -> tuple[Skill, re.Match] | None:
        for sk in self.skills.values():
            if not sk.enabled or sk.name in self.disabled:
                continue
            m = sk.match(text)
            if m:
                return sk, m
        return None

    @staticmethod
    def render_args(args: dict, m: re.Match) -> dict:
        out = {}
        for k, v in (args or {}).items():
            if isinstance(v, str):
                for idx, g in enumerate(m.groups(), 1):
                    v = v.replace("{" + str(idx) + "}", g or "")
            out[k] = v
        return out

    def list(self) -> list[dict]:
        return [{"name": s.name, "description": s.description, "triggers": s.triggers,
                 "steps": [st["tool"] for st in s.steps], "enabled": s.enabled and s.name not in self.disabled,
                 "source": s.source} for s in self.skills.values()]
