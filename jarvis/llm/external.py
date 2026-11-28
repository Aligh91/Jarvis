"""Optional external provider (Anthropic Claude Messages API).

Disabled by default. It is only used when **all** of these hold:

* ``llm.external_enabled`` is true,
* ``security.allow_external_transfer`` is true,
* an API key was stored with ``python -m jarvis secret set anthropic_api_key``,
* the conversation is not tainted with local-file content unless the user
  explicitly approved it (enforced by the orchestrator).

All outbound text passes through ``redact_secrets``.
"""
from __future__ import annotations

import httpx

from jarvis.config import Settings
from jarvis.llm.base import ChatResponse, LLMUnavailable
from jarvis.security.injection import redact_secrets
from jarvis.security.secrets import SecretStore

API_URL = "https://api.anthropic.com/v1/messages"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, store: SecretStore | None = None):
        self.settings = settings
        self.store = store or SecretStore()

    def _key(self) -> str | None:
        return self.store.get("anthropic_api_key")

    async def available(self) -> bool:
        s = self.settings
        return bool(s.llm.external_enabled and s.security.allow_external_transfer and self._key())

    async def chat(self, messages: list[dict], *, tools=None, model=None, stream_cb=None, images=None) -> ChatResponse:
        if not await self.available():
            raise LLMUnavailable("Proveedor externo deshabilitado o sin clave.")
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        conv = [{"role": m["role"], "content": redact_secrets(m["content"])}
                for m in messages if m["role"] in ("user", "assistant") and m.get("content")]
        body = {"model": model or self.settings.llm.external_model, "max_tokens": 2048,
                "system": redact_secrets(system), "messages": conv}
        headers = {"x-api-key": self._key() or "", "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(API_URL, json=body, headers=headers)
        if r.status_code != 200:
            raise LLMUnavailable(f"Anthropic HTTP {r.status_code}")
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        if stream_cb and text:
            res = stream_cb(text)
            if hasattr(res, "__await__"):
                await res
        return ChatResponse(content=text, model=body["model"], raw=data)
