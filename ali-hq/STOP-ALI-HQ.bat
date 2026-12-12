@echo off
REM Stops ONLY the processes recorded by START-ALI-HQ.bat (by PID). Never touches other Python/Claude processes.
setlocal
for %%N in (worker server) do (
  if exist "%USERPROFILE%\.ali-hq\pids\%%N.pid" (
    set /p PID=<"%USERPROFILE%\.ali-hq\pids\%%N.pid"
    call :kill %%N
  ) else echo %%N: no pid file
)
exit /b 0
:kill
powershell -NoProfile -Command "$id=[int](Get-Content '%USERPROFILE%\.ali-hq\pids\%1.pid'); $p=Get-Process -Id $id -ErrorAction SilentlyContinue; if($p -and $p.ProcessName -like 'python*'){Stop-Process -Id $id; Write-Host '%1 stopped'} else {Write-Host '%1 not running'}; Remove-Item '%USERPROFILE%\.ali-hq\pids\%1.pid' -ErrorAction SilentlyContinue"
exit /b 0
