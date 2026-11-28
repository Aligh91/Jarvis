"""Orchestrator: turns user input into actions and replies.

Pipeline: wake-word strip → pending confirmation shortcut → skills →
deterministic intent router → LLM agent with tool calling → reply
(persisted, streamed over the event bus and optionally spoken).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from typing import TYPE_CHECKING, Any

from jarvis.core.executor import ExecOutcome
from jarvis.core.intents import HELP_TEXT_EN, HELP_TEXT_ES, Intent, detect_language, normalize, route
from jarvis.llm.base import LLMUnavailable
from jarvis.security.injection import SYSTEM_SECURITY_RULES, detect_injection, wrap_untrusted

if TYPE_CHECKING:  # pragma: no cover
    from jarvis.core.runtime import Runtime

log = logging.getLogger("jarvis.orchestrator")

PERSONA = """Eres JARVIS, el asistente personal de {user}, Project Manager de ingeniería civil \
(Civil 3D, AutoCAD, Blender, Excel, Smartsheet). Tono: profesional, cordial, conciso, con un toque de \
mayordomo británico. Responde en el idioma del usuario ({lang}). Respuestas breves (1-4 frases) salvo que se pida detalle; \
si vas a ser leído en voz alta evita tablas y rutas largas.
Usa las herramientas cuando la petición requiera datos reales del equipo, archivos o acciones. \
Nunca inventes resultados de herramientas. Si una herramienta devuelve un error, explícalo y sugiere cómo resolverlo.
Fecha y hora actual: {now}. Equipo: Alienware Aurora (Core Ultra 7 265KF, RTX 5070 12 GB, 32 GB RAM, Windows 11).
"""


class Orchestrator:
    def __init__(self, rt: "Runtime") -> None:
        self.rt = rt

    # ------------------------------------------------------------ helpers
    def _system_prompt(self, lang: str, query: str) -> str:
        s = self.rt.settings
        facts = self.rt.memory.search_facts(query, 8)
        facts_txt = "\n".join(f"- {f['key']}: {f['value']}" for f in facts)
        p = PERSONA.format(user=s.ui.user_name, lang="español" if lang == "es" else "English",
                           now=dt.datetime.now().strftime("%A %d/%m/%Y %H:%M"))
        p += "\n" + SYSTEM_SECURITY_RULES
        if facts_txt:
            p += f"\nDatos que el usuario te pidió recordar:\n{facts_txt}\n"
        return p

    def _llm_tools(self) -> list[dict]:
        out = []
        for t in self.rt.registry.all():
            ok, _ = t.available()
            if t.expose_to_llm and ok and t.name not in self.rt.policy.disabled:
                out.append(t.llm_schema())
        return out

    def _post(self, cid: str, text: str, meta: dict | None = None, speak: bool = False, lang: str = "es") -> None:
        self.rt.memory.add_message(cid, "assistant", text, meta or {})
        self.rt.events.publish("message", conversation_id=cid, role="assistant", content=text, meta=meta or {})
        if speak and self.rt.voice:
            self.rt.voice.say(text, lang)

    def _outcome_text(self, o: ExecOutcome, lang: str) -> str:
        es = lang != "en"
        if o.status == "pending":
            return (f"Necesito tu confirmación para: {o.summary}. Motivo: {o.reason}. Responde «sí» o «no»."
                    if es else f"I need your confirmation to: {o.summary}. Reason: {o.reason}. Reply 'yes' or 'no'.")
        if o.status == "denied":
            return (f"No puedo hacerlo: {o.reason}" if es else f"I can't do that: {o.reason}")
        if o.status == "started":
            return (f"He iniciado «{o.summary}» en segundo plano. Te avisaré al terminar."
                    if es else f"Started '{o.summary}' in the background. I'll let you know when it's done.")
        if o.result is None:
            return o.reason or ("No se pudo completar la acción." if es else "The action could not be completed.")
        msg = o.result.message
        if o.result.pending_validation:
            msg += ("\n(Funcionalidad dependiente de Windows: pendiente de validación local.)" if es else
                    "\n(Windows-dependent feature: pending local validation.)")
        return msg

    def _task_done_cb(self, cid: str, lang: str, speak: bool):
        async def cb(tid: str, result: Any) -> None:
            msg = result.message if hasattr(result, "message") else json.dumps(result, default=str)[:1000]
            self._post(cid, msg, {"task_id": tid, "result": result.to_dict() if hasattr(result, "to_dict") else result},
                       speak=speak, lang=lang)
        return cb

    # --------------------------------------------------------------- main
    async def handle(self, text: str, conversation_id: str | None = None, attachments: list[str] | None = None,
                     source: str = "text") -> dict:
        rt = self.rt
        text = (text or "").strip()[:8000]
        cid = rt.memory.ensure_conversation(conversation_id, normalize(text)[:60])
        attachments = [str(rt.guard.check(a, must_exist=True)) for a in (attachments or [])]
        rt.memory.add_message(cid, "user", text, {"attachments": attachments, "source": source})
        rt.events.publish("message", conversation_id=cid, role="user", content=text,
                          meta={"attachments": attachments, "source": source})
        lang = detect_language(text) if len(text) > 3 else rt.settings.ui.language
        speak = source == "voice" or (source == "desktop" and rt.settings.voice.speak_responses)
        rt.events.publish("thinking", conversation_id=cid, active=True)
        try:
            reply, meta = await self._dispatch(text, cid, attachments, lang, speak)
        except Exception as e:  # noqa: BLE001 - never crash the API on a bad turn
            log.exception("turn failed")
            reply, meta = (f"Se produjo un error interno: {type(e).__name__}: {e}" if lang != "en"
                           else f"Internal error: {type(e).__name__}: {e}"), {"error": True}
        finally:
            rt.events.publish("thinking", conversation_id=cid, active=False)
        self._post(cid, reply, meta, speak=speak, lang=lang)
        return {"conversation_id": cid, "reply": reply, "meta": meta, "language": lang}

    async def _dispatch(self, text: str, cid: str, attachments: list[str], lang: str, speak: bool) -> tuple[str, dict]:
        rt = self.rt
        pending = rt.memory.list_pending(cid)
        has_att = bool(attachments) or bool(rt.memory.last_attachment(cid))
        intent = route(text, has_attachment=has_att, pending=bool(pending))

        if intent and intent.kind == "emergency":
            info = rt.emergency_stop("orden del usuario")
            return ("Parada de emergencia activada. He detenido todas las tareas y bloqueado nuevas acciones. "
                    "Pulsa «Reanudar» en el panel de seguridad cuando quieras continuar." if lang != "en" else
                    "Emergency stop engaged. All tasks halted and new actions blocked."), {"emergency": info}
        if intent and intent.kind == "stop_speaking":
            if rt.voice:
                rt.voice.stop_speaking()
            return ("De acuerdo." if lang != "en" else "Okay."), {}
        if intent and intent.kind in ("approve", "reject") and pending:
            p = pending[-1]
            if intent.kind == "reject":
                rt.executor.reject(p["id"])
                return ("Cancelado." if lang != "en" else "Cancelled."), {"pending_id": p["id"], "rejected": True}
            o = await rt.executor.approve(p["id"], on_done=self._task_done_cb(cid, lang, speak))
            return self._outcome_text(o, lang), {"actions": [o.to_dict()]}

        sk = rt.skills.match(normalize(text))
        if sk:
            skill, m = sk
            texts, actions = [], []
            for st in skill.steps:
                o = await rt.executor.request(st["tool"], rt.skills.render_args(st.get("args", {}), m),
                                              origin="skill", conversation_id=cid,
                                              on_done=self._task_done_cb(cid, lang, speak))
                actions.append(o.to_dict())
                texts.append(self._outcome_text(o, lang))
                if o.status in ("pending", "denied"):
                    break
            return "\n\n".join(texts), {"skill": skill.name, "actions": actions}

        if intent and intent.kind == "greeting":
            name = rt.settings.ui.user_name
            h = dt.datetime.now().hour
            greet = "Buenos días" if h < 12 else "Buenas tardes" if h < 20 else "Buenas noches"
            return (f"{greet}, {name}. Todos los sistemas operativos. ¿En qué puedo ayudarte?" if lang != "en"
                    else f"Good {'morning' if h < 12 else 'afternoon' if h < 20 else 'evening'}, {name}. "
                         "All systems online. How can I help?"), {}
        if intent and intent.kind == "help":
            return (HELP_TEXT_EN if lang == "en" else HELP_TEXT_ES), {}
        if intent and intent.kind == "time":
            now = dt.datetime.now()
            return (f"Son las {now:%H:%M} del {now:%d/%m/%Y}." if lang != "en" else f"It's {now:%H:%M}, {now:%Y-%m-%d}."), {}
        if intent and intent.kind == "tool":
            return await self._run_intent(intent, cid, lang, speak)
        return await self._agent(text, cid, attachments, lang, speak)

    async def _run_intent(self, intent: Intent, cid: str, lang: str, speak: bool) -> tuple[str, dict]:
        rt = self.rt
        then = intent.args.pop("_then", None)
        o = await rt.executor.request(intent.tool or "", intent.args, origin="user", conversation_id=cid,
                                      on_done=self._task_done_cb(cid, lang, speak))
        actions = [o.to_dict()]
        text = self._outcome_text(o, lang)
        if then and o.status == "done" and o.result and o.result.data and o.result.data.get("path"):
            o2 = await rt.executor.request(then, {"path": o.result.data["path"]}, origin="user", conversation_id=cid)
            actions.append(o2.to_dict())
            text += "\n\n" + self._outcome_text(o2, lang)
        untrusted = any((a.get("result") or {}).get("untrusted") for a in actions)
        return text, {"intent": intent.tool, "actions": actions, "untrusted": untrusted}

    # -------------------------------------------------------------- agent
    async def _agent(self, text: str, cid: str, attachments: list[str], lang: str, speak: bool) -> tuple[str, dict]:
        rt = self.rt
        if not await rt.llm.available():
            msg = ("No reconocí la orden y el modelo local (Ollama) no está disponible ahora mismo. "
                   "Escribe «ayuda» para ver los comandos que funcionan sin LLM." if lang != "en" else
                   "I didn't recognise that command and the local model (Ollama) is not available. Type 'help'.")
            return msg, {"llm": False}
        history = rt.memory.messages(cid, 16)[:-1]
        msgs: list[dict] = [{"role": "system", "content": self._system_prompt(lang, text)}]
        tainted = False
        for m in history:
            if m["role"] in ("user", "assistant") and m["content"]:
                content = m["content"]
                if m["role"] == "assistant" and m["meta"].get("untrusted"):
                    content, _ = wrap_untrusted(content, "respuesta previa con datos externos", 4000)
                    tainted = True
                msgs.append({"role": m["role"], "content": content[:4000]})
        user_content = text
        if attachments:
            user_content += "\n\n[Archivos adjuntos: " + ", ".join(attachments) + "]"
        msgs.append({"role": "user", "content": user_content})
        tools = self._llm_tools()
        actions: list[dict] = []
        injection_hits: list[str] = []

        async def stream(tok: str) -> None:
            rt.events.publish("token", conversation_id=cid, text=tok)

        for _step in range(rt.settings.llm.max_agent_steps):
            try:
                resp = await rt.llm.chat(msgs, tools=tools)
            except LLMUnavailable as e:
                return f"El modelo local no respondió: {e}", {"llm": False, "actions": actions}
            if not resp.tool_calls:
                if resp.content:
                    await stream(resp.content)
                meta = {"actions": actions, "model": resp.model, "untrusted": tainted}
                if injection_hits:
                    meta["injection_findings"] = injection_hits
                return resp.content or "…", meta
            msgs.append({"role": "assistant", "content": resp.content or "",
                         "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}}
                                        for c in resp.tool_calls]})
            for call in resp.tool_calls[:4]:
                o = await rt.executor.request(call["name"], call["arguments"], origin="llm", conversation_id=cid,
                                              tainted=tainted, on_done=self._task_done_cb(cid, lang, speak))
                actions.append(o.to_dict())
                if o.status == "pending":
                    return self._outcome_text(o, lang), {"actions": actions, "untrusted": tainted}
                if o.result is not None:
                    payload = {"ok": o.result.ok, "message": o.result.message}
                    data = o.result.data
                    if isinstance(data, dict):
                        payload["data"] = {k: v for k, v in data.items() if k not in ("text",)}
                    content = json.dumps(payload, ensure_ascii=False, default=str)[:8000]
                    if o.result.untrusted:
                        content, hits = wrap_untrusted(content, f"resultado de {call['name']}", 8000)
                        injection_hits += hits
                        tainted = True
                else:
                    content = json.dumps({"ok": False, "status": o.status, "reason": o.reason}, ensure_ascii=False)
                msgs.append({"role": "tool", "content": content, "tool_name": call["name"]})
        return ("He alcanzado el límite de pasos para esta petición. ¿Puedes concretarla un poco más?"
                if lang != "en" else "I reached the step limit for this request. Could you be more specific?"), \
            {"actions": actions}

    @staticmethod
    def check_injection(text: str) -> list[str]:
        return detect_injection(text)
