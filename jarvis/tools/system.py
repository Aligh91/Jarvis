"""Windows control: applications, windows, documents, screenshots."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import psutil

from jarvis.config import outputs_dir
from jarvis.core.procs import spawn_detached
from jarvis.security.permissions import Risk
from jarvis.tools.base import ToolContext, ToolResult, obj, s, tool

IS_WIN = sys.platform == "win32"


def _strip_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(t.lower())).strip()


# alias -> (display name, process names, Windows candidate paths / commands)
PF = os.environ.get("ProgramFiles", r"C:\Program Files")
PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
LAD = os.environ.get("LOCALAPPDATA", "")

APP_CATALOG: dict[str, dict] = {
    "blender": {"name": "Blender", "procs": ["blender.exe", "blender"],
                "win": [rf"{PF}\Blender Foundation\Blender*\blender-launcher.exe",
                        rf"{PF}\Blender Foundation\Blender*\blender.exe"], "cmd": ["blender"]},
    "autocad": {"name": "AutoCAD", "procs": ["acad.exe"], "win": [rf"{PF}\Autodesk\AutoCAD *\acad.exe"]},
    "civil 3d": {"name": "Civil 3D", "procs": ["acad.exe"],
                 "win": [rf"{PF}\Autodesk\AutoCAD *\acad.exe"], "args": ["/product", "C3D", "/language", "en-US"]},
    "excel": {"name": "Excel", "procs": ["excel.exe"], "win": [rf"{PF}\Microsoft Office\root\Office16\EXCEL.EXE"],
              "uri": "excel:"},
    "word": {"name": "Word", "procs": ["winword.exe"], "win": [rf"{PF}\Microsoft Office\root\Office16\WINWORD.EXE"]},
    "outlook": {"name": "Outlook", "procs": ["outlook.exe", "olk.exe"],
                "win": [rf"{PF}\Microsoft Office\root\Office16\OUTLOOK.EXE"]},
    "powerpoint": {"name": "PowerPoint", "procs": ["powerpnt.exe"],
                   "win": [rf"{PF}\Microsoft Office\root\Office16\POWERPNT.EXE"]},
    "teams": {"name": "Teams", "procs": ["ms-teams.exe", "teams.exe"], "uri": "msteams:"},
    "chrome": {"name": "Google Chrome", "procs": ["chrome.exe", "chrome"],
               "win": [rf"{PF}\Google\Chrome\Application\chrome.exe"], "cmd": ["google-chrome"]},
    "edge": {"name": "Microsoft Edge", "procs": ["msedge.exe"], "win": [rf"{PF86}\Microsoft\Edge\Application\msedge.exe"]},
    "explorador": {"name": "Explorador de archivos", "procs": ["explorer.exe"], "win": [r"C:\Windows\explorer.exe"]},
    "bloc de notas": {"name": "Bloc de notas", "procs": ["notepad.exe"], "win": [r"C:\Windows\System32\notepad.exe"],
                      "cmd": ["gedit"]},
    "calculadora": {"name": "Calculadora", "procs": ["calculatorapp.exe", "calc.exe"], "uri": "calculator:"},
    "vscode": {"name": "Visual Studio Code", "procs": ["code.exe", "code"],
               "win": [rf"{LAD}\Programs\Microsoft VS Code\Code.exe"], "cmd": ["code"]},
    "smartsheet": {"name": "Smartsheet", "procs": ["smartsheet.exe"], "url": "https://app.smartsheet.com"},
    "spotify": {"name": "Spotify", "procs": ["spotify.exe"], "uri": "spotify:"},
    "terminal": {"name": "Windows Terminal", "procs": ["windowsterminal.exe"], "win": [rf"{LAD}\Microsoft\WindowsApps\wt.exe"]},
    "administrador de tareas": {"name": "Administrador de tareas", "procs": ["taskmgr.exe"],
                                "win": [r"C:\Windows\System32\Taskmgr.exe"]},
    "comfyui": {"name": "ComfyUI", "procs": [], "url": "http://127.0.0.1:8188"},
    "ollama": {"name": "Ollama", "procs": ["ollama app.exe", "ollama.exe"], "win": [rf"{LAD}\Programs\Ollama\ollama app.exe"]},
}

ALIASES = {
    "civil3d": "civil 3d", "civil": "civil 3d", "acad": "autocad", "cad": "autocad", "notepad": "bloc de notas",
    "notas": "bloc de notas", "calculator": "calculadora", "calc": "calculadora", "explorer": "explorador",
    "file explorer": "explorador", "explorador de archivos": "explorador", "visual studio code": "vscode",
    "vs code": "vscode", "code": "vscode", "google chrome": "chrome", "navegador": "edge", "browser": "edge",
    "microsoft edge": "edge", "task manager": "administrador de tareas", "microsoft teams": "teams",
    "power point": "powerpoint", "correo": "outlook", "mail": "outlook", "hoja de calculo": "excel",
}


def resolve_app(name: str) -> tuple[str, dict] | None:
    n = norm(name).strip(" .?!¡¿")
    n = re.sub(r"^(el|la|los|las|the|app|aplicacion|programa)\s+", "", n)
    key = ALIASES.get(n, n)
    if key in APP_CATALOG:
        return key, APP_CATALOG[key]
    for k in APP_CATALOG:
        if k in n or n in k and len(n) >= 4:
            return k, APP_CATALOG[k]
    return None


def _glob_first(patterns: list[str]) -> str | None:
    import glob
    for pat in patterns:
        hits = sorted(glob.glob(pat), reverse=True)  # newest version first (lexicographic)
        if hits:
            return hits[0]
    return None


def start_menu_shortcuts() -> list[Path]:
    roots = [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs"]
    out: list[Path] = []
    for r in roots:
        if r.is_dir():
            out += list(r.rglob("*.lnk"))
    return out


def find_shortcut(name: str) -> Path | None:
    n = norm(name)
    best = None
    for lnk in start_menu_shortcuts():
        stem = norm(lnk.stem)
        if stem == n:
            return lnk
        if n in stem and (best is None or len(stem) < len(norm(best.stem))):
            if "uninstall" not in stem and "desinstalar" not in stem:
                best = lnk
    return best


def open_path_with_default_app(path: str) -> None:
    if IS_WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        spawn_detached(["open", path])
    else:
        spawn_detached(["xdg-open", path])


@tool("open_app", "Abre una aplicación instalada por su nombre (p. ej. Blender, AutoCAD, Excel, Civil 3D).",
      parameters=obj({"name": s("nombre de la aplicación")}, ["name"]), risk=Risk.EXECUTE, category="windows",
      default_policy="allow", summarize=lambda a: f"Abrir la aplicación {a.get('name')}")
async def open_app(ctx: ToolContext, name: str) -> ToolResult:
    resolved = resolve_app(name)
    if resolved:
        key, app = resolved
        if key == "blender" and ctx.settings.engineering.blender_path:
            spawn_detached([ctx.settings.engineering.blender_path])
            return ToolResult(True, f"Abriendo {app['name']}.", {"app": key}, pending_validation=True)
        if IS_WIN:
            exe = _glob_first(app.get("win", []))
            if exe:
                spawn_detached([exe] + app.get("args", []))
                return ToolResult(True, f"Abriendo {app['name']}.", {"app": key, "exe": exe}, pending_validation=True)
            lnk = find_shortcut(app["name"])
            if lnk:
                os.startfile(str(lnk))  # type: ignore[attr-defined]
                return ToolResult(True, f"Abriendo {app['name']}.", {"app": key, "shortcut": str(lnk)},
                                  pending_validation=True)
            if app.get("uri"):
                os.startfile(app["uri"])  # type: ignore[attr-defined]
                return ToolResult(True, f"Abriendo {app['name']}.", {"app": key}, pending_validation=True)
        else:
            for cmd in [app.get("cmd")] if app.get("cmd") else []:
                from shutil import which
                if which(cmd[0]):
                    spawn_detached(cmd)
                    return ToolResult(True, f"Abriendo {app['name']}.", {"app": key})
        if app.get("url"):
            import webbrowser
            webbrowser.open(app["url"])
            return ToolResult(True, f"Abriendo {app['name']} en el navegador.", {"app": key, "url": app["url"]})
        return ToolResult(False, f"{app['name']} no parece estar instalado en este equipo.", {"app": key},
                          pending_validation=not IS_WIN)
    if IS_WIN:
        lnk = find_shortcut(name)
        if lnk:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
            return ToolResult(True, f"Abriendo {lnk.stem}.", {"shortcut": str(lnk)}, pending_validation=True)
    return ToolResult(False, f"No encontré una aplicación llamada «{name}».")


def _matching_processes(app_key: str | None, name: str) -> list[psutil.Process]:
    targets = set()
    if app_key:
        targets = {p.lower() for p in APP_CATALOG[app_key]["procs"]}
    n = norm(name)
    out = []
    for p in psutil.process_iter(["name"]):
        pname = (p.info.get("name") or "").lower()
        if (targets and pname in targets) or (not targets and n and n.replace(" ", "") in pname.replace(" ", "")):
            out.append(p)
    return out


@tool("close_app", "Cierra una aplicación abierta (cierre normal; la app puede pedir guardar cambios).",
      parameters=obj({"name": s("nombre de la aplicación"),
                      "force": {"type": "boolean", "description": "forzar cierre (puede perder datos)"}}, ["name"]),
      risk=Risk.EXECUTE, category="windows",
      summarize=lambda a: f"Cerrar {a.get('name')}" + (" (FORZADO)" if a.get("force") else ""))
async def close_app(ctx: ToolContext, name: str, force: bool = False) -> ToolResult:
    resolved = resolve_app(name)
    key = resolved[0] if resolved else None
    if key == "explorador" and not force:
        return ToolResult(False, "Por seguridad no cierro el Explorador de Windows.")
    procs = _matching_processes(key, name)
    protected = {"explorer.exe", "csrss.exe", "winlogon.exe", "lsass.exe", "services.exe", "svchost.exe",
                 "msmpeng.exe", "smss.exe", "wininit.exe", "dwm.exe", "python.exe", "pythonw.exe"}
    procs = [p for p in procs if (p.info.get("name") or "").lower() not in protected and p.pid != os.getpid()]
    if not procs:
        return ToolResult(False, f"No encontré {name} en ejecución.")
    closed = 0
    for p in procs:
        try:
            if IS_WIN and not force:
                subprocess.run(["taskkill", "/PID", str(p.pid)], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            elif force:
                p.kill()
            else:
                p.terminate()
            closed += 1
        except (psutil.Error, OSError, subprocess.SubprocessError):
            continue
    return ToolResult(closed > 0, f"Solicitado el cierre de {closed} proceso(s) de {name}.",
                      {"pids": [p.pid for p in procs]}, pending_validation=IS_WIN)


def list_windows() -> list[dict]:
    if IS_WIN:
        return _win_enum_windows()
    rows = []
    gui_like = {"blender", "code", "firefox", "chrome", "gedit", "nautilus", "libreoffice", "soffice.bin"}
    for p in psutil.process_iter(["pid", "name", "username"]):
        n = (p.info.get("name") or "").lower()
        if n in gui_like:
            rows.append({"pid": p.pid, "process": n, "title": n})
    return rows


def _win_enum_windows() -> list[dict]:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    results: list[dict] = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            pname = psutil.Process(pid.value).name()
        except psutil.Error:
            pname = "?"
        if buf.value not in ("Program Manager", "Settings", "Configuración") and pname.lower() != "textinputhost.exe":
            results.append({"pid": pid.value, "process": pname, "title": buf.value})
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return results


@tool("list_open_apps", "Lista las aplicaciones/ventanas abiertas actualmente.", category="windows",
      safe_in_lockdown=True)
async def list_open_apps(ctx: ToolContext) -> ToolResult:
    wins = await asyncio.to_thread(list_windows)
    by_proc: dict[str, list[str]] = {}
    for w in wins:
        by_proc.setdefault(w["process"], []).append(w["title"])
    if not by_proc:
        return ToolResult(True, "No detecto aplicaciones con ventana abiertas.", {"windows": wins},
                          pending_validation=not IS_WIN)
    text = "\n".join(f"• {p.replace('.exe', '')}: {', '.join(t[:60] for t in titles[:3])}"
                     for p, titles in sorted(by_proc.items()))
    return ToolResult(True, f"Aplicaciones abiertas ({len(by_proc)}):\n{text}", {"windows": wins},
                      pending_validation=not IS_WIN)


@tool("list_processes", "Lista procesos en ejecución, opcionalmente filtrados por nombre.",
      parameters=obj({"filter": s("texto a buscar en el nombre del proceso")}), category="windows",
      safe_in_lockdown=True)
async def list_processes(ctx: ToolContext, filter: str = "") -> ToolResult:  # noqa: A002
    f = filter.lower()
    rows = []
    for p in psutil.process_iter(["pid", "name", "memory_info", "status"]):
        n = p.info.get("name") or ""
        if f and f not in n.lower():
            continue
        mi = p.info.get("memory_info")
        rows.append({"pid": p.pid, "name": n, "ram_mb": round(mi.rss / 2**20) if mi else 0,
                     "status": p.info.get("status")})
    rows.sort(key=lambda r: -r["ram_mb"])
    text = f"{len(rows)} procesos" + (f" que coinciden con «{filter}»" if filter else "") + ". Mayores: " + \
        ", ".join(f"{r['name']} ({r['ram_mb']} MB)" for r in rows[:8])
    return ToolResult(True, text, {"processes": rows[:200]})


@tool("screenshot", "Captura la pantalla y la guarda como PNG.", risk=Risk.READ, category="windows",
      parameters=obj({"monitor": {"type": "integer", "description": "0 = todos, 1 = principal"}}))
async def screenshot(ctx: ToolContext, monitor: int = 1) -> ToolResult:
    def grab() -> str:
        import mss
        import mss.tools
        with mss.mss() as sct:
            mons = sct.monitors
            idx = monitor if 0 <= monitor < len(mons) else 1
            img = sct.grab(mons[idx])
            path = outputs_dir() / f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
            mss.tools.to_png(img.rgb, img.size, output=str(path))
            return str(path)
    try:
        path = await asyncio.to_thread(grab)
    except Exception as e:  # noqa: BLE001
        return ToolResult(False, f"No se pudo capturar la pantalla: {e}", pending_validation=True)
    return ToolResult(True, f"Captura guardada en {path}", {"path": path}, artifacts=[path])


@tool("open_document", "Abre un archivo o carpeta con su aplicación predeterminada.",
      parameters=obj({"path": s("ruta del archivo")}, ["path"]), risk=Risk.EXECUTE, category="files",
      default_policy="allow", summarize=lambda a: f"Abrir {a.get('path')}")
async def open_document(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.guard.check(path, must_exist=True)
    if p.suffix.lower() in {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".scr", ".com", ".lnk", ".hta",
                            ".jse", ".wsf", ".reg", ".py"}:
        return ToolResult(False, "Por seguridad no abro ejecutables ni scripts con este comando. "
                                 "Usa 'ejecutar script autorizado'.")
    await asyncio.to_thread(open_path_with_default_app, str(p))
    return ToolResult(True, f"Abriendo {p.name}.", {"path": str(p)}, pending_validation=not IS_WIN)
