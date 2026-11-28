"""Background task manager with cancellation and progress events."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any, Awaitable, Callable

from jarvis.core.events import EventBus
from jarvis.memory.store import MemoryStore


class TaskManager:
    def __init__(self, memory: MemoryStore, events: EventBus) -> None:
        self.memory = memory
        self.events = events
        self._tasks: dict[str, asyncio.Task] = {}

    def start(self, kind: str, title: str, coro_factory: Callable[[str], Awaitable[Any]],
              on_done: Callable[[str, Any], Awaitable[None]] | None = None) -> str:
        tid = uuid.uuid4().hex[:12]
        self.memory.upsert_task(tid, kind=kind, title=title, status="running", progress=0)
        self.events.publish("task", id=tid, kind=kind, title=title, status="running", progress=0)

        async def runner() -> None:
            try:
                result = await coro_factory(tid)
                data = result.to_dict() if hasattr(result, "to_dict") else result
                status = "done" if (not isinstance(data, dict) or data.get("ok", True)) else "failed"
                self.memory.upsert_task(tid, status=status, progress=1, result=data)
                self.events.publish("task", id=tid, kind=kind, title=title, status=status, progress=1, result=data)
                if on_done:
                    try:
                        await on_done(tid, result)
                    except Exception:  # noqa: BLE001
                        pass
            except asyncio.CancelledError:
                self.memory.upsert_task(tid, status="cancelled")
                self.events.publish("task", id=tid, kind=kind, title=title, status="cancelled")
                raise
            except Exception as e:  # noqa: BLE001
                self.memory.upsert_task(tid, status="failed", error=str(e))
                self.events.publish("task", id=tid, kind=kind, title=title, status="failed", error=str(e))
            finally:
                self._tasks.pop(tid, None)

        self._tasks[tid] = asyncio.create_task(runner())
        return tid

    def progress(self, tid: str, value: float, note: str = "") -> None:
        self.memory.upsert_task(tid, progress=value)
        self.events.publish("task", id=tid, status="running", progress=value, note=note)

    def cancel(self, tid: str) -> bool:
        t = self._tasks.get(tid)
        if t and not t.done():
            t.cancel()
            return True
        return False

    def cancel_all(self) -> int:
        n = 0
        for tid in list(self._tasks):
            if self.cancel(tid):
                n += 1
        return n

    def active(self) -> list[str]:
        return [tid for tid, t in self._tasks.items() if not t.done()]

    async def wait(self, tid: str, timeout: float | None = None) -> None:
        t = self._tasks.get(tid)
        if t:
            await asyncio.wait({t}, timeout=timeout)
