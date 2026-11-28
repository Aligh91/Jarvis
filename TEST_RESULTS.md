# Resultados de pruebas

Todas las pruebas usan **datos ficticios** (`tests/fixtures.py`: proyecto «26‑03006.02 Puente Rio Imaginario»,
contrato FIC‑2026‑018, minuta de reunión, documento con inyección). No se accede a sistemas corporativos.

## 1. Entorno cloud (Linux, sin GPU, sin micrófono) — 2026‑11‑28

`python -m pytest -q` → **98 passed, 8 skipped** (los 8 son de hardware local).

| Archivo | Cubre | Resultado |
|---|---|---|
| `tests/test_security.py` (30) | PathGuard (traversal, symlinks, credenciales, secretos internos), política de permisos (destructivo nunca auto, lockdown, taint), detección/aislamiento de inyección, redacción de secretos, almacén de secretos, autenticador (Host, throttling) | ✅ |
| `tests/test_core.py` (49) | Memoria y persistencia, cadena de auditoría (detecta manipulación), FTS5, **los 8 comandos MVP** + 13 intents más, fechas de recordatorios, búsqueda de proyecto, contenido «PBO 128» (excluye `passwords.txt`), resumen PDF offline, análisis de contrato, minuta, reporte DOCX, flujos de confirmación (sí/no), emergencia (bloqueo + mata procesos), herramientas deshabilitadas, skills, scripts con allowlist SHA‑256 | ✅ |
| `tests/test_llm_api.py` (19) | Agente con Ollama simulado (tool‑calling, límite de pasos, herramientas alucinadas), **inyección en documento → acción del LLM escalada a confirmación**, LLM no puede leer `id_rsa`, API (token, Host, chat, subida, pendientes, emergencia, ajustes de seguridad solo locales, descargas restringidas), WebSocket, cliente MCP con servidor falso, *egress guard* | ✅ |
| `web/e2e/run.mjs` (11 checks, Chromium real) | Conexión WS, chat, confirmación en UI y rechazo, auditoría íntegra, parada de emergencia y reanudación, sin errores JS, iPhone 15 Pro: token inválido rechazado, chat, sin scroll horizontal | ✅ — capturas en `docs/screenshots/` |
| Ollama real | — | ⏳ no disponible en la nube |

## 2. GitHub Actions (CI)

| Job | Resultado |
|---|---|
| Python tests ubuntu‑latest | ✅ |
| Python tests **windows‑latest** (Windows Server, sin GPU) | ✅ pruebas. El paso `doctor` detectó un **bug real** (consola cp1252 → `UnicodeEncodeError`), corregido en `jarvis/__main__.py` |
| PowerShell: parseo con Windows PowerShell 5.1 + PSScriptAnalyzer (errores) + carga de `common.ps1` | ✅ |
| Web UI build + E2E | ✅ tras mover datos de prueba a `tests/fixtures.py` |

(Ver la pestaña Actions del repositorio para el estado más reciente.)

## 3. Pendiente de validación local (Alienware) — NO verificado

Ejecutar `.\DOCTOR.ps1 -RunLocalTests` y anotar aquí los resultados reales.

| Funcionalidad | Prueba | Estado |
|---|---|---|
| `INSTALL.ps1` completo (winget, venv, Ollama, modelos, voces) | manual | ⏳ |
| NVML detecta RTX 5070, temperatura, VRAM | `test_nvml_detects_rtx_5070` | ⏳ |
| Enumerar ventanas abiertas | `test_enum_windows_lists_explorer_or_apps` | ⏳ |
| Abrir/cerrar aplicación (Bloc de notas, Blender) | `test_open_and_close_notepad` + manual | ⏳ |
| Captura de pantalla | `test_screenshot_png` | ⏳ |
| DPAPI | `test_dpapi_secret_roundtrip` | ⏳ |
| Ollama real (qwen3:8b) y latencia | `test_ollama_real_chat` | ⏳ |
| Whisper en GPU (Blackwell) | `test_faster_whisper_gpu` | ⏳ |
| Wake word «Jarvis», PTT, barge‑in, indicador de micrófono | manual | ⏳ |
| Piper / SAPI | manual | ⏳ |
| Ventana pywebview, bandeja, atajos globales | manual | ⏳ |
| Render Blender (OptiX) | `test_blender_detected` + manual | ⏳ |
| AutoCAD/Civil 3D Core Console | manual | ⏳ |
| Tailscale + iPhone (PWA, micrófono, notificaciones) | manual | ⏳ |

## Validación local
_(vacío — se completará en el Alienware)_
