<#
.SYNOPSIS  Desinstala JARVIS limpiamente.
.DESCRIPTION
  Elimina el entorno virtual, accesos directos, inicio automático y las variables de entorno añadidas.
  Por defecto CONSERVA tus datos (memoria, conversaciones, configuración) en %LOCALAPPDATA%\Jarvis.
  -RemoveData los borra. -RemoveModels elimina además los modelos de Ollama descargados por JARVIS.
  No desinstala Python, Git, Ollama ni FFmpeg (puedes hacerlo con winget si lo deseas).
#>
[CmdletBinding()]
param([switch]$RemoveData, [switch]$RemoveModels, [switch]$Yes)
$ErrorActionPreference = "Continue"
. (Join-Path $PSScriptRoot "installer\common.ps1")

if (-not $Yes) {
    $a = Read-Host "¿Desinstalar JARVIS? [s/N]"
    if ($a -notmatch "^(s|si|sí|y|yes)$") { Write-Info "Cancelado"; exit 0 }
}
Write-Step "Deteniendo JARVIS"
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*-m jarvis*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Write-Step "Accesos directos"
$paths = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "JARVIS.lnk"),
    (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\JARVIS.lnk"),
    (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\JARVIS Doctor.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Startup")) "JARVIS.lnk")
)
foreach ($p in $paths) { if (Test-Path $p) { Remove-Item $p -Force; Write-Ok "Eliminado $p" } }

Write-Step "Modelos"
if ($RemoveModels -and (Test-Command "ollama")) {
    foreach ($m in @("qwen3:8b", "qwen2.5vl:7b", "nomic-embed-text")) { & ollama rm $m 2>$null; Write-Info "ollama rm $m" }
}

Write-Step "Entorno virtual"
if (Test-Path $script:VenvDir) { Remove-Item $script:VenvDir -Recurse -Force; Write-Ok "Eliminado $script:VenvDir" }

Write-Step "Variables de entorno de usuario"
foreach ($v in @("OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE")) { [Environment]::SetEnvironmentVariable($v, $null, "User") }
Write-Ok "Variables de Ollama restablecidas (OLLAMA_HOST se conserva por seguridad: solo local)"

if (Test-Command "tailscale") {
    & tailscale serve status 2>$null | Out-Null
    Write-Info "Si configuraste Tailscale Serve para JARVIS, desactívalo con: tailscale serve --https=443 off"
}

if ($RemoveData) {
    Write-Step "Datos de usuario"
    Remove-Item $script:JarvisHome -Recurse -Force -ErrorAction SilentlyContinue
    Write-Ok "Eliminado $script:JarvisHome"
} else {
    Write-Info "Datos conservados en $script:JarvisHome (usa -RemoveData para borrarlos)."
}
Write-Ok "JARVIS desinstalado. La carpeta del repositorio ($script:RepoRoot) puede borrarse manualmente."
