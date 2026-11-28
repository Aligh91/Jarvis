"""LLM provider interface."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol


@dataclass
class ChatResponse:
    content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # [{"name":..., "arguments": {...}}]
    model: str = ""
    raw: Any = None


class LLMProvider(Protocol):
    name: str

    async def available(self) -> bool: ...

    async def chat(self, messages: list[dict], *, tools: list[dict] | None = None, model: str | None = None,
                   stream_cb=None, images: list[str] | None = None) -> ChatResponse: ...


class LLMUnavailable(RuntimeError):
    pass


async def collect(it: AsyncIterator[str]) -> str:
    out = []
    async for chunk in it:
        out.append(chunk)
    return "".join(out)
