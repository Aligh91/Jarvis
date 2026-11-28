"""Tool framework: definitions, registry and context."""
from __future__ import annotations

import inspect
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from jarvis.security.permissions import Risk

if TYPE_CHECKING:  # pragma: no cover
    from jarvis.core.runtime import Runtime


@dataclass
class ToolContext:
    runtime: "Runtime"
    origin: str = "user"  # user | llm | skill | schedule
    conversation_id: str | None = None
    tainted: bool = False
    task_id: str | None = None

    @property
    def settings(self):
        return self.runtime.settings

    @property
    def guard(self):
        return self.runtime.guard

    @property
    def memory(self):
        return self.runtime.memory


@dataclass
class ToolResult:
    ok: bool
    message: str = ""
    data: Any = None
    untrusted: bool = False  # True when data contains external/untrusted content
    artifacts: list[str] = field(default_factory=list)
    pending_validation: bool = False  # Windows-only path that has not been validated

    def to_dict(self) -> dict:
        return {"ok": self.ok, "message": self.message, "data": self.data, "untrusted": self.untrusted,
                "artifacts": self.artifacts, "pending_validation": self.pending_validation}


ToolFn = Callable[..., Awaitable[ToolResult]]


@dataclass
class Tool:
    name: str
    description: str
    fn: ToolFn
    parameters: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    risk: Risk = Risk.READ
    category: str = "general"
    default_policy: str = "auto"
    platforms: tuple[str, ...] = ()  # e.g. ("win32",) ; empty = all
    expose_to_llm: bool = True
    safe_in_lockdown: bool = False
    summarize: Callable[[dict], str] | None = None
    long_running: bool = False

    def available(self) -> tuple[bool, str]:
        if self.platforms and sys.platform not in self.platforms:
            return False, f"Solo disponible en {', '.join(self.platforms)}"
        return True, ""

    def describe_action(self, args: dict) -> str:
        if self.summarize:
            try:
                return self.summarize(args)
            except Exception:
                pass
        parts = ", ".join(f"{k}={v!r}" for k, v in args.items())
        return f"{self.name}({parts})"

    def llm_schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                  "parameters": self.parameters}}

    def validate_args(self, args: dict) -> dict:
        props = self.parameters.get("properties", {})
        required = self.parameters.get("required", [])
        clean: dict[str, Any] = {}
        for k, v in (args or {}).items():
            if k not in props:
                continue  # drop unknown args (model hallucinations)
            typ = props[k].get("type")
            if typ == "integer":
                v = int(v)
            elif typ == "number":
                v = float(v)
            elif typ == "boolean":
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "si", "sí")
            elif typ == "string":
                v = str(v)
                if "enum" in props[k] and v not in props[k]["enum"]:
                    raise ValueError(f"Valor inválido para {k}: {v}")
            elif typ == "array" and not isinstance(v, list):
                v = [v]
            clean[k] = v
        missing = [r for r in required if r not in clean or clean[r] in ("", None)]
        if missing:
            raise ValueError(f"Faltan parámetros: {', '.join(missing)}")
        return clean


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if not inspect.iscoroutinefunction(tool.fn):
            raise TypeError(f"Tool {tool.name} must be async")
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools)


REGISTRY = ToolRegistry()


def tool(name: str, description: str, *, parameters: dict | None = None, risk: Risk = Risk.READ,
         category: str = "general", default_policy: str = "auto", platforms: tuple[str, ...] = (),
         expose_to_llm: bool = True, safe_in_lockdown: bool = False,
         summarize: Callable[[dict], str] | None = None, long_running: bool = False,
         registry: ToolRegistry | None = None):
    def deco(fn: ToolFn) -> ToolFn:
        (registry or REGISTRY).register(Tool(
            name=name, description=description, fn=fn,
            parameters=parameters or {"type": "object", "properties": {}}, risk=risk, category=category,
            default_policy=default_policy, platforms=platforms, expose_to_llm=expose_to_llm,
            safe_in_lockdown=safe_in_lockdown, summarize=summarize, long_running=long_running,
        ))
        return fn
    return deco


def obj(properties: dict[str, dict], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


def s(desc: str, **kw: Any) -> dict:
    return {"type": "string", "description": desc, **kw}


def i(desc: str, **kw: Any) -> dict:
    return {"type": "integer", "description": desc, **kw}
