# Arquitectura

## Decisiones técnicas

| Área | Elección | Motivo |
|---|---|---|
| Backend | **Python 3.12 + FastAPI + Uvicorn** | Ecosistema IA (Whisper, Piper, NVML), async, WebSockets nativos |
| UI | **React 18 + TypeScript + Vite**, servida por FastAPI | Una sola UI para escritorio y móvil; build estático commiteado en `jarvis/web_dist` (no requiere Node en el PC) |
| Ventana de escritorio | **pywebview (Edge WebView2)** + **pystray** + **pynput** | WebView2 viene con Windows 11; evita Electron (≈150 MB) y Tauri (toolchain Rust). Fallback: navegador |
| LLM | **Ollama** (`qwen3:8b` chat+tools, `qwen2.5vl:7b` visión, `nomic-embed-text`) | Local, GPU, tool‑calling nativo; caben en 12 GB junto a Whisper |
| STT | **faster-whisper** `large-v3-turbo` fp16 (≈1.6 GB VRAM), CPU int8 de respaldo | Rápido y bilingüe |
| Wake word | **openWakeWord** `hey_jarvis` + respaldo VAD+Whisper («Jarvis …») | Gratis, local, CPU |
| TTS | **Piper** (es_ES davefx, en_GB alan) + respaldo SAPI | Neural, local, rápido |
| Persistencia | **SQLite (WAL) + FTS5** | Cero servicios extra; búsqueda de texto completo |
| Hardware | **psutil + NVML (nvidia-ml-py)**; temp CPU vía LibreHardwareMonitor opcional | Datos reales |
| Secretos | **DPAPI** (Windows) | Sin dependencias, ligado a la cuenta |
| Acceso remoto | **Tailscale Serve** (HTTPS en la tailnet) | Sin abrir puertos ni exponer a Internet |
| Integraciones | Adaptadores HTTP/CLI + **cliente MCP stdio** propio | Desacoplado, activable por configuración |

## Módulos

```
jarvis/
  config.py            Settings (pydantic) → %LOCALAPPDATA%\Jarvis\config.json
  core/                Core
    runtime.py         Contenedor: settings, memoria, guard, política, LLM, voz, tareas, bucles
    orchestrator.py    Pipeline de cada turno (skills → intents → agente LLM)
    intents.py         Router determinista ES/EN (funciona sin LLM)
    executor.py        ÚNICO punto de ejecución: permisos → confirmación → auditoría → ejecución
    tasks.py procs.py events.py   Tareas en segundo plano, subprocesos rastreados, bus de eventos
  llm/                 Local LLM: ollama.py, external.py (Claude opcional), models.py (catálogo 12 GB)
  voice/               Voice: stt.py, tts.py, service.py (wake word, VAD, PTT, barge‑in)
  tools/               Windows automation (system.py), hardware.py, files.py (búsqueda/índice),
                       documents.py + extract.py + summarize.py (análisis), personal.py (recordatorios, memoria, scripts)
  engineering/         analysis.py (contratos, reuniones, reportes), tools.py (proyectos, Blender, Core Console)
  memory/store.py      Memory: conversaciones, hechos, recordatorios, tareas, pendientes, auditoría, FTS
  security/            paths.py, permissions.py, injection.py, secrets.py, auth.py
  skills/manager.py    Skills JSON (macros de herramientas)
  integrations/        adapters.py, mcp_client.py, tools.py
  api/server.py        REST + WebSocket + estáticos
  desktop/app.py       Desktop interface (ventana, bandeja, atajos)
  doctor.py            Diagnóstico
web/                   Desktop + Mobile interface (React)
installer/ *.ps1       Installer
tests/                 Tests      docs/  Documentation
skills/                Skills de ejemplo
scripts/authorized/    Scripts autorizados (con allowlist por SHA‑256)
```

## Flujo de un turno

```
voz/texto → strip «Jarvis» → ¿confirmación pendiente? (sí/no)
          → ¿skill? → ¿intent determinista? → Executor
          → si no: agente Ollama (tool‑calling, máx. 6 pasos) → Executor por cada llamada
Executor: herramienta existe/disponible → valida args → PermissionPolicy
          → DENY | CONFIRM (pending_actions + evento) | ALLOW → ejecuta (o tarea en 2º plano) → audita
respuesta → SQLite → WebSocket (UI escritorio/móvil) → TTS opcional
```

## Presupuesto de VRAM (RTX 5070, 12 GB)

qwen3:8b Q4 (~6.5 GB con 8k ctx, KV q8) + Whisper turbo fp16 (~1.6 GB) + escritorio (~1 GB) ≈ 9 GB.
El modelo de visión se carga bajo demanda; Ollama descarga el inactivo (`keep_alive=20m`).
`OLLAMA_FLASH_ATTENTION=1` y `OLLAMA_KV_CACHE_TYPE=q8_0` los fija INSTALL.ps1.

## Extender

- **Herramienta nueva**: función `async` con `@tool(...)` (riesgo, esquema JSON) en un módulo listado en `core/runtime.py:TOOL_MODULES`. Queda expuesta al LLM, a la UI (gestor de herramientas) y al sistema de permisos automáticamente.
- **Skill**: JSON en `%LOCALAPPDATA%\Jarvis\skills` (ver `skills/*.json`).
- **Integración**: añade un `Adapter` en `integrations/adapters.py` y herramientas en `integrations/tools.py`.
- **Servidor MCP**: `config.json → integrations.civil3d_mcp = {enabled, command, args}` o `mcp_<nombre>`.
