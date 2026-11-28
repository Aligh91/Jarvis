"""Reminders, local tasks, persistent memory facts, authorized scripts."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from jarvis.core.procs import run_process
from jarvis.security.permissions import Risk
from jarvis.tools.base import ToolContext, ToolResult, obj, s, tool

def parse_when(text: str, now: dt.datetime | None = None) -> float | None:
    """Parse simple ES/EN time expressions into a UNIX timestamp."""
    now = now or dt.datetime.now()
    t = text.lower().strip()
    m = re.search(r"(?:en|in|dentro de)\s+(\d+(?:[.,]\d+)?)\s*(segundos?|seg|seconds?|sec|minutos?|min|minutes?|horas?|hours?|h|d[ií]as?|days?)\b", t)
    if m:
        qty = float(m.group(1).replace(",", "."))
        u = m.group(2)
        factor = 1 if u.startswith(("seg", "sec")) else 60 if u.startswith("min") else 3600 if u.startswith("h") else 86400
        return (now + dt.timedelta(seconds=qty * factor)).timestamp()
    day = now.date()
    if re.search(r"\b(mañana|manana|tomorrow)\b", t):
        day = day + dt.timedelta(days=1)
    m = re.search(r"(?:a las|at|a la)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|de la tarde|de la noche|de la mañana)?", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        suf = m.group(3) or ""
        if suf in ("pm", "de la tarde", "de la noche") and h < 12:
            h += 12
        if suf == "am" and h == 12:
            h = 0
        when = dt.datetime.combine(day, dt.time(h % 24, mi))
        if when <= now and day == now.date():
            when += dt.timedelta(days=1)
        return when.timestamp()
    if day != now.date():
        return dt.datetime.combine(day, dt.time(9, 0)).timestamp()
    return None


@tool("create_reminder", "Crea un recordatorio local.", category="productivity",
      parameters=obj({"text": s("qué recordar"), "when": s("cuándo: 'en 10 minutos', 'mañana a las 9', ISO 8601")},
                     ["text", "when"]), risk=Risk.WRITE, default_policy="allow",
      summarize=lambda a: f"Recordatorio «{a.get('text')}» ({a.get('when')})")
async def create_reminder(ctx: ToolContext, text: str, when: str) -> ToolResult:
    ts = parse_when(when)
    if ts is None:
        try:
            ts = dt.datetime.fromisoformat(when).timestamp()
        except ValueError:
            return ToolResult(False, f"No entendí la hora «{when}». Ejemplo: 'en 15 minutos' o 'mañana a las 9'.")
    rid = ctx.memory.add_reminder(text, ts)
    when_s = dt.datetime.fromtimestamp(ts).strftime("%d/%m %H:%M")
    ctx.runtime.events.publish("reminders_changed")
    return ToolResult(True, f"Recordatorio creado para el {when_s}: {text}", {"id": rid, "due_at": ts})


@tool("list_reminders", "Lista los recordatorios pendientes.", category="productivity", safe_in_lockdown=True)
async def list_reminders(ctx: ToolContext) -> ToolResult:
    rows = ctx.memory.reminders("pending")
    if not rows:
        return ToolResult(True, "No tienes recordatorios pendientes.", {"reminders": []})
    text = "\n".join(f"• {dt.datetime.fromtimestamp(r['due_at']).strftime('%d/%m %H:%M')} — {r['text']}" for r in rows)
    return ToolResult(True, text, {"reminders": rows})


@tool("remember_fact", "Guarda un dato en la memoria persistente del usuario.", category="memory",
      parameters=obj({"key": s("tema o clave corta"), "value": s("dato a recordar")}, ["key", "value"]),
      risk=Risk.WRITE, default_policy="allow", summarize=lambda a: f"Recordar: {a.get('key')} = {a.get('value')}")
async def remember_fact(ctx: ToolContext, key: str, value: str) -> ToolResult:
    if re.search(r"(contraseña|password|pin|token|clave de acceso|api key)", f"{key} {value}", re.I):
        return ToolResult(False, "Por seguridad no guardo contraseñas ni credenciales en la memoria.")
    ctx.memory.remember(key, value, ctx.origin)
    return ToolResult(True, f"Entendido, recordaré que {key}: {value}.")


@tool("recall_facts", "Consulta la memoria persistente del usuario.", category="memory",
      parameters=obj({"query": s("tema a consultar")}), safe_in_lockdown=True)
async def recall_facts(ctx: ToolContext, query: str = "") -> ToolResult:
    facts = ctx.memory.search_facts(query) if query else ctx.memory.facts(20)
    if not facts:
        return ToolResult(True, "No tengo nada guardado sobre eso.", {"facts": []})
    return ToolResult(True, "\n".join(f"• {f['key']}: {f['value']}" for f in facts), {"facts": facts})


# --------------------------------------------------------------- scripts
ALLOWLIST_FILE = "allowlist.json"
INTERPRETERS = {
    ".ps1": lambda p: ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", p],
    ".py": lambda p: [sys.executable, "-I", p],
    ".bat": lambda p: ["cmd.exe", "/d", "/c", p],
    ".cmd": lambda p: ["cmd.exe", "/d", "/c", p],
    ".sh": lambda p: ["bash", p],
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_allowlist(scripts_dir: Path) -> dict:
    f = scripts_dir / ALLOWLIST_FILE
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def list_scripts(scripts_dir: Path) -> list[dict]:
    allow = load_allowlist(scripts_dir)
    out = []
    for p in sorted(scripts_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in INTERPRETERS:
            rel = p.relative_to(scripts_dir).as_posix()
            entry = allow.get(rel, {})
            out.append({"name": rel, "path": str(p), "approved": entry.get("sha256") == sha256_file(p),
                        "description": entry.get("description", "")})
    return out


@tool("list_scripts", "Lista los scripts autorizados disponibles.", category="automation", safe_in_lockdown=True)
async def list_scripts_tool(ctx: ToolContext) -> ToolResult:
    d = Path(ctx.settings.security.scripts_dir)
    d.mkdir(parents=True, exist_ok=True)
    rows = list_scripts(d)
    if not rows:
        return ToolResult(True, f"No hay scripts en {d}.", {"scripts": []})
    return ToolResult(True, "\n".join(f"• {r['name']} {'✔' if r['approved'] else '(sin aprobar)'} {r['description']}"
                                       for r in rows), {"scripts": rows})


@tool("run_script", "Ejecuta un script del directorio de scripts autorizados (siempre con confirmación).",
      parameters=obj({"name": s("nombre del script relativo al directorio autorizado"),
                      "args": {"type": "array", "items": {"type": "string"}, "description": "argumentos"}}, ["name"]),
      risk=Risk.EXECUTE, category="automation", long_running=True,
      summarize=lambda a: f"Ejecutar script autorizado {a.get('name')} {' '.join(a.get('args') or [])}")
async def run_script(ctx: ToolContext, name: str, args: list | None = None) -> ToolResult:
    sdir = Path(ctx.settings.security.scripts_dir)
    p = ctx.guard.check_script(sdir / name)
    interp = INTERPRETERS.get(p.suffix.lower())
    if not interp:
        return ToolResult(False, f"Tipo de script no soportado: {p.suffix}")
    allow = load_allowlist(sdir)
    rel = p.relative_to(sdir.resolve()).as_posix()
    digest = sha256_file(p)
    if allow.get(rel, {}).get("sha256") != digest:
        return ToolResult(False, f"El script {rel} no está aprobado o fue modificado (hash distinto). "
                                 "Apruébalo en Configuración → Scripts.")
    safe_args = [str(a) for a in (args or []) if not re.search(r"[;&|`$<>]", str(a))]
    t0 = time.time()
    res = await run_process(interp(str(p)) + safe_args, timeout=1800, cwd=str(p.parent),
                            tracker=ctx.runtime.procs)
    ok = res.returncode == 0 and not res.timed_out
    msg = f"Script {rel} {'completado' if ok else 'falló'} en {time.time() - t0:.1f} s (código {res.returncode})."
    if res.killed:
        msg += " Detenido por parada de emergencia."
    return ToolResult(ok, msg, {"stdout": res.stdout[-5000:], "stderr": res.stderr[-3000:], "code": res.returncode},
                      untrusted=True)


def approve_script(scripts_dir: Path, rel: str, description: str = "") -> dict:
    p = (scripts_dir / rel).resolve()
    if scripts_dir.resolve() not in p.parents or not p.is_file():
        raise ValueError("Script fuera del directorio autorizado")
    allow = load_allowlist(scripts_dir)
    allow[rel] = {"sha256": sha256_file(p), "description": description, "approved_at": time.time()}
    (scripts_dir / ALLOWLIST_FILE).write_text(json.dumps(allow, indent=2, ensure_ascii=False), encoding="utf-8")
    return allow[rel]
