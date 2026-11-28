# Shared helpers for JARVIS Windows scripts. Compatible with Windows PowerShell 5.1 and PowerShell 7.
Set-StrictMode -Version 2.0

$script:RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $script:RepoRoot "pyproject.toml"))) { $script:RepoRoot = $PSScriptRoot }
$script:JarvisHome = if ($env:JARVIS_HOME) { $env:JARVIS_HOME } else { Join-Path $env:LOCALAPPDATA "Jarvis" }
$script:VenvDir = Join-Path $script:RepoRoot ".venv"
$script:VenvPython = Join-Path $script:VenvDir "Scripts\python.exe"
$script:VenvPythonW = Join-Path $script:VenvDir "Scripts\pythonw.exe"
$script:LogDir = Join-Path $script:JarvisHome "logs"
New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null

function Write-Step([string]$msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "  [OK]   $msg" -ForegroundColor Green }
function Write-Warn2([string]$msg) { Write-Host "  [WARN] $msg" -ForegroundColor Yellow }
function Write-Fail([string]$msg) { Write-Host "  [FAIL] $msg" -ForegroundColor Red }
function Write-Info([string]$msg) { Write-Host "  [INFO] $msg" -ForegroundColor Gray }

function Test-Command([string]$name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Install-WingetPackage([string]$id, [string]$label, [switch]$Machine) {
    if (-not (Test-Command "winget")) {
        Write-Fail "winget no está disponible. Instala 'App Installer' desde Microsoft Store e intenta de nuevo."
        return $false
    }
    Write-Info "Instalando $label ($id) con winget..."
    $wingetArgs = @("install", "--id", $id, "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity")
    if (-not $Machine) { $wingetArgs += @("--scope", "user") }
    & winget @wingetArgs
    $code = $LASTEXITCODE
    if ($code -ne 0 -and -not $Machine) {
        # Some packages do not offer a user-scope installer; retry with default scope.
        $wingetArgs = $wingetArgs | Where-Object { $_ -ne "--scope" -and $_ -ne "user" }
        & winget @wingetArgs
        $code = $LASTEXITCODE
    }
    Update-SessionPath
    # 0 = ok, -1978335189 = already installed / no upgrade
    if ($code -eq 0 -or $code -eq -1978335189) { Write-Ok "$label instalado"; return $true }
    Write-Warn2 "winget devolvió código $code para $label"
    return $false
}

function Get-PythonLauncher {
    # Returns a command array that runs Python 3.12 (preferred) or 3.11/3.13.
    if (Test-Command "py") {
        foreach ($v in @("3.12", "3.11", "3.13")) {
            & py "-$v" -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) { return @("py", "-$v") }
        }
    }
    if (Test-Command "python") {
        $ver = & python -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($ver -in @("3.11", "3.12", "3.13")) { return @("python") }
    }
    return $null
}

function Invoke-Py([string[]]$launcher, [string[]]$arguments) {
    $exe = $launcher[0]
    $pre = @($launcher | Select-Object -Skip 1)
    & $exe @pre @arguments
}

function Get-HardwareInfo {
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    $ramGB = [math]::Round(($os.TotalVisibleMemorySize * 1KB) / 1GB, 1)
    $gpus = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion)
    $nv = $null
    if (Test-Command "nvidia-smi") {
        $line = & nvidia-smi --query-gpu=name,driver_version,memory.total,temperature.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1
        if ($line) {
            $p = $line.Split(",") | ForEach-Object { $_.Trim() }
            $nv = [pscustomobject]@{ Name = $p[0]; Driver = $p[1]; VramMB = [int]$p[2]; TempC = $p[3] }
        }
    }
    $drive = (Get-Item $script:RepoRoot).PSDrive
    return [pscustomobject]@{
        OS = "$($os.Caption) build $($os.BuildNumber)"; Build = [int]$os.BuildNumber
        CPU = $cpu.Name.Trim(); Cores = $cpu.NumberOfLogicalProcessors; RamGB = $ramGB
        GPUs = $gpus; Nvidia = $nv; FreeGB = [math]::Round($drive.Free / 1GB, 1); Drive = $drive.Name
    }
}

function Add-CudaDllPaths {
    # pip-installed NVIDIA runtime libraries (cuBLAS/cuDNN) used by faster-whisper.
    $nvRoot = Join-Path $script:VenvDir "Lib\site-packages\nvidia"
    if (Test-Path $nvRoot) {
        Get-ChildItem $nvRoot -Directory | ForEach-Object {
            $bin = Join-Path $_.FullName "bin"
            if ((Test-Path $bin) -and ($env:Path -notlike "*$bin*")) { $env:Path = "$bin;$env:Path" }
        }
    }
}

function Test-OllamaUp {
    try { $r = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 3; return [bool]$r.version } catch { return $false }
}

function Start-OllamaIfNeeded {
    if (Test-OllamaUp) { return $true }
    $app = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama app.exe"
    if (Test-Path $app) { Start-Process -FilePath $app -WindowStyle Hidden }
    elseif (Test-Command "ollama") { Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden }
    else { return $false }
    for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Seconds 1; if (Test-OllamaUp) { return $true } }
    return $false
}

function New-Shortcut([string]$path, [string]$target, [string]$arguments, [string]$workdir, [string]$icon, [string]$description) {
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $target
    $lnk.Arguments = $arguments
    $lnk.WorkingDirectory = $workdir
    if ($icon -and (Test-Path $icon)) { $lnk.IconLocation = $icon }
    $lnk.Description = $description
    $lnk.Save()
}

function Test-JarvisApi {
    try { $r = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 2; return $r.status -eq "ok" } catch { return $false }
}
