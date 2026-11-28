"""Ollama client (local LLM) – chat, streaming, tool calling and vision."""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any, Callable

import httpx

from jarvis.config import LLMSettings
from jarvis.llm.base import ChatResponse, LLMUnavailable

_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


class OllamaProvider:
    name = "ollama"

    def __init__(self, settings: LLMSettings, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings
        self._transport = transport

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.s.ollama_url, timeout=timeout or self.s.request_timeout,
                                 transport=self._transport, trust_env=False)

    async def available(self) -> bool:
        try:
            async with self._client(3) as c:
                r = await c.get("/api/version")
                return r.status_code == 200
        except Exception:
            return False

    async def version(self) -> str | None:
        try:
            async with self._client(3) as c:
                r = await c.get("/api/version")
                return r.json().get("version")
        except Exception:
            return None

    async def list_models(self) -> list[dict]:
        try:
            async with self._client(5) as c:
                r = await c.get("/api/tags")
                r.raise_for_status()
                return r.json().get("models", [])
        except Exception:
            return []

    async def running_models(self) -> list[dict]:
        try:
            async with self._client(5) as c:
                r = await c.get("/api/ps")
                return r.json().get("models", [])
        except Exception:
            return []

    async def pull(self, model: str, progress_cb: Callable[[dict], None] | None = None) -> bool:
        async with self._client(None) as c:
            async with c.stream("POST", "/api/pull", json={"model": model, "stream": True}, timeout=None) as r:
                async for line in r.aiter_lines():
                    if line and progress_cb:
                        try:
                            progress_cb(json.loads(line))
                        except json.JSONDecodeError:
                            pass
                return r.status_code == 200

    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        async with self._client() as c:
            r = await c.post("/api/embed", json={"model": model or self.s.embed_model, "input": texts})
            r.raise_for_status()
            return r.json().get("embeddings", [])

    @staticmethod
    def encode_image(path: str | Path) -> str:
        return base64.b64encode(Path(path).read_bytes()).decode()

    async def chat(self, messages: list[dict], *, tools: list[dict] | None = None, model: str | None = None,
                   stream_cb: Callable[[str], Any] | None = None, images: list[str] | None = None,
                   options: dict | None = None) -> ChatResponse:
        model = model or self.s.chat_model
        msgs = [dict(m) for m in messages]
        if images:
            for m in reversed(msgs):
                if m.get("role") == "user":
                    m["images"] = [self.encode_image(p) for p in images]
                    break
        payload: dict[str, Any] = {
            "model": model,
            "messages": msgs,
            "stream": bool(stream_cb) and not tools,
            "keep_alive": self.s.keep_alive,
            "options": {"temperature": self.s.temperature, "num_ctx": self.s.num_ctx, **(options or {})},
        }
        if tools:
            payload["tools"] = tools
        if model.startswith("qwen3"):
            payload["think"] = False  # faster responses; reasoning not needed for assistant turns
        try:
            async with self._client() as c:
                if payload["stream"]:
                    parts: list[str] = []
                    async with c.stream("POST", "/api/chat", json=payload) as r:
                        if r.status_code != 200:
                            body = (await r.aread()).decode(errors="replace")
                            raise LLMUnavailable(f"Ollama HTTP {r.status_code}: {body[:300]}")
                        async for line in r.aiter_lines():
                            if not line:
                                continue
                            chunk = json.loads(line)
                            tok = chunk.get("message", {}).get("content", "")
                            if tok:
                                parts.append(tok)
                                res = stream_cb(tok)
                                if hasattr(res, "__await__"):
                                    await res
                            if chunk.get("done"):
                                break
                    return ChatResponse(content=_THINK_RE.sub("", "".join(parts)).strip(), model=model)
                r = await c.post("/api/chat", json=payload)
                if r.status_code == 400 and tools and "does not support tools" in r.text:
                    payload.pop("tools")
                    r = await c.post("/api/chat", json=payload)
                if r.status_code != 200:
                    raise LLMUnavailable(f"Ollama HTTP {r.status_code}: {r.text[:300]}")
                data = r.json()
        except httpx.HTTPError as e:
            raise LLMUnavailable(f"No se pudo contactar con Ollama en {self.s.ollama_url}: {e}") from e
        msg = data.get("message", {})
        calls = []
        for tc in msg.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            argsv = fn.get("arguments", {})
            if isinstance(argsv, str):
                try:
                    argsv = json.loads(argsv)
                except json.JSONDecodeError:
                    argsv = {}
            calls.append({"name": fn.get("name", ""), "arguments": argsv or {}})
        content = _THINK_RE.sub("", msg.get("content", "") or "").strip()
        if stream_cb and content and not payload["stream"]:
            res = stream_cb(content)
            if hasattr(res, "__await__"):
                await res
        return ChatResponse(content=content, tool_calls=calls, model=model, raw=data)
