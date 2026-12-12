@echo off
REM Starts ALI HQ control plane (localhost only) and the local worker. Python 3.9+ required, no packages needed.
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python not found in PATH & pause & exit /b 1)
if not exist "%USERPROFILE%\.ali-hq" mkdir "%USERPROFILE%\.ali-hq"
if not exist "%USERPROFILE%\.ali-hq\pids" mkdir "%USERPROFILE%\.ali-hq\pids"
if not exist "%USERPROFILE%\.ali-hq\logs" mkdir "%USERPROFILE%\.ali-hq\logs"
echo Starting ALI HQ control plane on http://127.0.0.1:8765 ...
powershell -NoProfile -Command "$p=Start-Process python -ArgumentList '-m','hq','serve' -WorkingDirectory '%~dp0' -WindowStyle Minimized -PassThru -RedirectStandardError '%USERPROFILE%\.ali-hq\logs\server.err'; $p.Id | Out-File -Encoding ascii '%USERPROFILE%\.ali-hq\pids\server.pid'"
timeout /t 2 >nul
echo Starting local worker ...
powershell -NoProfile -Command "$p=Start-Process python -ArgumentList '-m','hq','worker' -WorkingDirectory '%~dp0' -WindowStyle Minimized -PassThru -RedirectStandardError '%USERPROFILE%\.ali-hq\logs\worker.err'; $p.Id | Out-File -Encoding ascii '%USERPROFILE%\.ali-hq\pids\worker.pid'"
timeout /t 2 >nul
start "" http://127.0.0.1:8765
echo ALI HQ started. Use STOP-ALI-HQ.bat to stop it. DIAGNOSE-ALI-HQ.bat checks health.
