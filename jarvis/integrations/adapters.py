"""Modular adapters for external/local systems.

Every adapter exposes ``status()`` (health check, never raises) and a small
set of operations. Adapters are **disabled by default** and only talk to
loopback / LAN endpoints configured by the user in
``settings.integrations[<name>]``. Network egress to the public internet is
blocked unless ``security.allow_external_transfer`` is enabled.
"""
from __future__ import annotations

import ipaddress
import json
import shutil
import socket
import sys
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx


class EgressBlocked(PermissionError):
    pass


def is_private_url(url: str) -> bool:
    host = urlparse(url).hostname or ""
    if host in ("localhost",) or host.endswith((".local", ".lan", ".ts.net", ".home.arpa")):
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not (ip.is_private or ip.is_loopback or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")):
            return False
    return True


def check_egress(url: str, allow_external: bool) -> None:
    if not url.lower().startswith(("http://", "https://")):
        raise EgressBlocked("Solo se permiten URLs http(s)")
    if not allow_external and not is_private_url(url):
        raise EgressBlocked(f"Transferencia a Internet bloqueada ({urlparse(url).hostname}). "
                            "Actívala explícitamente en Seguridad si es necesario.")


@dataclass
class Adapter:
    name: str
    title: str
    description: str
    defaults: dict
    kind: str = "http"  # http | cli | mcp

    def config(self, settings) -> dict:
        return {**self.defaults, **settings.integrations.get(self.name, {})}

    def enabled(self, settings) -> bool:
        return bool(self.config(settings).get("enabled", False))

    async def status(self, settings) -> dict[str, Any]:
        cfg = self.config(settings)
        out = {"name": self.name, "title": self.title, "description": self.description, "enabled": cfg.get("enabled"),
               "kind": self.kind, "config": {k: v for k, v in cfg.items() if "token" not in k and "key" not in k}}
        try:
            out.update(await self._probe(cfg))
        except Exception as e:  # noqa: BLE001
            out.update({"reachable": False, "detail": str(e)[:200]})
        return out

    async def _probe(self, cfg: dict) -> dict:
        if self.kind == "cli":
            exe = cfg.get("path") or shutil.which(cfg.get("command", ""))
            return {"reachable": bool(exe), "detail": exe or "no encontrado en PATH"}
        url = cfg.get("url")
        if not url:
            return {"reachable": False, "detail": "sin URL"}
        async with httpx.AsyncClient(timeout=2.5, trust_env=False) as c:
            r = await c.get(url.rstrip("/") + cfg.get("health", "/"))
            return {"reachable": r.status_code < 500, "detail": f"HTTP {r.status_code}"}


ADAPTERS: dict[str, Adapter] = {a.name: a for a in [
    Adapter("ollama", "Ollama", "LLM local (siempre activo).", {"enabled": True, "url": "http://127.0.0.1:11434",
                                                                  "health": "/api/version"}),
    Adapter("comfyui", "ComfyUI", "Generación de imágenes local (cola de prompts vía API).",
            {"enabled": False, "url": "http://127.0.0.1:8188", "health": "/system_stats"}),
    Adapter("n8n", "n8n", "Automatizaciones: dispara webhooks de flujos locales.",
            {"enabled": False, "url": "http://127.0.0.1:5678", "health": "/healthz", "webhooks": {}}),
    Adapter("home_assistant", "Home Assistant", "Domótica: llamadas a servicios (luces, escenas).",
            {"enabled": False, "url": "http://homeassistant.local:8123", "health": "/api/", "allowed_domains":
             ["light", "scene", "switch", "media_player"]}),
    Adapter("paperclip", "Paperclip", "Orquestación de agentes (API local).",
            {"enabled": False, "url": "http://127.0.0.1:3100", "health": "/api/health"}),
    Adapter("hyperframes", "HyperFrames", "Composición de vídeo HTML→MP4 vía CLI.",
            {"enabled": False, "command": "npx", "kind_hint": "npx hyperframes render"}, kind="cli"),
    Adapter("claude_code", "Claude Code", "Delegar tareas de programación a Claude Code CLI (opcional, consume tokens).",
            {"enabled": False, "command": "claude"}, kind="cli"),
    Adapter("docker", "Docker", "Estado de contenedores locales.", {"enabled": False, "command": "docker"}, kind="cli"),
    Adapter("ffmpeg", "FFmpeg", "Conversión de audio/vídeo para transcripciones y renders.",
            {"enabled": True, "command": "ffmpeg"}, kind="cli"),
    Adapter("blender", "Blender", "Render y scripts por CLI (ver herramientas de ingeniería).",
            {"enabled": True, "command": "blender"}, kind="cli"),
    Adapter("civil3d_mcp", "Civil 3D MCP", "Servidor MCP para Civil 3D/AutoCAD (stdio o HTTP).",
            {"enabled": False, "transport": "stdio", "command": "", "args": [], "url": ""}, kind="mcp"),
]}


def load_mcp_servers(settings) -> dict[str, dict]:
    """MCP servers configured as integrations with kind 'mcp' (incl. custom ones)."""
    out = {}
    for name, cfg in settings.integrations.items():
        if name.startswith("mcp_") or (name in ADAPTERS and ADAPTERS[name].kind == "mcp"):
            merged = {**(ADAPTERS[name].defaults if name in ADAPTERS else {}), **cfg}
            if merged.get("enabled"):
                out[name] = merged
    return out


def json_compact(obj: Any, limit: int = 4000) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)[:limit]


PLATFORM = sys.platform
