# Roadmap

## v0.1 — MVP (hecho en la nube, pendiente de validación en el Alienware)
- [x] Núcleo, API, WebSocket, memoria SQLite, auditoría encadenada
- [x] Seguridad: permisos, confirmaciones, PathGuard, anti‑injection, emergencia, DPAPI
- [x] 42 herramientas (Windows, hardware, archivos, documentos, ingeniería, integraciones)
- [x] Router de intenciones ES/EN + agente Ollama con tool‑calling
- [x] Voz: Whisper, Piper/SAPI, wake word, PTT, barge‑in (código; validar en PC)
- [x] UI HUD escritorio + PWA móvil, E2E Playwright
- [x] Instalador PowerShell + CI (Linux/Windows)

## v0.2 — Validación local (primera sesión en el Alienware)
- [ ] Ejecutar `INSTALL.ps1`, `DOCTOR.ps1 -RunLocalTests`, corregir lo que falle
- [ ] Ajustar umbral de wake word y VAD con el micrófono real
- [ ] Medir latencias (STT, LLM, TTS) y VRAM simultánea; ajustar `num_ctx` / modelos
- [ ] Verificar Blender (OptiX en RTX 5070) y accoreconsole con Civil 3D
- [ ] Configurar `project_roots` reales y primera indexación

## v0.3 — Inteligencia
- [ ] Búsqueda semántica (embeddings `nomic-embed-text` en SQLite) además de FTS5
- [ ] OCR de PDFs escaneados con el modelo de visión (página → imagen)
- [ ] Resumen incremental de conversaciones largas en memoria
- [ ] Respuestas en streaming también con herramientas

## v0.4 — Ingeniería avanzada
- [ ] Servidor MCP propio para Civil 3D (.NET) — alineamientos, perfiles, superficies, cantidades
- [ ] Exportación a Smartsheet (API con token en DPAPI, transferencia externa explícita)
- [ ] Plantillas de reportes por cliente; comparación de versiones de planos/contratos
- [ ] Lectura de DWG vía ODA File Converter → DXF

## v0.5 — Ecosistema
- [ ] Web Push (VAPID) para notificaciones con la PWA cerrada en iOS 16.4+
- [ ] Adaptadores funcionales Paperclip/HyperFrames; flujos ComfyUI predefinidos
- [ ] Instalador MSI/winget propio y auto‑update firmado
- [ ] Voz personalizada (Piper fine‑tune) y wake word «Jarvis» entrenado específicamente
