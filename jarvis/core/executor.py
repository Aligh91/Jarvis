"""Tool executor: the single choke point where every action is authorised,
audited and run."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis.security.paths import AccessDenied
from jarvis.security.permissions import Decision, PolicyInput
from jarvis.tools.base import ToolContext, ToolResult

if TYPE_CHECKING:  # pragma: no cover
    from jarvis.core.runtime import Runtime


@dataclass
class ExecOutcome:
    status: str  # done | failed | denied | pending | started
    tool: str
    args: dict
    result: ToolResult | None = None
    pending_id: str | None = None
    task_id: str | None = None
    reason: str = ""
    summary: str = ""

    def to_dict(self) -> dict:
        return {"status": self.status, "tool": self.tool, "args": self.args,
                "result": self.result.to_dict() if self.result else None, "pending_id": self.pending_id,
                "task_id": self.task_id, "reason": self.reason, "summary": self.summary}


class Executor:
    def __init__(self, runtime: "Runtime") -> None:
        self.rt = runtime

    async def request(self, tool_name: str, args: dict | None, *, origin: str = "user",
                      conversation_id: str | None = None, tainted: bool = False,
                      background: bool | None = None, on_done=None) -> ExecOutcome:
        args = args or {}
        tool = self.rt.registry.get(tool_name)
        if tool is None:
            return ExecOutcome("failed", tool_name, args, reason=f"Herramienta desconocida: {tool_name}")
        ok, why = tool.available()
        if not ok:
            self.rt.memory.audit(tool_name, args, "deny", "unavailable", origin, why)
            return ExecOutcome("denied", tool_name, args, reason=why)
        try:
            args = tool.validate_args(args)
        except (ValueError, TypeError) as e:
            return ExecOutcome("failed", tool_name, args, reason=str(e))
        summary = tool.describe_action(args)
        decision, reason = self.rt.policy.decide(PolicyInput(
            tool_name=tool.name, risk=tool.risk, default_policy=tool.default_policy, origin=origin,
            tainted=tainted, lockdown=self.rt.lockdown, safe_in_lockdown=tool.safe_in_lockdown))
        if decision == Decision.DENY:
            self.rt.memory.audit(tool.name, args, "deny", "blocked", origin, reason)
            self.rt.events.publish("action", tool=tool.name, status="denied", summary=summary, reason=reason)
            return ExecOutcome("denied", tool.name, args, reason=reason, summary=summary)
        if decision == Decision.CONFIRM:
            pid = self.rt.memory.add_pending(tool.name, args, conversation_id, origin, summary, reason,
                                             self.rt.settings.security.confirmation_timeout_s)
            self.rt.memory.audit(tool.name, args, "confirm", "pending", origin, reason)
            self.rt.events.publish("confirmation_required", id=pid, tool=tool.name, summary=summary,
                                   reason=reason, risk=tool.risk.name, conversation_id=conversation_id)
            return ExecOutcome("pending", tool.name, args, pending_id=pid, reason=reason, summary=summary)
        return await self._run(tool.name, args, origin, conversation_id, tainted, "allow", background, on_done)

    async def approve(self, pending_id: str, approver: str = "user", on_done=None) -> ExecOutcome:
        p = self.rt.memory.get_pending(pending_id)
        if not p or p["status"] != "pending":
            return ExecOutcome("failed", p["tool"] if p else "?", {}, reason="Acción inexistente o ya resuelta")
        if self.rt.lockdown:
            return ExecOutcome("denied", p["tool"], p["args"], reason="Modo de emergencia activo")
        import time
        if p["expires_at"] < time.time():
            self.rt.memory.set_pending_status(pending_id, "expired")
            return ExecOutcome("failed", p["tool"], p["args"], reason="La confirmación ha caducado")
        if not self.rt.memory.set_pending_status(pending_id, "approved"):
            return ExecOutcome("failed", p["tool"], p["args"], reason="Acción ya resuelta")
        self.rt.events.publish("confirmation_resolved", id=pending_id, status="approved")
        tool = self.rt.registry.get(p["tool"])
        if tool is None or tool.name in self.rt.policy.disabled:
            return ExecOutcome("denied", p["tool"], p["args"], reason="Herramienta no disponible")
        return await self._run(p["tool"], p["args"], p["origin"], p["conversation_id"], False,
                               f"approved_by:{approver}", None, on_done)

    def reject(self, pending_id: str) -> bool:
        p = self.rt.memory.get_pending(pending_id)
        ok = self.rt.memory.set_pending_status(pending_id, "rejected")
        if ok and p:
            self.rt.memory.audit(p["tool"], p["args"], "reject", "cancelled", "user", "rechazado por el usuario")
            self.rt.events.publish("confirmation_resolved", id=pending_id, status="rejected")
        return ok

    async def _run(self, name: str, args: dict, origin: str, cid: str | None, tainted: bool, decision: str,
                   background: bool | None, on_done=None) -> ExecOutcome:
        tool = self.rt.registry.get(name)
        assert tool is not None
        summary = tool.describe_action(args)
        ctx = ToolContext(runtime=self.rt, origin=origin, conversation_id=cid, tainted=tainted)
        self.rt.events.publish("action", tool=name, status="running", summary=summary)

        async def invoke(task_id: str | None = None) -> ToolResult:
            ctx.task_id = task_id
            try:
                res = await tool.fn(ctx, **args)
            except AccessDenied as e:
                res = ToolResult(False, str(e))
            except FileNotFoundError as e:
                res = ToolResult(False, f"No encontrado: {e}")
            except asyncio.CancelledError:
                self.rt.memory.audit(name, args, decision, "cancelled", origin)
                raise
            except Exception as e:  # noqa: BLE001
                res = ToolResult(False, f"Error en {name}: {type(e).__name__}: {e}")
            self.rt.memory.audit(name, args, decision, "ok" if res.ok else "error", origin, res.message[:500])
            self.rt.events.publish("action", tool=name, status="done" if res.ok else "failed", summary=summary,
                                   message=res.message[:500])
            return res

        run_bg = tool.long_running if background is None else background
        if run_bg:
            tid = self.rt.tasks.start(name, summary, invoke, on_done)
            return ExecOutcome("started", name, args, task_id=tid, summary=summary)
        res = await invoke()
        return ExecOutcome("done" if res.ok else "failed", name, args, result=res, summary=summary)

    def tool_catalog(self) -> list[dict[str, Any]]:
        out = []
        for t in self.rt.registry.all():
            ok, why = t.available()
            out.append({
                "name": t.name, "description": t.description, "category": t.category, "risk": t.risk.name,
                "policy": self.rt.policy.tool_policies.get(t.name, "auto"),
                "default_policy": t.default_policy,
                "enabled": t.name not in self.rt.policy.disabled, "available": ok, "unavailable_reason": why,
                "platforms": list(t.platforms),
            })
        return sorted(out, key=lambda d: (d["category"], d["name"]))
