"""Tools backed by integration adapters."""
from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path

import httpx

from jarvis.config import outputs_dir
from jarvis.core.procs import run_process
from jarvis.integrations.adapters import ADAPTERS, check_egress, json_compact, load_mcp_servers
from jarvis.integrations.mcp_client import MCP
from jarvis.security.permissions import Risk
from jarvis.tools.base import ToolContext, ToolResult, obj, s, tool


def _cfg(ctx: ToolContext, name: str) -> dict:
    a = ADAPTERS[name]
    cfg = a.config(ctx.settings)
    if not cfg.get("enabled"):
        raise PermissionError(f"La integración {a.title} está deshabilitada (actívala en Integraciones).")
    return cfg


@tool("integrations_status", "Estado de las integraciones (Ollama, ComfyUI, n8n, Home Assistant, Docker, MCP…).",
      category="integrations", safe_in_lockdown=True)
async def integrations_status(ctx: ToolContext) -> ToolResult:
    rows = await asyncio.gather(*(a.status(ctx.settings) for a in ADAPTERS.values()))
    text = "\n".join(f"• {r['title']}: {'activa' if r['enabled'] else 'inactiva'}, "
                     f"{'accesible' if r.get('reachable') else 'no accesible'} ({r.get('detail', '')})" for r in rows)
    return ToolResult(True, text, {"integrations": rows})


@tool("n8n_trigger", "Dispara un webhook de n8n configurado por nombre con datos JSON.",
      parameters=obj({"workflow": s("nombre del webhook configurado"), "payload": {"type": "object"}}, ["workflow"]),
      risk=Risk.EXTERNAL, category="integrations",
      summarize=lambda a: f"Disparar flujo n8n «{a.get('workflow')}»")
async def n8n_trigger(ctx: ToolContext, workflow: str, payload: dict | None = None) -> ToolResult:
    cfg = _cfg(ctx, "n8n")
    path = (cfg.get("webhooks") or {}).get(workflow)
    if not path:
        return ToolResult(False, f"No hay un webhook llamado «{workflow}» en la configuración de n8n.")
    url = cfg["url"].rstrip("/") + "/" + path.lstrip("/")
    check_egress(url, ctx.settings.security.allow_external_transfer)
    async with httpx.AsyncClient(timeout=30, trust_env=False) as c:
        r = await c.post(url, json=payload or {})
    return ToolResult(r.status_code < 400, f"n8n respondió HTTP {r.status_code}", {"body": r.text[:2000]},
                      untrusted=True)


@tool("home_assistant", "Llama a un servicio de Home Assistant (p. ej. light.turn_on) en dominios permitidos.",
      parameters=obj({"service": s("dominio.servicio, p. ej. light.turn_on"), "entity_id": s("entidad")},
                     ["service", "entity_id"]), risk=Risk.EXECUTE, category="integrations",
      summarize=lambda a: f"Home Assistant: {a.get('service')} → {a.get('entity_id')}")
async def home_assistant(ctx: ToolContext, service: str, entity_id: str) -> ToolResult:
    cfg = _cfg(ctx, "home_assistant")
    domain, _, svc = service.partition(".")
    if domain not in cfg.get("allowed_domains", []):
        return ToolResult(False, f"Dominio «{domain}» no permitido en Home Assistant.")
    token = ctx.runtime.external.store.get("home_assistant_token")
    if not token:
        return ToolResult(False, "Falta el token de Home Assistant (python -m jarvis secret set home_assistant_token).")
    url = f"{cfg['url'].rstrip('/')}/api/services/{domain}/{svc}"
    check_egress(url, ctx.settings.security.allow_external_transfer)
    async with httpx.AsyncClient(timeout=15, trust_env=False) as c:
        r = await c.post(url, json={"entity_id": entity_id}, headers={"Authorization": f"Bearer {token}"})
    return ToolResult(r.status_code < 400, f"Home Assistant HTTP {r.status_code}", {"body": r.text[:1000]})


@tool("comfyui_queue", "Envía un workflow (JSON en formato API) a ComfyUI local.",
      parameters=obj({"workflow_path": s("ruta del workflow JSON exportado en formato API")}, ["workflow_path"]),
      risk=Risk.EXECUTE, category="integrations", summarize=lambda a: f"ComfyUI: encolar {a.get('workflow_path')}")
async def comfyui_queue(ctx: ToolContext, workflow_path: str) -> ToolResult:
    cfg = _cfg(ctx, "comfyui")
    import json
    p = ctx.guard.check(workflow_path, must_exist=True)
    wf = json.loads(p.read_text(encoding="utf-8"))
    url = cfg["url"].rstrip("/") + "/prompt"
    check_egress(url, False)
    async with httpx.AsyncClient(timeout=30, trust_env=False) as c:
        r = await c.post(url, json={"prompt": wf, "client_id": "jarvis"})
    return ToolResult(r.status_code < 400, f"ComfyUI HTTP {r.status_code}", {"body": r.text[:1000]})


@tool("docker_ps", "Lista contenedores Docker en ejecución.", category="integrations", safe_in_lockdown=True)
async def docker_ps(ctx: ToolContext) -> ToolResult:
    _cfg(ctx, "docker")
    if not shutil.which("docker"):
        return ToolResult(False, "Docker no está instalado.")
    res = await run_process(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"], timeout=20,
                            tracker=ctx.runtime.procs)
    return ToolResult(res.returncode == 0, res.stdout.strip() or res.stderr.strip() or "Sin contenedores.")


@tool("ffmpeg_convert", "Convierte audio/vídeo (p. ej. a WAV 16 kHz para transcribir o MP4 H.264).",
      parameters=obj({"path": s("archivo de entrada"),
                      "preset": {"type": "string", "enum": ["wav16k", "mp3", "mp4_h264", "gif"], "description": "formato"}},
                     ["path", "preset"]), risk=Risk.WRITE, default_policy="allow", category="integrations",
      long_running=True, summarize=lambda a: f"FFmpeg: convertir {a.get('path')} a {a.get('preset')}")
async def ffmpeg_convert(ctx: ToolContext, path: str, preset: str) -> ToolResult:
    src = ctx.guard.check(path, must_exist=True)
    exe = shutil.which("ffmpeg")
    if not exe:
        return ToolResult(False, "FFmpeg no está instalado (INSTALL.ps1 lo instala con winget).")
    presets = {"wav16k": (["-ac", "1", "-ar", "16000"], ".wav"), "mp3": (["-q:a", "2"], ".mp3"),
               "mp4_h264": (["-c:v", "libx264", "-crf", "20", "-preset", "medium", "-c:a", "aac"], ".mp4"),
               "gif": (["-vf", "fps=12,scale=720:-1:flags=lanczos"], ".gif")}
    args, ext = presets[preset]
    out = outputs_dir() / f"{src.stem}_{preset}_{time.strftime('%H%M%S')}{ext}"
    res = await run_process([exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *args, str(out)],
                            timeout=3600, tracker=ctx.runtime.procs)
    ok = res.returncode == 0 and Path(out).exists()
    return ToolResult(ok, f"Convertido: {out}" if ok else f"FFmpeg falló: {res.stderr[-400:]}", {"output": str(out)},
                      artifacts=[str(out)] if ok else [])


@tool("claude_code_task", "Delega una tarea de programación a Claude Code CLI (externo, consume tokens; desactivado por defecto).",
      parameters=obj({"prompt": s("tarea"), "workdir": s("carpeta autorizada del proyecto")}, ["prompt", "workdir"]),
      risk=Risk.EXTERNAL, category="integrations", long_running=True,
      summarize=lambda a: f"Claude Code en {a.get('workdir')}: {str(a.get('prompt'))[:80]}")
async def claude_code_task(ctx: ToolContext, prompt: str, workdir: str) -> ToolResult:
    _cfg(ctx, "claude_code")
    if not ctx.settings.security.allow_external_transfer:
        return ToolResult(False, "Claude Code envía datos fuera del equipo: activa 'permitir transferencia externa'.")
    wd = ctx.guard.check(workdir, must_exist=True)
    exe = shutil.which("claude")
    if not exe:
        return ToolResult(False, "Claude Code CLI no está instalado.")
    res = await run_process([exe, "-p", prompt, "--output-format", "text"], timeout=3600, cwd=str(wd),
                            tracker=ctx.runtime.procs)
    return ToolResult(res.returncode == 0, res.stdout[-4000:] or res.stderr[-1000:], untrusted=True)


@tool("mcp_list_tools", "Lista las herramientas de un servidor MCP configurado (p. ej. civil3d_mcp).",
      parameters=obj({"server": s("nombre del servidor MCP")}, ["server"]), risk=Risk.EXECUTE,
      default_policy="allow", category="integrations")
async def mcp_list_tools(ctx: ToolContext, server: str) -> ToolResult:
    servers = load_mcp_servers(ctx.settings)
    if server not in servers:
        return ToolResult(False, f"Servidor MCP «{server}» no configurado o deshabilitado. Disponibles: {list(servers)}")
    client = await MCP.get(server, servers[server])
    tools = await asyncio.to_thread(client.list_tools)
    return ToolResult(True, "\n".join(f"• {t['name']}: {t.get('description', '')[:100]}" for t in tools),
                      {"tools": tools}, untrusted=True)


@tool("mcp_call", "Llama a una herramienta de un servidor MCP configurado.",
      parameters=obj({"server": s("servidor MCP"), "tool": s("herramienta"), "arguments": {"type": "object"}},
                     ["server", "tool"]), risk=Risk.EXECUTE, category="integrations",
      summarize=lambda a: f"MCP {a.get('server')}.{a.get('tool')}({json_compact(a.get('arguments') or {}, 200)})")
async def mcp_call(ctx: ToolContext, server: str, tool: str, arguments: dict | None = None) -> ToolResult:  # noqa: A002
    servers = load_mcp_servers(ctx.settings)
    if server not in servers:
        return ToolResult(False, f"Servidor MCP «{server}» no configurado.")
    client = await MCP.get(server, servers[server])
    res = await asyncio.to_thread(client.call_tool, tool, arguments or {})
    text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    return ToolResult(not res.get("isError"), text[:4000] or json_compact(res), {"result": res}, untrusted=True)
