@echo off
REM Restart the console server that runs as the "RMS Copilot Server" scheduled task.
REM Use after copying new Python files. Run as Administrator is NOT required for the
REM same user that installed the task.
title Restart RMS Co-pilot
REM Needs Administrator rights (to enable the task) - ask Windows for them if missing.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
echo Stopping server...
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName 'RMS Copilot Server' -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='uvicorn.exe'\" | Where-Object { $_.CommandLine -match 'api:app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
timeout /t 5 /nobreak >nul
echo Starting server...
powershell -NoProfile -Command "Enable-ScheduledTask -TaskName 'RMS Copilot Server' | Out-Null; Start-ScheduledTask -TaskName 'RMS Copilot Server'"
echo Done. Check logs\server_^<date^>.log in a few seconds.
pause
