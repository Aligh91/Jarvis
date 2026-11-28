# Seguridad y privacidad

## Principios
1. **Local por defecto**: el servidor solo escucha en `127.0.0.1`; ningún dato sale del PC salvo activación explícita.
2. **El modelo nunca ejecuta nada directamente**: solo propone llamadas a herramientas tipadas; todas pasan por `core/executor.py`.
3. **No hay shell arbitraria**: no existe herramienta de comandos libres. Los subprocesos usan listas de argumentos (sin `shell=True`).
4. **No se modifican protecciones del sistema**: JARVIS no toca Defender, firewall, UAC ni abre puertos.

## Controles implementados

| Control | Implementación |
|---|---|
| Permisos por herramienta | Riesgo `READ/WRITE/EXECUTE/EXTERNAL/DESTRUCTIVE/ADMIN` + política `auto/allow/ask/deny` (`security/permissions.py`) |
| Confirmaciones | WRITE/EXECUTE preguntan por defecto; **DESTRUCTIVE, ADMIN y EXTERNAL (correos/mensajes/red) siempre** aunque se configure `allow`. Caducan en 10 min |
| Directorios autorizados | `PathGuard`: resolución completa (`..`, symlinks/junctions) y comprobación de pertenencia |
| Bloqueo de credenciales | `.ssh`, `.aws`, `*.pem`, `*.kdbx`, `.env`, `*password*`, `*contraseña*`, Credential Manager, perfiles de navegador, SAM…, incluso dentro de carpetas autorizadas. Los secretos y la config de JARVIS no son legibles por herramientas |
| Memoria | Rechaza guardar contraseñas/tokens |
| Prompt injection | Contenido externo envuelto en `<untrusted_data>` con delimitador aleatorio; detección heurística ES/EN; **taint tracking**: si hay contenido no confiable en el contexto, cualquier acción no‑READ propuesta por el LLM requiere confirmación; reglas en el system prompt |
| Auditoría | Tabla `audit` con **cadena de hashes SHA‑256** (detecta manipulación); argumentos redactados (`redact_secrets`) |
| Secretos | DPAPI (Windows, ámbito usuario). `python -m jarvis secret set <nombre>` (sin eco) |
| Transferencias | `allow_external_transfer=false` por defecto; adaptadores con *egress guard* (solo loopback/LAN/tailnet); LLM externo exige doble opt‑in + clave + redacción |
| Scripts | Solo desde `scripts/authorized/` y con **hash SHA‑256 aprobado** (`python -m jarvis approve-script`); cualquier modificación invalida la aprobación; siempre con confirmación |
| Autenticación API | Token de 256 bits (DPAPI), comparación en tiempo constante, *throttling* de fallos, **lista blanca de Host** (anti DNS‑rebinding), verificación de `Origin` en WebSocket, CSP estricta, `X-Frame-Options: DENY` |
| Remoto | Cambios de seguridad y relajación de permisos **solo desde el propio PC** (peticiones proxied por Tailscale se detectan y se rechazan) |
| Deshabilitar herramientas | UI → Habilidades, o `security.disabled_tools` |
| Emergencia | Botón/atajo/voz («para todo»): cancela tareas, mata procesos hijos, cancela confirmaciones, silencia voz y bloquea acciones hasta «Reanudar» |
| Subidas | Lista blanca de extensiones, 200 MB máx., nombres saneados; descargas solo de `uploads/` y `outputs/` |
| Borrado | `delete_file` mueve a cuarentena (`data/quarantine`), nunca borra definitivamente |

## Riesgos residuales conocidos
- Las heurísticas de inyección no son perfectas; la mitigación real es el *taint tracking* + confirmaciones.
- La temperatura de CPU en Windows requiere LibreHardwareMonitor (opcional, externo).
- Si el usuario aprueba una acción maliciosa, se ejecuta: lee siempre el resumen de la confirmación.
- En Linux (solo desarrollo) los secretos se guardan en fichero 0600 sin cifrar.

## Reportar
Abre un issue privado en el repositorio o revisa `TEST_RESULTS.md` para el estado de validación.
