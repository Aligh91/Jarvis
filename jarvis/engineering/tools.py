"""Engineering tools exposed to the assistant."""
from __future__ import annotations

import asyncio
import glob
import os
import shutil
import sys
import time
from pathlib import Path

from jarvis.config import outputs_dir
from jarvis.core.procs import run_process
from jarvis.engineering import analysis as A
from jarvis.llm.base import LLMUnavailable
from jarvis.security.permissions import Risk
from jarvis.tools.base import ToolContext, ToolResult, i, obj, s, tool
from jarvis.tools.extract import extract_text
from jarvis.tools.files import walk_files
from jarvis.tools.summarize import llm_summarize


def _project_roots(ctx: ToolContext) -> list[str]:
    roots = []
    for r in ctx.settings.engineering.project_roots or []:
        try:
            roots.append(str(ctx.guard.check(r)))
        except Exception:  # noqa: BLE001 - unauthorized roots are skipped
            continue
    return roots or ctx.guard.roots()


def find_project(roots: list[str], number: str, max_files: int = 2000) -> dict:
    folders: list[str] = []
    files: list[str] = []
    for e in walk_files(roots):
        parent = os.path.dirname(e.path)
        if A.project_matches(os.path.basename(parent), number) and parent not in folders:
            if not any(parent.startswith(f + os.sep) for f in folders):
                folders.append(parent)
        if A.project_matches(e.name, number) or any(e.path.startswith(f + os.sep) for f in folders):
            files.append(e.path)
        if len(files) >= max_files:
            break
    # Folders that match by an ancestor component
    for f in list(files):
        for part_path in Path(f).parents:
            if A.project_matches(part_path.name, number) and str(part_path) not in folders:
                if not any(str(part_path).startswith(x + os.sep) for x in folders):
                    folders.append(str(part_path))
    folders = [f for f in folders if not any(f != o and f.startswith(o + os.sep) for o in folders)]
    return {"number": number, "folders": folders, "files": files, "groups": A.classify_project_files(files)}


@tool("find_project", "Busca un proyecto por número (p. ej. 26-03006.02) y clasifica sus archivos DWG/PDF/Excel.",
      parameters=obj({"number": s("número de proyecto")}, ["number"]), category="engineering", safe_in_lockdown=True)
async def find_project_tool(ctx: ToolContext, number: str) -> ToolResult:
    number = number.strip()
    res = await asyncio.to_thread(find_project, _project_roots(ctx), number)
    g = res["groups"]
    if not res["folders"] and not res["files"]:
        return ToolResult(True, f"No encontré el proyecto {number} en los directorios de proyectos configurados.", res)
    counts = ", ".join(f"{len(v)} {k.upper()}" for k, v in g.items() if v)
    folders = "\n".join(f"📁 {f}" for f in res["folders"][:5])
    return ToolResult(True, f"Proyecto {number}: {len(res['files'])} archivos ({counts}).\n{folders}", res)


def _doc(ctx: ToolContext, path: str, kinds: tuple[str, ...]) -> Path:
    if not path and ctx.conversation_id:
        path = ctx.memory.last_attachment(ctx.conversation_id, kinds) or ""
    if not path:
        raise ValueError("Indica o adjunta el documento.")
    return ctx.guard.check(path, must_exist=True)


@tool("analyze_contract", "Analiza un contrato: cláusulas clave, montos, plazos, riesgos y cláusulas ausentes.",
      parameters=obj({"path": s("ruta del contrato (PDF/DOCX/TXT)")}), category="engineering")
async def analyze_contract_tool(ctx: ToolContext, path: str = "") -> ToolResult:
    p = _doc(ctx, path, (".pdf", ".docx", ".txt", ".md"))
    text = await asyncio.to_thread(extract_text, p)
    a = A.analyze_contract(text)
    summary, engine = await llm_summarize(
        ctx.runtime, text, p.name,
        "Eres un Project Manager de ingeniería civil. Resume el contrato: partes, alcance, monto, forma de pago, "
        "retenciones, plazos, penalizaciones, seguros, terminación y los 5 riesgos principales para el contratista. "
        "Indica la cláusula o página de cada punto si aparece.", ctx.settings.ui.language)
    md = A.contract_report_md(p.name, a, summary if engine == "llm" else None)
    out = outputs_dir() / f"contrato_{p.stem}_{time.strftime('%Y%m%d_%H%M%S')}.md"
    out.write_text(md, encoding="utf-8")
    risks = "\n".join(f"⚠ {r['risk']}" for r in a["risks"]) or "Sin patrones de riesgo comunes detectados."
    msg = (f"Análisis de {p.name} ({engine}):\n{summary[:1500]}\n\nRiesgos:\n{risks}\n"
           f"Cláusulas no encontradas: {', '.join(a['missing_clauses']) or 'ninguna'}\nInforme: {out}")
    return ToolResult(True, msg, {**a, "summary": summary, "engine": engine, "report": str(out)}, untrusted=True,
                      artifacts=[str(out)])


@tool("extract_meeting_actions", "Extrae tareas, responsables y decisiones de notas o transcripciones de reunión.",
      parameters=obj({"path": s("ruta de notas/transcripción (TXT, DOCX, PDF, SRT)"),
                      "text": s("texto de la reunión (alternativa a la ruta)")}), category="engineering")
async def extract_meeting_actions(ctx: ToolContext, path: str = "", text: str = "") -> ToolResult:
    title = "Reunión"
    if not text:
        p = _doc(ctx, path, (".txt", ".docx", ".pdf", ".md", ".srt", ".vtt"))
        text = await asyncio.to_thread(extract_text, p)
        title = p.stem
    items = A.extract_meeting_items(text)
    summary = None
    try:
        if await ctx.runtime.llm.available():
            summary, _ = await llm_summarize(
                ctx.runtime, text, title,
                "Resume la reunión en 5 viñetas y lista TODAS las tareas con formato "
                "'- [Responsable] tarea (fecha)' y las decisiones con '- Decisión: ...'.", ctx.settings.ui.language)
    except LLMUnavailable:
        summary = None
    md = A.meeting_minutes_md(title, items, summary)
    out = outputs_dir() / f"minuta_{title}_{time.strftime('%Y%m%d_%H%M%S')}.md"
    out.write_text(md, encoding="utf-8")
    acts = "\n".join(f"• {a['task']}" + (f" — {a['owner']}" if a['owner'] else "") + (f" ({a['due']})" if a['due'] else "")
                     for a in items["actions"][:15]) or "—"
    decs = "\n".join(f"• {d['decision']}" for d in items["decisions"][:10]) or "—"
    return ToolResult(True, f"Tareas:\n{acts}\n\nDecisiones:\n{decs}\n\nMinuta: {out}",
                      {**items, "summary": summary, "minutes": str(out)}, untrusted=True, artifacts=[str(out)])


@tool("create_tracking_list", "Crea una lista de seguimiento de proyecto en Excel a partir de tareas.",
      parameters=obj({"project": s("número o nombre del proyecto"),
                      "tasks": {"type": "array", "items": {"type": "object"},
                                "description": "lista de {task, owner, due, status, priority}"},
                      "source_path": s("documento de reunión del que extraer tareas (opcional)")}, ["project"]),
      risk=Risk.WRITE, default_policy="allow", category="engineering",
      summarize=lambda a: f"Crear lista de seguimiento Excel para {a.get('project')}")
async def create_tracking_list(ctx: ToolContext, project: str, tasks: list | None = None,
                               source_path: str = "") -> ToolResult:
    rows = [t if isinstance(t, dict) else {"task": str(t)} for t in (tasks or [])]
    if source_path:
        p = ctx.guard.check(source_path, must_exist=True)
        items = A.extract_meeting_items(await asyncio.to_thread(extract_text, p))
        rows += [{**a, "source": p.name} for a in items["actions"]]
    safe = "".join(c if c.isalnum() or c in "-._" else "_" for c in project)
    out = outputs_dir() / f"seguimiento_{safe}_{time.strftime('%Y%m%d_%H%M%S')}.xlsx"
    await asyncio.to_thread(A.write_tracking_xlsx, out, project, rows)
    return ToolResult(True, f"Lista de seguimiento creada con {len(rows)} tareas: {out}", {"path": str(out)},
                      artifacts=[str(out)])


@tool("project_report", "Prepara un reporte preliminar (Word) de un proyecto con inventario de archivos y hallazgos.",
      parameters=obj({"number": s("número de proyecto"), "notes": s("notas adicionales")}, ["number"]),
      risk=Risk.WRITE, default_policy="allow", category="engineering",
      summarize=lambda a: f"Generar reporte preliminar del proyecto {a.get('number')}")
async def project_report(ctx: ToolContext, number: str, notes: str = "") -> ToolResult:
    res = await asyncio.to_thread(find_project, _project_roots(ctx), number)
    g = res["groups"]
    inventory = "\n".join(f"- {k.upper()}: {len(v)} archivos" for k, v in g.items() if v) or "- Sin archivos"
    recent = sorted(res["files"], key=lambda f: -os.path.getmtime(f) if os.path.exists(f) else 0)[:10]
    recent_s = "\n".join(f"- {Path(f).name} ({time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(f)))})"
                         for f in recent if os.path.exists(f)) or "- —"
    contract_findings = "- No se identificó un contrato en la carpeta."
    for f in g["pdf"] + g["word"]:
        if any(k in Path(f).name.lower() for k in ("contrato", "contract", "agreement", "acuerdo")):
            a = A.analyze_contract(await asyncio.to_thread(extract_text, f))
            contract_findings = f"- Documento: {Path(f).name}\n" + "\n".join(
                f"- Riesgo: {r['risk']}" for r in a["risks"]) + (
                f"\n- Cláusulas no encontradas: {', '.join(a['missing_clauses'])}" if a["missing_clauses"] else "")
            break
    sections = [("Resumen", f"Proyecto {number}. Carpetas: {', '.join(res['folders']) or '—'}"),
                ("Inventario de archivos", inventory), ("Archivos modificados recientemente", recent_s),
                ("Hallazgos contractuales", contract_findings)]
    if notes:
        sections.append(("Notas del PM", notes))
    safe = "".join(c if c.isalnum() or c in "-._" else "_" for c in number)
    out = outputs_dir() / f"reporte_{safe}_{time.strftime('%Y%m%d_%H%M%S')}.docx"
    await asyncio.to_thread(A.write_report_docx, out, f"Reporte preliminar — Proyecto {number}", sections)
    return ToolResult(True, f"Reporte preliminar generado: {out}", {"path": str(out), **res}, artifacts=[str(out)])


# ------------------------------------------------------- CAD / Blender
def find_blender(configured: str = "") -> str | None:
    if configured and Path(configured).exists():
        return configured
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        hits = sorted(glob.glob(rf"{pf}\Blender Foundation\Blender*\blender.exe"), reverse=True)
        if hits:
            return hits[0]
    return shutil.which("blender")


def find_accoreconsole(configured: str = "") -> str | None:
    if configured and Path(configured).exists():
        return configured
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        hits = sorted(glob.glob(rf"{pf}\Autodesk\AutoCAD *\accoreconsole.exe"), reverse=True)
        if hits:
            return hits[0]
    return None


@tool("blender_render", "Renderiza un archivo .blend en segundo plano con Blender (CLI, GPU si está configurada).",
      parameters=obj({"path": s("archivo .blend (opcional si hay adjunto)"),
                      "frame": i("fotograma a renderizar (por defecto el actual)"),
                      "animation": {"type": "boolean", "description": "renderizar toda la animación"},
                      "engine": {"type": "string", "enum": ["CYCLES", "BLENDER_EEVEE_NEXT", "default"],
                                 "description": "motor"}}),
      risk=Risk.EXECUTE, category="engineering", long_running=True,
      summarize=lambda a: f"Render Blender de {a.get('path') or 'archivo adjunto'}" + (" (animación)" if a.get("animation") else ""))
async def blender_render(ctx: ToolContext, path: str = "", frame: int = -1, animation: bool = False,
                         engine: str = "default") -> ToolResult:
    blend = _doc(ctx, path, (".blend",))
    if blend.suffix.lower() != ".blend":
        return ToolResult(False, "El archivo debe ser .blend")
    exe = find_blender(ctx.settings.engineering.blender_path)
    if not exe:
        return ToolResult(False, "Blender no está instalado o no se encontró (configura la ruta en Ajustes).",
                          pending_validation=True)
    out_dir = outputs_dir() / f"render_{blend.stem}_{time.strftime('%Y%m%d_%H%M%S')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    gpu_py = Path(__file__).with_name("blender_gpu.py")
    args = [exe, "-b", str(blend), "--python", str(gpu_py)]
    if engine != "default":
        args += ["-E", engine]
    args += ["-o", str(out_dir / "frame_####")]
    args += ["-a"] if animation else ["-f", str(frame if frame >= 0 else 1)]
    res = await run_process(args, timeout=6 * 3600, tracker=ctx.runtime.procs)
    images = sorted(str(p) for p in out_dir.glob("*") if p.is_file())
    ok = res.returncode == 0 and bool(images)
    tail = "\n".join(res.stdout.strip().splitlines()[-5:])
    return ToolResult(ok, (f"Render completado: {len(images)} imagen(es) en {out_dir}" if ok else
                           f"El render falló (código {res.returncode}). {res.stderr[-400:]}") + f"\n{tail}",
                      {"output_dir": str(out_dir), "images": images}, artifacts=images[:5], pending_validation=True)


@tool("autocad_script", "Ejecuta un script .scr autorizado sobre un DWG con AutoCAD/Civil 3D Core Console (sin GUI).",
      parameters=obj({"dwg": s("archivo DWG"), "script": s("nombre del script .scr en el directorio autorizado"),
                      "civil3d": {"type": "boolean", "description": "cargar perfil Civil 3D"}}, ["dwg", "script"]),
      risk=Risk.EXECUTE, category="engineering", long_running=True,
      summarize=lambda a: f"Ejecutar {a.get('script')} sobre {a.get('dwg')}" + (" (Civil 3D)" if a.get("civil3d") else ""))
async def autocad_script(ctx: ToolContext, dwg: str, script: str, civil3d: bool = False) -> ToolResult:
    dwg_p = ctx.guard.check(dwg, must_exist=True)
    scr = ctx.guard.check_script(Path(ctx.settings.security.scripts_dir) / script)
    if scr.suffix.lower() != ".scr":
        return ToolResult(False, "Solo se admiten scripts .scr para Core Console.")
    from jarvis.tools.personal import load_allowlist, sha256_file
    sdir = Path(ctx.settings.security.scripts_dir).resolve()
    rel = scr.relative_to(sdir).as_posix()
    if load_allowlist(sdir).get(rel, {}).get("sha256") != sha256_file(scr):
        return ToolResult(False, f"El script {rel} no está aprobado.")
    exe = find_accoreconsole(ctx.settings.engineering.autocad_core_console)
    if not exe:
        return ToolResult(False, "No se encontró accoreconsole.exe (AutoCAD/Civil 3D). Pendiente de validación local.",
                          pending_validation=True)
    args = [exe, "/i", str(dwg_p), "/s", str(scr), "/l", "en-US"]
    if civil3d:
        args += ["/product", ctx.settings.engineering.civil3d_product_flag]
    res = await run_process(args, timeout=3600, tracker=ctx.runtime.procs)
    out = (res.stdout or "").replace("\x00", "")
    return ToolResult(res.returncode == 0, f"Core Console terminó con código {res.returncode}.\n{out[-800:]}",
                      {"code": res.returncode}, pending_validation=True, untrusted=True)
