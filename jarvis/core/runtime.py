"""Runtime container: wires every subsystem together."""
from __future__ import annotations

import asyncio
import importlib
import logging
import time

from jarvis.config import Settings, load_settings, save_settings
from jarvis.core.events import EventBus
from jarvis.core.executor import Executor
from jarvis.core.procs import ProcessTracker
from jarvis.core.tasks import TaskManager
from jarvis.llm.base import ChatResponse, LLMUnavailable
from jarvis.llm.external import AnthropicProvider
from jarvis.llm.ollama import OllamaProvider
from jarvis.memory.store import MemoryStore
from jarvis.security.paths import PathGuard
from jarvis.security.permissions import PermissionPolicy
from jarvis.skills.manager import SkillManager
from jarvis.tools.base import REGISTRY, ToolRegistry

log = logging.getLogger("jarvis")

TOOL_MODULES = [
    "jarvis.tools.hardware", "jarvis.tools.system", "jarvis.tools.files", "jarvis.tools.documents",
    "jarvis.tools.personal", "jarvis.engineering.tools", "jarvis.integrations.tools",
]


def load_tool_modules() -> None:
    for m in TOOL_MODULES:
        importlib.import_module(m)


class LLMRouter:
    """Local first. External provider only when explicitly enabled and allowed."""

    def __init__(self, rt: "Runtime") -> None:
        self.rt = rt
        self._avail_cache: tuple[float, bool] = (0.0, False)

    async def available(self) -> bool:
        if self.rt.settings.llm.provider == "offline":
            return False
        now = time.monotonic()
        if now - self._avail_cache[0] < 10:
            return self._avail_cache[1]
        ok = await self.rt.ollama.available() or await self.rt.external.available()
        self._avail_cache = (now, ok)
        return ok

    def invalidate(self) -> None:
        self._avail_cache = (0.0, False)

    async def chat(self, messages: list[dict], **kw) -> ChatResponse:
        if self.rt.settings.llm.provider == "offline":
            raise LLMUnavailable("Modo sin LLM")
        if await self.rt.ollama.available():
            return await self.rt.ollama.chat(messages, **kw)
        if await self.rt.external.available() and not kw.get("images"):
            kw.pop("tools", None)
            return await self.rt.external.chat(messages, **kw)
        self.invalidate()
        raise LLMUnavailable("Ollama no está disponible. Inícialo con START.ps1 o 'ollama serve'.")


class Runtime:
    def __init__(self, settings: Settings | None = None, memory: MemoryStore | None = None,
                 registry: ToolRegistry | None = None, ollama: OllamaProvider | None = None,
                 enable_voice: bool = True) -> None:
        load_tool_modules()
        self.settings = settings or load_settings()
        self.events = EventBus()
        self.memory = memory or MemoryStore()
        self.registry = registry or REGISTRY
        self.procs = ProcessTracker()
        self.tasks = TaskManager(self.memory, self.events)
        self.lockdown = False
        self.started_at = time.time()
        self.apply_settings(self.settings, persist=False)
        self.ollama = ollama or OllamaProvider(self.settings.llm)
        self.external = AnthropicProvider(self.settings)
        self.llm = LLMRouter(self)
        self.executor = Executor(self)
        self.skills = SkillManager(self.settings.integrations.get("_skills", {}).get("disabled", []))
        from jarvis.core.orchestrator import Orchestrator
        self.orchestrator = Orchestrator(self)
        self.voice = None
        from jarvis.voice.service import VoiceService
        self.voice = VoiceService(self.settings.voice, self.events, self._on_voice_utterance)
        self.enable_voice = enable_voice
        self._bg: list[asyncio.Task] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    # ----------------------------------------------------------- settings
    def apply_settings(self, settings: Settings, persist: bool = True) -> None:
        self.settings = settings
        self.guard = PathGuard(settings.security.authorized_dirs, settings.security.scripts_dir)
        self.policy = PermissionPolicy(settings.security.tool_policies, settings.security.disabled_tools)
        if hasattr(self, "ollama"):
            self.ollama.s = settings.llm
            self.external.settings = settings
            self.llm.invalidate()
        if getattr(self, "voice", None) is not None:
            self.voice.s = settings.voice
            self.voice.stt.s = settings.voice
            self.voice.tts.s = settings.voice
        if persist:
            save_settings(settings)

    # ---------------------------------------------------------- lifecycle
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.events.bind_loop(self._loop)
        self._bg.append(asyncio.create_task(self._reminder_loop()))
        self._bg.append(asyncio.create_task(self._hardware_loop()))
        if self.enable_voice and self.settings.voice.enabled:
            ok = await asyncio.to_thread(self.voice.start)
            if not ok:
                log.warning("Voz no iniciada: %s", self.voice.last_error)

    async def stop(self) -> None:
        for t in self._bg:
            t.cancel()
        self.tasks.cancel_all()
        if self.voice:
            self.voice.stop()

    def _on_voice_utterance(self, text: str, lang: str) -> None:
        if self._loop:
            asyncio.run_coroutine_threadsafe(self.orchestrator.handle(text, source="voice"), self._loop)

    async def _reminder_loop(self) -> None:
        while True:
            try:
                for r in self.memory.due_reminders():
                    self.memory.set_reminder_status(r["id"], "fired")
                    self.events.publish("notification", title="Recordatorio", body=r["text"], kind="reminder")
                    if self.voice and self.settings.voice.speak_responses:
                        self.voice.say(f"Recordatorio: {r['text']}", self.settings.ui.language)
            except Exception as e:  # noqa: BLE001
                log.exception("reminder loop: %s", e)
            await asyncio.sleep(10)

    async def _hardware_loop(self) -> None:
        from jarvis.tools.hardware import snapshot
        while True:
            try:
                if self.events._subs:
                    snap = await asyncio.to_thread(snapshot)
                    self.events.publish("hardware", data=snap)
            except Exception as e:  # noqa: BLE001
                log.debug("hardware loop: %s", e)
            await asyncio.sleep(2.0)

    # ---------------------------------------------------------- emergency
    def emergency_stop(self, reason: str = "usuario") -> dict:
        self.lockdown = True
        cancelled = self.tasks.cancel_all()
        killed = self.procs.kill_all()
        pending = self.memory.cancel_all_pending()
        if self.voice:
            self.voice.stop_speaking()
        self.memory.audit("EMERGENCY_STOP", {"reason": reason}, "lockdown", "ok", "user",
                          f"tasks={cancelled} procs={killed} pending={pending}")
        info = {"lockdown": True, "tasks_cancelled": cancelled, "processes_killed": killed,
                "pending_cancelled": pending}
        self.events.publish("emergency", **info)
        return info

    def emergency_reset(self) -> None:
        self.lockdown = False
        self.memory.audit("EMERGENCY_RESET", {}, "unlock", "ok", "user")
        self.events.publish("emergency", lockdown=False)
