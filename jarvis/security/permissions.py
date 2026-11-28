"""Per-tool permission policy.

Decision matrix (``auto`` policy):

=============  ==========================================
Risk           Default decision
=============  ==========================================
READ           allow
WRITE          confirm
EXECUTE        confirm (tools may declare default allow)
EXTERNAL       confirm  (e-mail, messages, network upload)
DESTRUCTIVE    confirm  (can never be relaxed to allow)
ADMIN          confirm  (can never be relaxed to allow)
=============  ==========================================

Escalations:

* Emergency lockdown denies everything except READ tools flagged safe.
* If the request originated from the LLM while untrusted content (documents,
  web pages, file contents) is present in the context (``tainted``), any
  non-READ action is escalated to *confirm* even if the user set ``allow``.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum


class Risk(IntEnum):
    READ = 0
    WRITE = 1
    EXECUTE = 2
    EXTERNAL = 3
    DESTRUCTIVE = 4
    ADMIN = 5


class Decision(str, Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    DENY = "deny"


VALID_POLICIES = {"auto", "allow", "ask", "deny"}
NEVER_AUTO_ALLOW = {Risk.DESTRUCTIVE, Risk.ADMIN, Risk.EXTERNAL}


@dataclass
class PolicyInput:
    tool_name: str
    risk: Risk
    default_policy: str = "auto"
    origin: str = "user"  # user | llm | skill | schedule
    tainted: bool = False
    lockdown: bool = False
    safe_in_lockdown: bool = False


class PermissionPolicy:
    def __init__(self, tool_policies: dict[str, str] | None = None, disabled: list[str] | None = None):
        self.tool_policies = dict(tool_policies or {})
        self.disabled = set(disabled or [])

    def decide(self, inp: PolicyInput) -> tuple[Decision, str]:
        if inp.lockdown and not inp.safe_in_lockdown:
            return Decision.DENY, "Modo de emergencia activo: todas las acciones están bloqueadas."
        if inp.tool_name in self.disabled:
            return Decision.DENY, f"La herramienta '{inp.tool_name}' está deshabilitada."
        policy = self.tool_policies.get(inp.tool_name, "auto")
        if policy not in VALID_POLICIES:
            policy = "auto"
        if policy == "deny":
            return Decision.DENY, f"La política de '{inp.tool_name}' es denegar."
        if policy == "auto":
            policy = inp.default_policy if inp.default_policy in VALID_POLICIES - {"auto"} else (
                "allow" if inp.risk == Risk.READ else "ask")
        decision = Decision.ALLOW if policy == "allow" else Decision.CONFIRM
        reason = "política de la herramienta"
        if decision == Decision.ALLOW and inp.risk in NEVER_AUTO_ALLOW:
            decision, reason = Decision.CONFIRM, f"riesgo {inp.risk.name}: siempre requiere confirmación"
        if decision == Decision.ALLOW and inp.tainted and inp.origin != "user" and inp.risk > Risk.READ:
            decision, reason = Decision.CONFIRM, "el contexto contiene contenido no confiable (protección anti prompt-injection)"
        return decision, reason
