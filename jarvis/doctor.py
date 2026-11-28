"""Self-diagnostics used by ``python -m jarvis doctor`` and DOCTOR.ps1."""
from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from pathlib import Path


def _c(name: str, status: str, detail: str, fix: str = "") -> dict:
    return {"name": name, "status": status, "detail": detail, "fix": fix}


async def run_doctor() -> dict:
    from jarvis import __version__
    from jarvis.config import jarvis_home, load_settings
    from jarvis.llm.ollama import OllamaProvider
    from jarvis.tools.hardware import gpu_info, snapshot

    s = load_settings()
    checks: list[dict] = []
    checks.append(_c("JARVIS", "info", f"v{__version__} · Python {platform.python_version()} · {platform.platform()}"))
    v = sys.version_info
    checks.append(_c("Python", "ok" if (3, 11) <= v[:2] <= (3, 13) else "warn", f"{v.major}.{v.minor}",
                     "" if v[:2] >= (3, 11) else "Instala Python 3.12 (winget install Python.Python.3.12)"))
    checks.append(_c("Datos", "ok", str(jarvis_home())))

    snap = snapshot()
    checks.append(_c("CPU", "info", f"{snap['cpu']['model']} · {snap['cpu']['cores_logical']} hilos"))
    checks.append(_c("RAM", "ok" if snap["ram"]["total_gb"] >= 15 else "warn", f"{snap['ram']['total_gb']} GB"))
    gpus = gpu_info()
    if gpus:
        g = gpus[0]
        vram = g["vram_total_mb"] / 1024
        checks.append(_c("GPU", "ok" if vram >= 11 else "warn",
                         f"{g['name']} · {vram:.1f} GB VRAM · driver {g.get('driver')} · {g.get('temperature_c')} °C"))
    else:
        checks.append(_c("GPU", "warn", "NVML no disponible / sin GPU NVIDIA",
                         "Instala el driver NVIDIA Game Ready/Studio más reciente (requerido para RTX 5070)."))
    if snap["cpu"].get("temperature_c") is None:
        checks.append(_c("Temperatura CPU", "info", "No disponible sin sensor externo",
                         "Opcional: ejecuta LibreHardwareMonitor (ver docs/HARDWARE.md)."))
    for d in snap["disks"]:
        if d["free_gb"] < 30:
            checks.append(_c(f"Disco {d['mount']}", "warn", f"{d['free_gb']} GB libres", "Libera espacio (modelos ~12 GB)."))
        else:
            checks.append(_c(f"Disco {d['mount']}", "ok", f"{d['free_gb']} GB libres de {d['total_gb']} GB"))

    prov = OllamaProvider(s.llm)
    if await prov.available():
        names = {m["name"] for m in await prov.list_models()}
        checks.append(_c("Ollama", "ok", f"v{await prov.version()} en {s.llm.ollama_url}"))
        for m in (s.llm.chat_model, s.llm.vision_model):
            ok = m in names or f"{m}:latest" in names
            checks.append(_c(f"Modelo {m}", "ok" if ok else "warn", "instalado" if ok else "no descargado",
                             "" if ok else f"ollama pull {m}"))
    else:
        checks.append(_c("Ollama", "fail", f"No responde en {s.llm.ollama_url}",
                         "winget install Ollama.Ollama ; luego START.ps1"))

    def mod(name: str, label: str, fix: str, level: str = "warn") -> None:
        ok = importlib.util.find_spec(name) is not None
        checks.append(_c(label, "ok" if ok else level, "instalado" if ok else "no instalado", "" if ok else fix))

    mod("faster_whisper", "Faster-Whisper (STT)", "pip install -e .[voice]")
    mod("sounddevice", "sounddevice (micrófono)", "pip install -e .[voice]")
    mod("openwakeword", "openWakeWord (palabra clave)", "pip install openwakeword", "info")
    mod("piper", "Piper TTS", "pip install piper-tts", "info")
    mod("webview", "pywebview (ventana)", "pip install -e .[desktop]", "info")
    mod("pystray", "pystray (bandeja)", "pip install -e .[desktop]", "info")
    mod("pynput", "pynput (atajos globales)", "pip install -e .[desktop]", "info")
    if importlib.util.find_spec("ctranslate2"):
        try:
            import ctranslate2
            n = ctranslate2.get_cuda_device_count()
            checks.append(_c("CUDA para Whisper", "ok" if n else "warn", f"{n} dispositivo(s) CUDA",
                             "" if n else "Whisper usará CPU. Verifica driver NVIDIA/cuDNN 9."))
        except Exception as e:  # noqa: BLE001
            checks.append(_c("CUDA para Whisper", "warn", str(e)))
    from jarvis.voice.tts import piper_dir
    voices = sorted(p.stem for p in piper_dir().glob("*.onnx"))
    checks.append(_c("Voces Piper", "ok" if voices else "info", ", ".join(voices) or "ninguna",
                     "" if voices else "INSTALL.ps1 -Voice descarga es_ES/en_GB"))
    for exe, label in (("ffmpeg", "FFmpeg"), ("git", "Git"), ("tailscale", "Tailscale (opcional)")):
        path = shutil.which(exe)
        checks.append(_c(label, "ok" if path else ("info" if "opcional" in label else "warn"), path or "no encontrado"))
    from jarvis.engineering.tools import find_accoreconsole, find_blender
    b = find_blender(s.engineering.blender_path)
    checks.append(_c("Blender", "ok" if b else "info", b or "no encontrado"))
    a = find_accoreconsole(s.engineering.autocad_core_console)
    checks.append(_c("AutoCAD Core Console", "ok" if a else "info", a or "no encontrado (Civil 3D/AutoCAD)"))
    for d in s.security.authorized_dirs:
        checks.append(_c("Directorio autorizado", "ok" if Path(d).exists() else "warn", d))
    if s.security.bind_host not in ("127.0.0.1", "localhost"):
        checks.append(_c("Exposición de red", "warn", f"bind_host={s.security.bind_host}",
                         "Usa 127.0.0.1 + Tailscale Serve en lugar de abrir puertos."))
    else:
        checks.append(_c("Exposición de red", "ok", "Solo localhost"))
    web = Path(__file__).resolve().parent / "web_dist" / "index.html"
    checks.append(_c("Interfaz web", "ok" if web.exists() else "fail", str(web) if web.exists() else "no compilada",
                     "" if web.exists() else "cd web; npm ci; npm run build"))
    counts = {k: sum(1 for c in checks if c["status"] == k) for k in ("ok", "warn", "fail", "info")}
    return {"checks": checks, "counts": counts,
            "summary": f"{counts['ok']} OK, {counts['warn']} avisos, {counts['fail']} errores"}
