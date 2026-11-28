# Acceso desde iPhone

JARVIS nunca se expone a Internet. El acceso remoto usa **Tailscale** (VPN WireGuard privada, gratis para uso personal).

1. En el PC: `.\SETUP-TAILSCALE.ps1` → instala Tailscale, inicia sesión, ejecuta
   `tailscale serve --bg --https=443 http://127.0.0.1:8765` (HTTPS válido, solo dentro de tu tailnet)
   y añade `<pc>.<tailnet>.ts.net` a `security.allowed_hosts`.
2. En el iPhone: instala Tailscale (App Store), entra con la misma cuenta.
3. Safari → `https://<pc>.<tailnet>.ts.net/` → introduce el token (PC: Seguridad → «Mostrar datos de emparejamiento»).
4. Compartir → **Añadir a pantalla de inicio** (PWA a pantalla completa).

Funciones móviles: chat, adjuntar archivos/fotos, micrófono del iPhone (el audio se transcribe con Whisper en el PC),
estado del equipo, tareas activas, confirmaciones (aprobar/rechazar), historial, parada de emergencia.

Notificaciones: mientras la PWA está abierta o en segundo plano reciente se muestran avisos (Notification API).
Web Push con la app cerrada está en el roadmap (v0.5).

Seguridad: el token es obligatorio; desde el móvil **no** se pueden cambiar ajustes de seguridad ni relajar permisos.
Revocar: `.\SETUP-TAILSCALE.ps1 -Disable` y/o `python -m jarvis token --rotate`.
Nunca uses `tailscale funnel` (eso sí publicaría en Internet).
