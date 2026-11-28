# Progreso

Última actualización: 2026‑11‑28 (sesión Claude Code Cloud, sin acceso al PC).

## Completado
| Prioridad | Área | Estado | Notas |
|---|---|---|---|
| 1 | MVP extremo a extremo | ✅ | Texto → intent/LLM → herramienta → respuesta → UI/WS. 8 comandos MVP enrutados y probados (los dependientes de Windows, pendientes de validación local) |
| 2 | Seguridad | ✅ | Permisos por riesgo, confirmaciones, PathGuard, bloqueo de credenciales, anti‑injection con taint tracking, auditoría encadenada, DPAPI, token + Host allow‑list, emergencia |
| 3 | Instalador Windows | ✅ (sin ejecutar en Windows real) | INSTALL/START/UPDATE/DOCTOR/UNINSTALL/SETUP‑TAILSCALE; sintaxis validada en PS 5.1 y PSScriptAnalyzer en CI |
| 4 | IA local | ✅ (mock) | Cliente Ollama con tool‑calling, visión, streaming; catálogo de modelos para 12 GB; agente probado con Ollama simulado |
| 5 | Control de Windows | ✅ (código) | Abrir/cerrar apps (catálogo + menú Inicio), ventanas (EnumWindows), procesos, capturas, documentos |
| 6 | Voz | ✅ (código) | Whisper GPU/CPU, Piper/SAPI, openWakeWord + respaldo keyword, PTT, barge‑in, micrófono del iPhone vía subida |
| 7 | Interfaz | ✅ | HUD React (núcleo animado, visualizador, gauges, tareas, actividad, historial, habilidades, seguridad, ajustes), ventana pywebview + bandeja + atajos |
| 8 | Ingeniería civil | ✅ | Proyectos por número, contratos (cláusulas/riesgos/montos), reuniones (tareas/decisiones), reportes DOCX, seguimiento XLSX, Blender GPU, Core Console |
| 9 | Móvil | ✅ | PWA responsive, token, Tailscale Serve, notificaciones en primer plano |
| 10 | Integraciones | ✅ (adaptadores) | MCP stdio (probado con servidor falso), n8n, Home Assistant, ComfyUI, Docker, FFmpeg, Claude Code; Paperclip/HyperFrames solo estado |

## Commits principales
1. Backend núcleo · 2. Suite de pruebas · 3‑4. Interfaz web + E2E · 5. Instalador · 6. CI · 7. Fix consola Windows (detectado por CI) + docs

## Siguiente
Ver `HANDOFF.md` (validación local) y `ROADMAP.md` (v0.2+).
