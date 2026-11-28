"""Async publish/subscribe event bus used to stream state to the UIs."""
from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any


class EventBus:
    def __init__(self, history: int = 300) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.history: deque[dict] = deque(maxlen=history)
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, type_: str, **data: Any) -> dict:
        evt = {"type": type_, "ts": time.time(), **data}
        if type_ not in ("token", "hardware", "audio_level"):
            self.history.append(evt)
        for q in list(self._subs):
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                pass
        return evt

    def publish_threadsafe(self, type_: str, **data: Any) -> None:
        """Publish from a non-async thread (voice loop, hotkeys, tray)."""
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(lambda: self.publish(type_, **data))
        else:
            self.publish(type_, **data)
