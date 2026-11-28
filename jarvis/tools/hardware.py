"""Hardware monitoring: CPU, RAM, GPU/VRAM (NVML), temperatures, disks."""
from __future__ import annotations

import asyncio
import platform
import subprocess
import sys
import time
from typing import Any

import psutil

from jarvis.tools.base import ToolContext, ToolResult, i, obj, tool

try:  # nvidia-ml-py
    import pynvml  # type: ignore

    _NVML_IMPORT = True
except Exception:  # pragma: no cover
    pynvml = None
    _NVML_IMPORT = False

_nvml_ok: bool | None = None


def _nvml_init() -> bool:
    global _nvml_ok
    if _nvml_ok is None:
        if not _NVML_IMPORT:
            _nvml_ok = False
        else:
            try:
                pynvml.nvmlInit()
                _nvml_ok = True
            except Exception:
                _nvml_ok = False
    return bool(_nvml_ok)


def gpu_info() -> list[dict[str, Any]]:
    if not _nvml_init():
        return []
    gpus = []
    try:
        for idx in range(pynvml.nvmlDeviceGetCount()):
            h = pynvml.nvmlDeviceGetHandleByIndex(idx)
            name = pynvml.nvmlDeviceGetName(h)
            name = name.decode() if isinstance(name, bytes) else name
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            util = pynvml.nvmlDeviceGetUtilizationRates(h)
            g: dict[str, Any] = {
                "index": idx, "name": name,
                "vram_total_mb": round(mem.total / 2**20), "vram_used_mb": round(mem.used / 2**20),
                "vram_free_mb": round(mem.free / 2**20), "util_percent": util.gpu,
            }
            for key, fn in (
                ("temperature_c", lambda: pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)),
                ("power_w", lambda: round(pynvml.nvmlDeviceGetPowerUsage(h) / 1000, 1)),
                ("fan_percent", lambda: pynvml.nvmlDeviceGetFanSpeed(h)),
                ("driver", lambda: _dec(pynvml.nvmlSystemGetDriverVersion())),
            ):
                try:
                    g[key] = fn()
                except Exception:
                    g[key] = None
            procs = []
            try:
                for p in pynvml.nvmlDeviceGetGraphicsRunningProcesses(h) + pynvml.nvmlDeviceGetComputeRunningProcesses(h):
                    try:
                        pname = psutil.Process(p.pid).name()
                    except psutil.Error:
                        pname = "?"
                    procs.append({"pid": p.pid, "name": pname,
                                  "vram_mb": round((p.usedGpuMemory or 0) / 2**20)})
            except Exception:
                pass
            g["processes"] = sorted(procs, key=lambda x: -x["vram_mb"])[:10]
            gpus.append(g)
    except Exception:
        return gpus
    return gpus


def _dec(v: Any) -> Any:
    return v.decode() if isinstance(v, bytes) else v


def _nvidia_smi_fallback() -> list[dict[str, Any]]:
    """Used when NVML is not importable but nvidia-smi exists."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
    except Exception:
        return []
    gpus = []
    for idx, line in enumerate(out.stdout.strip().splitlines()):
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 5:
            gpus.append({"index": idx, "name": parts[0], "temperature_c": _num(parts[1]),
                         "util_percent": _num(parts[2]), "vram_used_mb": _num(parts[3]),
                         "vram_total_mb": _num(parts[4]), "processes": []})
    return gpus


def _num(x: str) -> float | None:
    try:
        return float(x)
    except ValueError:
        return None


def cpu_temperature() -> float | None:
    """CPU package temperature.

    Linux: psutil sensors. Windows: psutil has no sensors; we query
    LibreHardwareMonitor's WMI namespace if it is running (optional,
    documented in docs/HARDWARE.md); otherwise ``None``.
    """
    if hasattr(psutil, "sensors_temperatures"):
        try:
            temps = psutil.sensors_temperatures()
            for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                if temps.get(key):
                    return max(t.current for t in temps[key])
        except Exception:
            pass
    if sys.platform == "win32":
        return _lhm_cpu_temp()
    return None


_lhm_cache: tuple[float, float | None] = (0.0, None)


def _lhm_cpu_temp() -> float | None:  # pragma: no cover - Windows only
    global _lhm_cache
    if time.time() - _lhm_cache[0] < 10:
        return _lhm_cache[1]
    ps = ("Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction Stop | "
          "Where-Object { $_.SensorType -eq 'Temperature' -and $_.Name -match 'Package|Core Max|Tctl' } | "
          "Select-Object -First 1 -ExpandProperty Value")
    val = None
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, timeout=6,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        val = _num(out.stdout.strip()) if out.stdout.strip() else None
    except Exception:
        val = None
    _lhm_cache = (time.time(), val)
    return val


def disks() -> list[dict[str, Any]]:
    out = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            continue
        if u.total < 2**30:
            continue
        out.append({"mount": part.mountpoint, "fstype": part.fstype, "total_gb": round(u.total / 2**30, 1),
                    "used_gb": round(u.used / 2**30, 1), "free_gb": round(u.free / 2**30, 1),
                    "percent": u.percent})
    return out


def snapshot() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    gpus = gpu_info() or _nvidia_smi_fallback()
    return {
        "ts": time.time(),
        "host": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "cpu": {"percent": psutil.cpu_percent(interval=None), "per_core": psutil.cpu_percent(interval=None, percpu=True),
                "cores_logical": psutil.cpu_count(), "cores_physical": psutil.cpu_count(logical=False),
                "freq_mhz": round(freq.current) if freq else None, "temperature_c": cpu_temperature(),
                "model": platform.processor() or platform.machine()},
        "ram": {"total_gb": round(vm.total / 2**30, 1), "used_gb": round(vm.used / 2**30, 1),
                "percent": vm.percent},
        "gpus": gpus,
        "disks": disks(),
        "uptime_s": round(time.time() - psutil.boot_time()),
        "nvml": bool(_nvml_ok),
    }


def top_processes(n: int = 10, sort: str = "cpu") -> list[dict[str, Any]]:
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info", "username"]):
        try:
            procs.append((p, p.cpu_percent(None)))
        except psutil.Error:
            continue
    time.sleep(0.4)
    rows = []
    ncpu = psutil.cpu_count() or 1
    for p, _ in procs:
        try:
            cpu = p.cpu_percent(None) / ncpu
            mem = p.info["memory_info"].rss if p.info.get("memory_info") else 0
            rows.append({"pid": p.pid, "name": p.info.get("name") or "?", "cpu_percent": round(cpu, 1),
                         "ram_mb": round(mem / 2**20)})
        except psutil.Error:
            continue
    key = "cpu_percent" if sort == "cpu" else "ram_mb"
    rows.sort(key=lambda r: -r[key])
    return rows[:n]


def _fmt_status(snap: dict) -> str:
    lines = [f"CPU {snap['cpu']['percent']:.0f}%"
             + (f" · {snap['cpu']['temperature_c']:.0f} °C" if snap['cpu'].get('temperature_c') else ""),
             f"RAM {snap['ram']['used_gb']}/{snap['ram']['total_gb']} GB ({snap['ram']['percent']:.0f}%)"]
    for g in snap["gpus"]:
        t = f" · {g['temperature_c']:.0f} °C" if g.get("temperature_c") is not None else ""
        lines.append(f"GPU {g['name']}: {g.get('util_percent', 0):.0f}%{t} · VRAM "
                     f"{(g.get('vram_used_mb') or 0) / 1024:.1f}/{(g.get('vram_total_mb') or 0) / 1024:.1f} GB")
    if not snap["gpus"]:
        lines.append("GPU: no se detectó una GPU NVIDIA (NVML no disponible).")
    for d in snap["disks"][:4]:
        lines.append(f"Disco {d['mount']}: {d['free_gb']} GB libres de {d['total_gb']} GB")
    return "\n".join(lines)


@tool("system_status", "Estado del hardware: CPU, RAM, GPU, VRAM, temperaturas y discos.", category="hardware",
      safe_in_lockdown=True)
async def system_status(ctx: ToolContext) -> ToolResult:
    snap = await asyncio.to_thread(snapshot)
    return ToolResult(True, _fmt_status(snap), snap)


@tool("gpu_status", "Temperatura, uso y VRAM de la GPU NVIDIA.", category="hardware", safe_in_lockdown=True)
async def gpu_status(ctx: ToolContext) -> ToolResult:
    gpus = await asyncio.to_thread(lambda: gpu_info() or _nvidia_smi_fallback())
    if not gpus:
        return ToolResult(False, "No se detectó ninguna GPU NVIDIA o el driver/NVML no está disponible en este equipo.",
                          {"gpus": []})
    msgs = []
    for g in gpus:
        temp = g.get("temperature_c")
        msgs.append(f"{g['name']}: {temp if temp is not None else '?'} °C, uso {g.get('util_percent', '?')}%, "
                    f"VRAM {(g.get('vram_used_mb') or 0) / 1024:.1f}/{(g.get('vram_total_mb') or 0) / 1024:.1f} GB")
    return ToolResult(True, "\n".join(msgs), {"gpus": gpus})


@tool("top_processes", "Procesos que más CPU o RAM consumen.", category="hardware",
      parameters=obj({"limit": i("número de procesos", minimum=1, maximum=50),
                      "sort": {"type": "string", "enum": ["cpu", "ram"], "description": "criterio"}}),
      safe_in_lockdown=True)
async def top_processes_tool(ctx: ToolContext, limit: int = 8, sort: str = "cpu") -> ToolResult:
    rows = await asyncio.to_thread(top_processes, limit, sort)
    vm = psutil.virtual_memory()
    heavy = [r for r in rows if r["cpu_percent"] > 25 or r["ram_mb"] > vm.total / 2**20 * 0.15]
    text = "\n".join(f"{r['name']} (PID {r['pid']}): CPU {r['cpu_percent']}%, RAM {r['ram_mb']} MB" for r in rows)
    if heavy:
        text += "\n⚠ Consumo elevado: " + ", ".join(h["name"] for h in heavy)
    return ToolResult(True, text, {"processes": rows, "heavy": heavy})
