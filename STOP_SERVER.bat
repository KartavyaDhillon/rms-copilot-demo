@echo off
REM Stops the console server INSTANTLY and keeps it stopped (disables the auto-start
REM watchdog so it does not come back in 2 minutes).
REM To start it again: run RESTART_SERVER.bat (it re-enables the task).
title Stop RMS Co-pilot
REM Needs Administrator rights (to disable the task) - ask Windows for them if missing.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
powershell -NoProfile -Command "Disable-ScheduledTask -TaskName 'RMS Copilot Server' | Out-Null; Stop-ScheduledTask -TaskName 'RMS Copilot Server' -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='uvicorn.exe'\" | Where-Object { $_.CommandLine -match 'api:app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
timeout /t 2 /nobreak >nul
powershell -NoProfile -Command "$up = [bool](Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue); $st = (Get-ScheduledTask -TaskName 'RMS Copilot Server' -ErrorAction SilentlyContinue).State; if ($up) { Write-Host 'Server is STILL RUNNING on port 8000.' -ForegroundColor Red } elseif ($st -eq 'Disabled') { Write-Host 'Server STOPPED and auto-start DISABLED. Run RESTART_SERVER.bat to start it again.' -ForegroundColor Green } else { Write-Host ('Server stopped BUT the task is still ' + $st + ' - it WILL COME BACK in 2 minutes. Run this file as Administrator (right-click, Run as administrator).') -ForegroundColor Red }"
pause
