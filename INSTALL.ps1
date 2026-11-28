<#
.SYNOPSIS
  Instalador automatizado de JARVIS para Windows 11 (Alienware Aurora / RTX 5070).

.DESCRIPTION
  1. Detecta hardware, drivers, herramientas y espacio libre.
  2. Instala lo que falte con winget (Python 3.12, Git, Ollama, FFmpeg) - sin privilegios de administrador cuando es posible.
  3. Crea el entorno virtual e instala JARVIS (+ voz, + escritorio, + runtime CUDA para Whisper).
  4. Configura Ollama y descarga SOLO los modelos recomendados tras verificar VRAM y disco.
  5. Descarga voces Piper (es_ES / en_GB) y el modelo de palabra clave "hey jarvis".
  6. Crea accesos directos, ejecuta el diagnóstico y arranca JARVIS.

  No desactiva Defender ni el firewall, no abre puertos y no expone servicios a Internet.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1
  powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1 -SkipModels -NoVoice
#>
[CmdletBinding()]
param(
    [switch]$SkipModels,      # no descargar modelos de Ollama
    [switch]$NoVoice,         # sin dependencias de voz (Whisper/Piper/openWakeWord)
    [switch]$NoDesktop,       # sin ventana/bandeja (solo navegador)
    [switch]$NoShortcuts,
    [switch]$Autostart,       # iniciar JARVIS al iniciar sesión
    [switch]$NoLaunch,
    [switch]$Yes              # no preguntar (modo desatendido)
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "installer\common.ps1")
$logFile = Join-Path $script:LogDir ("install-{0:yyyyMMdd-HHmmss}.log" -f (Get-Date))
Start-Transcript -Path $logFile -Append | Out-Null
$summary = [ordered]@{}

function Confirm-Step([string]$question) {
    if ($Yes) { return $true }
    $a = Read-Host "$question [S/n]"
    return ($a -eq "" -or $a -match "^(s|si|sí|y|yes)$")
}

try {
    Write-Host ""
    Write-Host "  J.A.R.V.I.S. - Instalador para Windows 11" -ForegroundColor Cyan
    Write-Host "  Repositorio: $script:RepoRoot"
    Write-Host "  Datos:       $script:JarvisHome"
    Write-Host "  Registro:    $logFile"

    # ------------------------------------------------------------------ 1. Hardware
    Write-Step "1/9 Detectando hardware"
    $hw = Get-HardwareInfo
    Write-Info "SO:   $($hw.OS)"
    Write-Info "CPU:  $($hw.CPU) ($($hw.Cores) hilos)"
    Write-Info "RAM:  $($hw.RamGB) GB"
    foreach ($g in $hw.GPUs) { Write-Info "GPU:  $($g.Name) (driver WDDM $($g.DriverVersion))" }
    if ($hw.Build -lt 22000) { Write-Warn2 "No parece Windows 11 (build $($hw.Build)). Continuo, pero no está validado." }
    if ($hw.RamGB -lt 15) { Write-Warn2 "Menos de 16 GB de RAM: usa modelos pequeños (qwen3:4b)." }
    $vramGB = 0
    if ($hw.Nvidia) {
        $vramGB = [math]::Round($hw.Nvidia.VramMB / 1024, 1)
        Write-Ok "NVIDIA: $($hw.Nvidia.Name) · $vramGB GB VRAM · driver $($hw.Nvidia.Driver) · $($hw.Nvidia.TempC) °C"
        $drvMajor = [int]($hw.Nvidia.Driver.Split(".")[0])
        if ($hw.Nvidia.Name -match "RTX 50" -and $drvMajor -lt 572) {
            Write-Warn2 "La serie RTX 50 (Blackwell) requiere driver 572+ para CUDA 12.8. Actualiza desde NVIDIA App / GeForce Experience."
        }
        $summary.GPU = "$($hw.Nvidia.Name) $vramGB GB"
    } else {
        Write-Warn2 "nvidia-smi no disponible: no se detectó el driver NVIDIA. La IA funcionará en CPU (lento)."
        Write-Warn2 "Instala el driver más reciente: https://www.nvidia.com/Download/index.aspx"
        $summary.GPU = "NVIDIA no detectada"
    }

    # ------------------------------------------------------------------ 2. Disk
    Write-Step "2/9 Comprobando espacio en disco"
    $needGB = 8
    if (-not $SkipModels) { $needGB += 13 }
    if (-not $NoVoice) { $needGB += 4 }
    Write-Info "Libre en $($hw.Drive): $($hw.FreeGB) GB · necesario aprox.: $needGB GB (+10 GB de margen)"
    if ($hw.FreeGB -lt ($needGB + 10)) {
        Write-Fail "Espacio insuficiente. Libera espacio o usa -SkipModels / -NoVoice."
        throw "Espacio insuficiente"
    }
    Write-Ok "Espacio suficiente"

    # ------------------------------------------------------------------ 3. Tools
    Write-Step "3/9 Detectando herramientas instaladas"
    Update-SessionPath
    $py = Get-PythonLauncher
    if ($py) { Write-Ok "Python: $(Invoke-Py $py @('--version') 2>&1)" } else { Write-Info "Python 3.11-3.13: no encontrado" }
    foreach ($t in @("git", "ollama", "ffmpeg", "winget", "tailscale", "node")) {
        if (Test-Command $t) { Write-Ok "$t encontrado" } else { Write-Info "$t no encontrado" }
    }

    Write-Step "4/9 Instalando dependencias faltantes (winget)"
    if (-not $py) {
        if (Confirm-Step "¿Instalar Python 3.12?") { Install-WingetPackage "Python.Python.3.12" "Python 3.12" | Out-Null; $py = Get-PythonLauncher }
        if (-not $py) { throw "Python 3.12 es obligatorio. Instálalo y vuelve a ejecutar INSTALL.ps1." }
    }
    if (-not (Test-Command "git")) { Install-WingetPackage "Git.Git" "Git" | Out-Null }
    if (-not (Test-Command "ollama")) {
        if (Confirm-Step "¿Instalar Ollama (motor de IA local)?") { Install-WingetPackage "Ollama.Ollama" "Ollama" | Out-Null }
    }
    if (-not (Test-Command "ffmpeg")) { Install-WingetPackage "Gyan.FFmpeg" "FFmpeg" | Out-Null }
    Update-SessionPath

    # ------------------------------------------------------------------ 5. venv
    Write-Step "5/9 Entorno de Python e instalación de JARVIS"
    if (-not (Test-Path $script:VenvPython)) {
        Invoke-Py $py @('-m', 'venv', $script:VenvDir)
        if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el entorno virtual" }
    }
    & $script:VenvPython -m pip install --upgrade pip wheel --quiet
    $extras = @()
    if (-not $NoVoice) { $extras += "voice" }
    if (-not $NoDesktop) { $extras += "desktop" }
    $spec = "."
    if ($extras.Count -gt 0) { $spec = ".[" + ($extras -join ",") + "]" }
    Push-Location $script:RepoRoot
    try { & $script:VenvPython -m pip install -e $spec } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "pip install falló (ver registro)" }
    if (-not $NoVoice -and $hw.Nvidia) {
        Write-Info "Instalando runtime CUDA 12 (cuBLAS + cuDNN 9) para Faster-Whisper en GPU..."
        & $script:VenvPython -m pip install "nvidia-cublas-cu12" "nvidia-cudnn-cu12>=9,<10" --quiet
    }
    Write-Ok "JARVIS instalado en $script:VenvDir"

    # ------------------------------------------------------------------ 6. Ollama
    Write-Step "6/9 Configurando Ollama"
    # Recomendaciones para 12 GB VRAM: flash attention + caché KV en q8 (menos VRAM, misma calidad práctica).
    [Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
    [Environment]::SetEnvironmentVariable("OLLAMA_KV_CACHE_TYPE", "q8_0", "User")
    [Environment]::SetEnvironmentVariable("OLLAMA_HOST", "127.0.0.1:11434", "User")   # solo local
    $env:OLLAMA_FLASH_ATTENTION = "1"; $env:OLLAMA_KV_CACHE_TYPE = "q8_0"; $env:OLLAMA_HOST = "127.0.0.1:11434"
    if (Start-OllamaIfNeeded) {
        Write-Ok "Ollama en ejecución"
        if (-not $SkipModels) {
            & $script:VenvPython -m jarvis pull-models --dry-run
            if (Confirm-Step "¿Descargar los modelos recomendados ahora?") {
                & $script:VenvPython -m jarvis pull-models
                if ($LASTEXITCODE -ne 0) { Write-Warn2 "La descarga de modelos no se completó; reintenta con: .venv\Scripts\python -m jarvis pull-models" }
            }
        }
    } else { Write-Warn2 "Ollama no arrancó. Ejecuta START.ps1 más tarde o revisa DOCTOR.ps1." }

    # ------------------------------------------------------------------ 7. Voice
    Write-Step "7/9 Voz (Whisper, Piper, palabra clave)"
    if ($NoVoice) { Write-Info "Omitido (-NoVoice)" } else {
        $piperDir = Join-Path $script:JarvisHome "models\piper"
        New-Item -ItemType Directory -Force -Path $piperDir | Out-Null
        $voices = @(
            @{ name = "es_ES-davefx-medium"; path = "es/es_ES/davefx/medium" },
            @{ name = "en_GB-alan-medium"; path = "en/en_GB/alan/medium" }
        )
        foreach ($v in $voices) {
            foreach ($ext in @(".onnx", ".onnx.json")) {
                $dest = Join-Path $piperDir ($v.name + $ext)
                if (-not (Test-Path $dest)) {
                    $url = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/$($v.path)/$($v.name)$ext"
                    try { Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing; Write-Ok "Voz $($v.name)$ext" }
                    catch { Write-Warn2 "No se pudo descargar $url" }
                }
            }
        }
        & $script:VenvPython -c "import openwakeword.utils as u; u.download_models(['hey_jarvis']); print('wakeword ok')"
        Add-CudaDllPaths
        Write-Info "Descargando modelo Whisper large-v3-turbo (~1.6 GB)..."
        & $script:VenvPython -c "from faster_whisper import WhisperModel; WhisperModel('large-v3-turbo', device='cpu', compute_type='int8'); print('whisper ok')"
    }

    # ------------------------------------------------------------------ 8. Shortcuts
    Write-Step "8/9 Accesos directos"
    $icon = Join-Path $script:RepoRoot "installer\assets\jarvis.ico"
    $startPs = Join-Path $script:RepoRoot "START.ps1"
    $psArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startPs`""
    if (-not $NoShortcuts) {
        $desktop = [Environment]::GetFolderPath("Desktop")
        $programs = Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs"
        New-Shortcut (Join-Path $desktop "JARVIS.lnk") "powershell.exe" $psArgs $script:RepoRoot $icon "JARVIS - asistente personal"
        New-Shortcut (Join-Path $programs "JARVIS.lnk") "powershell.exe" $psArgs $script:RepoRoot $icon "JARVIS - asistente personal"
        New-Shortcut (Join-Path $programs "JARVIS Doctor.lnk") "powershell.exe" "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$(Join-Path $script:RepoRoot 'DOCTOR.ps1')`"" $script:RepoRoot $icon "Diagnóstico de JARVIS"
        Write-Ok "Escritorio y menú Inicio"
    }
    if ($Autostart) {
        $startup = [Environment]::GetFolderPath("Startup")
        New-Shortcut (Join-Path $startup "JARVIS.lnk") "powershell.exe" $psArgs $script:RepoRoot $icon "JARVIS autostart"
        Write-Ok "Inicio automático al iniciar sesión"
    }

    # ------------------------------------------------------------------ 9. Doctor + launch
    Write-Step "9/9 Diagnóstico"
    & $script:VenvPython -m jarvis token | Out-Null   # genera el token (DPAPI)
    & $script:VenvPython -m jarvis doctor
    $state = [ordered]@{ installed_at = (Get-Date).ToString("s"); repo = $script:RepoRoot; python = $script:VenvPython
        voice = (-not $NoVoice); desktop = (-not $NoDesktop); gpu = $summary.GPU; log = $logFile }
    $state | ConvertTo-Json | Set-Content -Path (Join-Path $script:JarvisHome "install-state.json") -Encoding UTF8
    Write-Host ""
    Write-Host "  Instalación completada." -ForegroundColor Green
    Write-Host "  Inicia JARVIS con el acceso directo o: .\START.ps1"
    Write-Host "  Acceso desde iPhone (opcional): .\SETUP-TAILSCALE.ps1"
    if (-not $NoLaunch) { & (Join-Path $script:RepoRoot "START.ps1") }
}
catch {
    Write-Fail $_.Exception.Message
    Write-Host "  Revisa el registro: $logFile  y ejecuta .\DOCTOR.ps1" -ForegroundColor Yellow
    exit 1
}
finally {
    Stop-Transcript | Out-Null
}
