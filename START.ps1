<#
.SYNOPSIS  Inicia JARVIS (Ollama + servidor local + ventana/bandeja).
.EXAMPLE   .\START.ps1            # ventana de escritorio + bandeja + atajos
           .\START.ps1 -Browser   # abrir en el navegador en lugar de la ventana
           .\START.ps1 -ServerOnly
#>
[CmdletBinding()]
param([switch]$Browser, [switch]$ServerOnly, [switch]$TrayOnly)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "installer\common.ps1")

if (-not (Test-Path $script:VenvPython)) {
    Write-Fail "JARVIS no está instalado. Ejecuta primero .\INSTALL.ps1"
    exit 1
}
Update-SessionPath
Add-CudaDllPaths
$env:OLLAMA_FLASH_ATTENTION = "1"; $env:OLLAMA_KV_CACHE_TYPE = "q8_0"; $env:OLLAMA_HOST = "127.0.0.1:11434"
if (-not (Start-OllamaIfNeeded)) { Write-Warn2 "Ollama no está disponible: JARVIS funcionará en modo de comandos directos (sin LLM)." }

if (Test-JarvisApi) {
    Write-Ok "JARVIS ya está en ejecución"
    $token = & $script:VenvPython -m jarvis token
    Start-Process "http://127.0.0.1:8765/#token=$token"
    exit 0
}

$log = Join-Path $script:LogDir "jarvis-stdout.log"
if ($ServerOnly -or $Browser) {
    $p = Start-Process -FilePath $script:VenvPython -ArgumentList "-m", "jarvis", "serve" -WorkingDirectory $script:RepoRoot `
        -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError "$log.err" -PassThru
    for ($i = 0; $i -lt 60 -and -not (Test-JarvisApi); $i++) { Start-Sleep -Milliseconds 500 }
    if (-not (Test-JarvisApi)) { Write-Fail "El servidor no arrancó. Revisa $log.err"; exit 1 }
    Write-Ok "Servidor en http://127.0.0.1:8765 (PID $($p.Id))"
    if ($Browser) {
        $token = & $script:VenvPython -m jarvis token
        Start-Process "http://127.0.0.1:8765/#token=$token"
    }
    exit 0
}

$jarvisArgs = @("-m", "jarvis", "desktop")
if ($TrayOnly) { $jarvisArgs += "--no-window" }
$exe = $script:VenvPythonW
if (-not (Test-Path $exe)) { $exe = $script:VenvPython }
Start-Process -FilePath $exe -ArgumentList $jarvisArgs -WorkingDirectory $script:RepoRoot
Write-Ok "JARVIS iniciado (icono en la bandeja del sistema). Atajo: Ctrl+Alt+J · Emergencia: Ctrl+Alt+Shift+S"
