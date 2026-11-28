<#
.SYNOPSIS  Diagnóstico completo de JARVIS y de los requisitos del sistema.
.EXAMPLE   .\DOCTOR.ps1                 # diagnóstico
           .\DOCTOR.ps1 -RunLocalTests  # además ejecuta las pruebas que requieren este PC (pendientes de validación local)
           .\DOCTOR.ps1 -Fix            # intenta reparar problemas comunes
#>
[CmdletBinding()]
param([switch]$RunLocalTests, [switch]$Fix, [switch]$Json)
$ErrorActionPreference = "Continue"
. (Join-Path $PSScriptRoot "installer\common.ps1")
$report = Join-Path $script:LogDir ("doctor-{0:yyyyMMdd-HHmmss}.txt" -f (Get-Date))
Start-Transcript -Path $report | Out-Null

Write-Step "Sistema"
$hw = Get-HardwareInfo
Write-Info "$($hw.OS) · $($hw.CPU) · $($hw.RamGB) GB RAM · libre $($hw.FreeGB) GB en $($hw.Drive):"
if ($hw.Nvidia) { Write-Ok "GPU $($hw.Nvidia.Name) · driver $($hw.Nvidia.Driver) · $([math]::Round($hw.Nvidia.VramMB/1024,1)) GB · $($hw.Nvidia.TempC) °C" }
else { Write-Fail "Driver NVIDIA no detectado (nvidia-smi)." }
$defender = Get-MpComputerStatus -ErrorAction SilentlyContinue
if ($defender) { if ($defender.RealTimeProtectionEnabled) { Write-Ok "Windows Defender activo" } else { Write-Warn2 "Defender en tiempo real desactivado (JARVIS no lo modifica)" } }
foreach ($t in @("winget", "git", "ollama", "ffmpeg", "tailscale")) { if (Test-Command $t) { Write-Ok "$t" } else { Write-Info "$t no encontrado" } }
if (Test-OllamaUp) { Write-Ok "Ollama responde en 127.0.0.1:11434" } else { Write-Warn2 "Ollama no responde" ; if ($Fix) { if (Start-OllamaIfNeeded) { Write-Ok "Ollama iniciado" } } }
if (Test-JarvisApi) { Write-Ok "API de JARVIS en ejecución (127.0.0.1:8765)" } else { Write-Info "JARVIS no está en ejecución" }
$listen = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
foreach ($l in @($listen)) { if ($l -and $l.LocalAddress -notin @("127.0.0.1", "::1")) { Write-Warn2 "El puerto 8765 escucha en $($l.LocalAddress): revisa bind_host" } }

Write-Step "Entorno Python"
if (-not (Test-Path $script:VenvPython)) {
    Write-Fail "No existe .venv. Ejecuta .\INSTALL.ps1"
    Stop-Transcript | Out-Null; exit 1
}
Add-CudaDllPaths
if ($Fix) { Push-Location $script:RepoRoot; & $script:VenvPython -m pip install -e . --quiet; Pop-Location }
if ($Json) { & $script:VenvPython -m jarvis doctor --json } else { & $script:VenvPython -m jarvis doctor }

if ($RunLocalTests) {
    Write-Step "Pruebas de validación local (Windows + hardware real)"
    & $script:VenvPython -m pip install pytest pytest-asyncio --quiet
    Push-Location $script:RepoRoot
    $env:JARVIS_LOCAL_VALIDATION = "1"
    & $script:VenvPython -m pytest -v -m windows tests/test_windows_local.py
    & $script:VenvPython -m pytest -q tests
    Pop-Location
    Write-Info "Copia el resultado a TEST_RESULTS.md (sección 'Validación local')."
}
Stop-Transcript | Out-Null
Write-Host "Informe guardado en $report"
