<#
.SYNOPSIS  Acceso privado y seguro desde el iPhone mediante Tailscale (opcional).
.DESCRIPTION
  - Instala Tailscale (winget) si falta y pide iniciar sesión (cuenta gratuita).
  - Publica JARVIS SOLO dentro de tu tailnet con HTTPS ("tailscale serve"), sin abrir puertos
    en el router ni en el firewall y sin exponer nada a Internet (NO usa "funnel").
  - Añade el nombre *.ts.net a la lista de hosts permitidos de JARVIS.
  - El acceso sigue exigiendo el token de JARVIS.
#>
[CmdletBinding()]
param([switch]$Disable)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "installer\common.ps1")

if (-not (Test-Command "tailscale")) {
    Install-WingetPackage "Tailscale.Tailscale" "Tailscale" -Machine | Out-Null
    Update-SessionPath
    if (-not (Test-Command "tailscale")) { $ts = "C:\Program Files\Tailscale\tailscale.exe"; if (Test-Path $ts) { Set-Alias tailscale $ts } else { Write-Fail "Tailscale no disponible"; exit 1 } }
}
if ($Disable) {
    & tailscale serve --https=443 off
    Write-Ok "JARVIS ya no se publica en la tailnet."
    exit 0
}
$status = & tailscale status --json | ConvertFrom-Json
if ($status.BackendState -ne "Running") {
    Write-Info "Inicia sesión en Tailscale (se abrirá el navegador)..."
    & tailscale up
    $status = & tailscale status --json | ConvertFrom-Json
}
$dns = $status.Self.DNSName.TrimEnd(".")
if (-not $dns) { Write-Fail "No se obtuvo el nombre MagicDNS. Activa MagicDNS y HTTPS en el panel de Tailscale."; exit 1 }
Write-Ok "Equipo en la tailnet: $dns"

# Allow the tailnet host name in JARVIS (Host-header allow-list) - security settings are local-only.
$py = @"
from jarvis.config import load_settings, save_settings
s = load_settings()
if '$dns' not in s.security.allowed_hosts:
    s.security.allowed_hosts.append('$dns')
save_settings(s)
print('allowed_hosts =', s.security.allowed_hosts)
"@
& $script:VenvPython -c $py

Write-Info "Publicando https://$dns -> http://127.0.0.1:8765 (solo dentro de tu tailnet)"
& tailscale serve --bg --https=443 http://127.0.0.1:8765
if ($LASTEXITCODE -ne 0) { Write-Fail "tailscale serve falló. Activa 'HTTPS Certificates' en https://login.tailscale.com/admin/dns"; exit 1 }
$token = & $script:VenvPython -m jarvis token
Write-Host ""
Write-Host "  En el iPhone: instala Tailscale (App Store), inicia sesión con la misma cuenta y abre:" -ForegroundColor Cyan
Write-Host "     https://$dns/" -ForegroundColor Cyan
Write-Host "  Introduce el token cuando se pida (o ábrelo una vez con  https://$dns/#token=<token> )."
Write-Host "  Token: $token" -ForegroundColor Yellow
Write-Host "  Safari -> Compartir -> 'Añadir a pantalla de inicio' para usarlo como app con notificaciones."
Write-Host "  Para revocar: .\SETUP-TAILSCALE.ps1 -Disable   y   python -m jarvis token --rotate"
Write-Warn2 "Reinicia JARVIS (.\START.ps1) para aplicar el nuevo host permitido."
