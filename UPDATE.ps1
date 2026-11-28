<#
.SYNOPSIS  Actualiza JARVIS desde GitHub de forma segura (sin perder datos ni configuración).
#>
[CmdletBinding()]
param([string]$Branch = "", [switch]$SkipTests)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "installer\common.ps1")
Set-Location $script:RepoRoot

Write-Step "Actualizando JARVIS"
if (-not (Test-Command "git")) { Write-Fail "Git no está instalado"; exit 1 }
$dirty = git status --porcelain
if ($dirty) { Write-Warn2 "Hay cambios locales sin guardar:"; $dirty | ForEach-Object { Write-Info $_ }; Write-Warn2 "Se conservarán con 'git stash'."; git stash push -u -m "jarvis-update-$(Get-Date -Format s)" | Out-Null }
$before = git rev-parse HEAD
if (-not $Branch) { $Branch = git rev-parse --abbrev-ref HEAD }
git fetch origin $Branch
git merge --ff-only "origin/$Branch"
if ($LASTEXITCODE -ne 0) { Write-Fail "No se pudo avanzar en modo fast-forward. Resuelve manualmente."; exit 1 }
$after = git rev-parse HEAD
if ($before -eq $after) { Write-Ok "Ya estaba actualizado ($after)" } else { Write-Ok "Actualizado $before -> $after"; git log --oneline "$before..$after" | Select-Object -First 15 }

# Stop running instance before reinstalling packages
if (Test-JarvisApi) {
    Write-Info "Deteniendo JARVIS en ejecución..."
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*-m jarvis*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
$extras = @()
$state = Join-Path $script:JarvisHome "install-state.json"
if (Test-Path $state) { $st = Get-Content $state | ConvertFrom-Json; if ($st.voice) { $extras += "voice" }; if ($st.desktop) { $extras += "desktop" } }
$spec = "."
if ($extras.Count) { $spec = ".[" + ($extras -join ",") + "]" }
& $script:VenvPython -m pip install -e $spec --quiet
if (-not $SkipTests) {
    Write-Step "Pruebas rápidas"
    & $script:VenvPython -m pip install pytest pytest-asyncio --quiet
    & $script:VenvPython -m pytest -q -x tests
    if ($LASTEXITCODE -ne 0) { Write-Warn2 "Algunas pruebas fallaron. Para volver atrás: git reset --hard $before" }
}
& $script:VenvPython -m jarvis doctor
Write-Ok "Actualización completada. Inicia con .\START.ps1"
