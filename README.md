# J.A.R.V.I.S. — asistente personal autónomo y local

Asistente inspirado en JARVIS (Iron Man) para un **Alienware Aurora ACT1250** (Core Ultra 7 265KF ·
RTX 5070 12 GB · 32 GB DDR5 · Windows 11), orientado a un **Project Manager de ingeniería civil**
(Civil 3D, AutoCAD, Blender, Excel, Smartsheet).

- **IA 100 % local** con Ollama (sin suscripciones ni APIs de pago). Claude es opcional y está desactivado.
- **Voz**: «Jarvis…», push‑to‑talk, Faster‑Whisper (GPU), Piper TTS, interrupción de respuestas.
- **Control de Windows**: abrir/cerrar apps, ventanas abiertas, procesos, hardware (CPU/GPU/VRAM/temps/discos), capturas.
- **Archivos y documentos**: búsqueda por nombre y contenido (FTS5), resúmenes, análisis de contratos, actas de reunión, transcripción.
- **Ingeniería**: proyectos por número (`26-03006.02`), DWG/PDF/Excel, reportes Word, listas de seguimiento Excel, render Blender, scripts AutoCAD/Civil 3D, MCP.
- **Seguridad**: permisos por herramienta, directorios autorizados, confirmaciones, anti prompt‑injection, auditoría encadenada, parada de emergencia.
- **Interfaz** HUD de escritorio (ventana + bandeja + atajos) y **app web móvil** (PWA) vía Tailscale.

![Escritorio](docs/screenshots/desktop-core.png)

## Instalación (Windows 11)

```powershell
git clone https://github.com/aligh91/jarvis.git
cd jarvis
git checkout claude/jarvis-personal-ai-assistant-2bcxpy
powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1
```

| Script | Función |
|---|---|
| `INSTALL.ps1` | Detecta hardware/drivers/espacio, instala lo que falte (winget), crea `.venv`, configura Ollama, descarga modelos verificando VRAM/disco, voces, accesos directos |
| `START.ps1` | Inicia Ollama + JARVIS (`-Browser`, `-ServerOnly`, `-TrayOnly`) |
| `DOCTOR.ps1` | Diagnóstico (`-Fix`, `-RunLocalTests` para validar en el hardware real) |
| `UPDATE.ps1` | `git pull --ff-only` seguro + reinstalación + pruebas |
| `UNINSTALL.ps1` | Desinstalación limpia (`-RemoveData`, `-RemoveModels`) |
| `SETUP-TAILSCALE.ps1` | Acceso privado desde el iPhone (sin abrir puertos) |

## Uso rápido

| Di o escribe | Acción |
|---|---|
| «Jarvis, abre Blender» | `open_app` |
| «Jarvis, busca el proyecto 26-03006.02» | `find_project` (clasifica DWG/PDF/Excel) |
| «Jarvis, resume este PDF» (adjunto) | `summarize_document` |
| «Jarvis, transcribe esta grabación» | `transcribe_audio` (TXT + SRT) |
| «Jarvis, ¿cuál es la temperatura de mi GPU?» | `gpu_status` (NVML) |
| «Jarvis, ¿qué aplicaciones están abiertas?» | `list_open_apps` |
| «Jarvis, busca documentos que mencionen PBO 128» | `search_content` (índice FTS5) |
| «Jarvis, ejecuta este render de Blender» | `blender_render` (GPU OptiX/CUDA, con confirmación) |
| «analiza este contrato» · «extrae las tareas de esta reunión» · «recuérdame … en 20 minutos» · «para todo» | … |

Atajos: **Ctrl+Alt+J** escuchar · **Ctrl+Alt+Espacio** push‑to‑talk · **Ctrl+Alt+Shift+S** emergencia · **Esc** callar.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest -q                       # pruebas (datos ficticios)
python -m jarvis serve          # http://127.0.0.1:8765
cd web && npm ci && npm run build && node e2e/run.mjs   # UI + E2E
```

Documentación: [ARCHITECTURE](ARCHITECTURE.md) · [SECURITY](SECURITY.md) · [PROGRESS](PROGRESS.md) ·
[ROADMAP](ROADMAP.md) · [TEST_RESULTS](TEST_RESULTS.md) · [HANDOFF](HANDOFF.md) · [docs/](docs/)
