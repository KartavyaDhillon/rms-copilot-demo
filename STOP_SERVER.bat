@echo off
REM Stops the console server INSTANTLY and keeps it stopped (disables the auto-start
REM watchdog so it does not come back in 2 minutes).
REM To start it again: run RESTART_SERVER.bat (it re-enables the task).
title Stop RMS Co-pilot
powershell -NoProfile -Command "Disable-ScheduledTask -TaskName 'RMS Copilot Server' | Out-Null; Stop-ScheduledTask -TaskName 'RMS Copilot Server' -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='uvicorn.exe'\" | Where-Object { $_.CommandLine -match 'api:app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
timeout /t 2 /nobreak >nul
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { Write-Host 'Still listening on 8000 - check Task Manager.' } else { Write-Host 'Server STOPPED. Auto-start is disabled until you run RESTART_SERVER.bat.' }"
pause
