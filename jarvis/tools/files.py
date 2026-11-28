"""File search (by name and by content), indexing and organisation."""
from __future__ import annotations

import asyncio
import fnmatch
import os
import shutil
import time
from pathlib import Path

from jarvis.security.paths import sensitive_reason
from jarvis.security.permissions import Risk
from jarvis.tools.base import ToolContext, ToolResult, i, obj, s, tool
from jarvis.tools.extract import DOC_EXT, extract_text, file_kind

SKIP_DIRS = {"node_modules", ".git", "__pycache__", "$recycle.bin", "system volume information", ".venv",
             "appdata", "windows", "program files", "program files (x86)", ".cache", "temp", "tmp"}


def walk_files(roots: list[str], max_files: int = 500_000, max_depth: int = 25):
    count = 0
    for root in roots:
        stack = [(Path(root), 0)]
        while stack:
            d, depth = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if e.name.lower() not in SKIP_DIRS and not e.name.startswith(".") and depth < max_depth:
                                    if not sensitive_reason(e.path):
                                        stack.append((Path(e.path), depth + 1))
                            elif e.is_file(follow_symlinks=False):
                                count += 1
                                yield e
                                if count >= max_files:
                                    return
                        except OSError:
                            continue
            except OSError:
                continue


def search_by_name(roots: list[str], query: str, limit: int = 50, exts: set[str] | None = None,
                   include_dirs: bool = False) -> list[dict]:
    q = query.lower().strip()
    pattern = q if any(ch in q for ch in "*?[") else None
    terms = q.split()
    out: list[dict] = []
    seen_dirs: set[str] = set()
    for e in walk_files(roots):
        name = e.name.lower()
        full = e.path.lower()
        if include_dirs:
            parent = os.path.dirname(e.path)
            pname = os.path.basename(parent).lower()
            if parent not in seen_dirs and all(t in pname for t in terms):
                seen_dirs.add(parent)
                out.append({"path": parent, "name": os.path.basename(parent), "type": "folder"})
        if exts and Path(name).suffix not in exts:
            continue
        ok = fnmatch.fnmatch(name, pattern) if pattern else all(t in name for t in terms)
        if not ok and not pattern and include_dirs:
            ok = all(t in full for t in terms)
        if ok and not sensitive_reason(e.path):
            st = e.stat()
            out.append({"path": e.path, "name": e.name, "type": file_kind(e.name), "size": st.st_size,
                        "modified": st.st_mtime})
        if len(out) >= limit:
            break
    return out


def index_roots(memory, roots: list[str], max_bytes: int = 40 * 2**20, progress=None) -> dict:
    t0 = time.time()
    indexed = skipped = errors = 0
    seen = set()
    for e in walk_files(roots):
        ext = Path(e.name).suffix.lower()
        if ext not in DOC_EXT or sensitive_reason(e.path):
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        seen.add(e.path)
        if st.st_size > max_bytes:
            skipped += 1
            continue
        if not memory.doc_needs_index(e.path, st.st_mtime, st.st_size):
            continue
        try:
            text = extract_text(e.path, max_chars=1_000_000)
            memory.index_doc(e.path, e.name, text, st.st_mtime, st.st_size, ext)
            indexed += 1
            if progress and indexed % 25 == 0:
                progress(indexed)
        except Exception:  # noqa: BLE001
            errors += 1
    root_paths = [str(Path(r)) for r in roots]
    removed = 0
    for p in memory.indexed_paths():
        if p not in seen and any(p.startswith(r) for r in root_paths) and not os.path.exists(p):
            memory.remove_doc(p)
            removed += 1
    return {"indexed": indexed, "skipped_large": skipped, "errors": errors, "removed": removed,
            "total": memory.doc_count(), "seconds": round(time.time() - t0, 2)}


def _roots(ctx: ToolContext, folder: str | None) -> list[str]:
    if folder:
        return [str(ctx.guard.check(folder, must_exist=True))]
    return ctx.guard.roots()


@tool("search_files", "Busca archivos por nombre dentro de los directorios autorizados.",
      parameters=obj({"query": s("texto o patrón (p. ej. '*.dwg', 'informe final')"),
                      "folder": s("carpeta donde buscar (opcional)"),
                      "limit": i("máximo de resultados")}, ["query"]), category="files", safe_in_lockdown=True)
async def search_files(ctx: ToolContext, query: str, folder: str = "", limit: int = 30) -> ToolResult:
    res = await asyncio.to_thread(search_by_name, _roots(ctx, folder), query, limit)
    if not res:
        return ToolResult(True, f"No encontré archivos que coincidan con «{query}».", {"results": []})
    text = "\n".join(f"• {r['name']} — {r['path']}" for r in res[:15])
    return ToolResult(True, f"Encontré {len(res)} archivo(s):\n{text}", {"results": res})


@tool("search_content", "Busca documentos (PDF, Word, Excel, texto) cuyo contenido mencione un término.",
      parameters=obj({"query": s("texto a buscar, p. ej. 'PBO 128'"), "limit": i("máximo de resultados")}, ["query"]),
      category="files", safe_in_lockdown=True)
async def search_content(ctx: ToolContext, query: str, limit: int = 20) -> ToolResult:
    if ctx.memory.doc_count() == 0:
        await asyncio.to_thread(index_roots, ctx.memory, ctx.guard.roots(), ctx.settings.security.max_read_bytes)
    hits = ctx.memory.search_docs(query, limit)
    allowed = [h for h in hits if ctx.guard.is_authorized(Path(h["path"]).resolve()) and not sensitive_reason(h["path"])]
    if not allowed:
        return ToolResult(True, f"Ningún documento indexado menciona «{query}». "
                                f"({ctx.memory.doc_count()} documentos en el índice)", {"results": []})
    text = "\n".join(f"• {h['name']}: …{h['snippet'].strip()[:160]}…" for h in allowed[:10])
    return ToolResult(True, f"{len(allowed)} documento(s) mencionan «{query}»:\n{text}", {"results": allowed},
                      untrusted=True)


@tool("index_documents", "Indexa (o actualiza) el contenido de los documentos de los directorios autorizados.",
      category="files", long_running=True, risk=Risk.READ)
async def index_documents(ctx: ToolContext) -> ToolResult:
    def prog(n: int) -> None:
        ctx.runtime.events.publish_threadsafe("task", id=ctx.task_id, status="running", note=f"{n} documentos")
    stats = await asyncio.to_thread(index_roots, ctx.memory, ctx.guard.roots(), ctx.settings.security.max_read_bytes,
                                    prog)
    return ToolResult(True, f"Índice actualizado: {stats['indexed']} nuevos/modificados, {stats['total']} en total.",
                      stats)


@tool("list_directory", "Lista el contenido de una carpeta autorizada.",
      parameters=obj({"path": s("carpeta")}, ["path"]), category="files", safe_in_lockdown=True)
async def list_directory(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.guard.check(path, must_exist=True)
    if not p.is_dir():
        return ToolResult(False, f"{p} no es una carpeta.")
    rows = []
    for e in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:500]:
        if sensitive_reason(e):
            continue
        rows.append({"name": e.name, "path": str(e), "dir": e.is_dir(), "type": "folder" if e.is_dir() else file_kind(e)})
    return ToolResult(True, f"{len(rows)} elementos en {p}", {"items": rows})


def plan_organization(folder: Path, mode: str = "type") -> list[dict]:
    groups = {"pdf": "PDF", "cad": "CAD", "excel": "Excel", "word": "Word", "audio": "Audio", "image": "Imagenes",
              "blender": "Blender", "other": "Otros"}
    moves = []
    for e in folder.iterdir():
        if not e.is_file() or sensitive_reason(e):
            continue
        if mode == "date":
            sub = time.strftime("%Y-%m", time.localtime(e.stat().st_mtime))
        else:
            sub = groups[file_kind(e)]
        dest = folder / sub / e.name
        if dest != e:
            moves.append({"from": str(e), "to": str(dest)})
    return moves


@tool("organize_folder", "Organiza los archivos de una carpeta en subcarpetas por tipo o por fecha (requiere confirmación).",
      parameters=obj({"path": s("carpeta a organizar"),
                      "mode": {"type": "string", "enum": ["type", "date"], "description": "criterio"},
                      "dry_run": {"type": "boolean", "description": "solo mostrar el plan"}}, ["path"]),
      risk=Risk.WRITE, category="files",
      summarize=lambda a: f"Organizar {a.get('path')} por {a.get('mode', 'type')}" + (" (simulación)" if a.get("dry_run") else ""))
async def organize_folder(ctx: ToolContext, path: str, mode: str = "type", dry_run: bool = False) -> ToolResult:
    folder = ctx.guard.check(path, must_exist=True)
    moves = await asyncio.to_thread(plan_organization, folder, mode)
    if dry_run:
        return ToolResult(True, f"Plan: {len(moves)} archivos se moverían.", {"moves": moves})
    done = []
    for m in moves:
        src, dst = Path(m["from"]), Path(m["to"])
        ctx.guard.check(dst)
        dst.parent.mkdir(exist_ok=True)
        if dst.exists():
            dst = dst.with_name(f"{dst.stem}_{int(time.time())}{dst.suffix}")
        shutil.move(str(src), str(dst))
        done.append({"from": str(src), "to": str(dst)})
    log = folder / f".jarvis_organize_{int(time.time())}.json"
    import json
    log.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    return ToolResult(True, f"Organizados {len(done)} archivos. Registro para deshacer: {log.name}",
                      {"moves": done, "undo_log": str(log)})


@tool("delete_file", "Envía un archivo a una carpeta de cuarentena de JARVIS (no borra definitivamente).",
      parameters=obj({"path": s("archivo")}, ["path"]), risk=Risk.DESTRUCTIVE, category="files",
      summarize=lambda a: f"ELIMINAR (mover a cuarentena) {a.get('path')}")
async def delete_file(ctx: ToolContext, path: str) -> ToolResult:
    from jarvis.config import data_dir
    p = ctx.guard.check(path, must_exist=True)
    if p.is_dir():
        return ToolResult(False, "Solo elimino archivos individuales, no carpetas.")
    q = data_dir() / "quarantine" / time.strftime("%Y%m%d_%H%M%S")
    q.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(q / p.name))
    return ToolResult(True, f"{p.name} movido a la cuarentena ({q}). Puedes restaurarlo desde allí.",
                      {"quarantine": str(q / p.name)})
