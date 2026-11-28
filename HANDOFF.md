# HANDOFF — continuar JARVIS en el Alienware (Claude Code Local)

## Estado en una línea
MVP completo desarrollado y probado en la nube (Linux + runner Windows de GitHub, sin GPU/micrófono).
**Falta la validación en el hardware real.** Rama: `claude/jarvis-personal-ai-assistant-2bcxpy` en `github.com/aligh91/jarvis`.

## Qué está verificado y qué no
- ✅ Verificado en la nube: lógica, seguridad, API, UI (E2E en Chromium), pruebas en Windows Server (CI), sintaxis PowerShell 5.1 + PSScriptAnalyzer.
- ⏳ **Pendiente de validación local** (no probado nunca): instalación real con winget, NVML/RTX 5070, Ollama con GPU,
  Faster‑Whisper CUDA en Blackwell, micrófono/wake word/PTT, Piper/SAPI, ventana pywebview + bandeja + atajos,
  abrir/cerrar apps reales, enumeración de ventanas, capturas, DPAPI, Blender/accoreconsole, Tailscale.
  Ver `TEST_RESULTS.md` → tabla «Pendiente de validación local».

## Pasos exactos (≈30‑60 min, la mayoría descargas)
```powershell
# 1. Clonar (si no existe) — en PowerShell normal (no admin)
cd $HOME
git clone https://github.com/aligh91/jarvis.git
cd jarvis
git checkout claude/jarvis-personal-ai-assistant-2bcxpy

# 2. Instalar (pregunta antes de instalar Python/Ollama y descargar modelos; -Yes para desatendido)
powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1

# 3. Diagnóstico + pruebas en el hardware real
powershell -ExecutionPolicy Bypass -File .\DOCTOR.ps1 -RunLocalTests

# 4. Configurar carpetas reales (Ajustes → Seguridad/Ingeniería en la UI, o editar
#    %LOCALAPPDATA%\Jarvis\config.json: security.authorized_dirs, engineering.project_roots)
# 5. Indexar documentos
.\.venv\Scripts\python -m jarvis index
# 6. Probar los 8 comandos del MVP por voz y texto (README → Uso rápido)
# 7. (Opcional) iPhone
powershell -ExecutionPolicy Bypass -File .\SETUP-TAILSCALE.ps1
```

## Prompt de continuación (pégalo en Claude Code al encender el Alienware)

```text
Estás en mi Alienware Aurora (Windows 11, Core Ultra 7 265KF, RTX 5070 12 GB, 32 GB RAM).
Continúa el proyecto JARVIS del repositorio aligh91/jarvis, rama claude/jarvis-personal-ai-assistant-2bcxpy.
Lee primero HANDOFF.md, PROGRESS.md, TEST_RESULTS.md, ARCHITECTURE.md y SECURITY.md. No rehagas trabajo ya hecho.

Objetivo de esta sesión: validación local y corrección.
1. git pull. Ejecuta .\INSTALL.ps1 (usa -Yes salvo para la descarga de modelos, donde muéstrame el plan antes).
   Si un paso falla, diagnostica con .\DOCTOR.ps1, corrige el script o el código y vuelve a ejecutar.
2. Ejecuta .\DOCTOR.ps1 -RunLocalTests y corrige cada fallo de tests/test_windows_local.py.
3. Arranca .\START.ps1 y valida conmigo, uno a uno, los 8 comandos del MVP por texto y por voz:
   abre Blender · busca el proyecto 26-03006.02 · resume este PDF · transcribe esta grabación ·
   temperatura de mi GPU · qué aplicaciones están abiertas · documentos que mencionen PBO 128 · render de Blender.
   Usa solo datos ficticios (scripts/dev/demo_seed.py crea un espacio de prueba) salvo que yo indique carpetas reales.
4. Mide latencias (STT, primera respuesta LLM, TTS) y uso de VRAM con voz + LLM simultáneos; ajusta modelos/num_ctx
   en jarvis/llm/models.py y config si hace falta. Calibra wake_word_threshold y VAD con mi micrófono.
5. Actualiza TEST_RESULTS.md (sección «Validación local» con resultados REALES, sin inventar),
   PROGRESS.md y HANDOFF.md. Haz commits pequeños y push a la misma rama.
Reglas: no desactives Defender/firewall, no abras puertos, no uses APIs de pago, pide confirmación antes de
instalar algo no listado en INSTALL.ps1, y nunca marques como verificado algo que no hayas probado.
Después continúa con ROADMAP.md v0.2 → v0.3.
```

## Mapa rápido del código
- Entrada: `jarvis/__main__.py` (`serve`, `desktop`, `doctor`, `token`, `secret`, `approve-script`, `pull-models`, `index`, `ask`).
- Cada turno: `core/orchestrator.py` → `core/intents.py` (rápido) o agente Ollama → `core/executor.py` (permisos/auditoría).
- Herramientas: `tools/*.py`, `engineering/tools.py`, `integrations/tools.py` (decorador `@tool`).
- UI: `web/src` → `npm run build` genera `jarvis/web_dist` (commiteado). E2E: `node web/e2e/run.mjs`.
- Datos de usuario: `%LOCALAPPDATA%\Jarvis` (config.json, data/jarvis.db, secrets/ DPAPI, logs/, models/piper).

## Problemas conocidos / riesgos para la sesión local
1. **CTranslate2 + Blackwell (sm_120)**: si Whisper no usa la GPU, `stt.py` cae a CPU (funciona, más lento). Probar `pip install -U ctranslate2 faster-whisper`.
2. **openWakeWord `hey_jarvis`** se entrenó con «hey jarvis»; decir solo «Jarvis» puede requerir bajar el umbral o usar el modo keyword (VAD+Whisper), ya implementado como respaldo.
3. **pywebview** requiere WebView2 (incluido en Windows 11). Si no abre, `START.ps1 -Browser`.
4. **Temperatura de CPU**: requiere LibreHardwareMonitor (docs/HARDWARE.md).
5. `close_app` usa `taskkill` sin `/F` (permite guardar). Civil 3D y AutoCAD comparten `acad.exe`.
6. Piper: URLs de voces en `INSTALL.ps1` (Hugging Face rhasspy/piper-voices v1.0.0); si cambian, actualizar.
