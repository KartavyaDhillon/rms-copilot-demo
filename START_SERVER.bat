@echo off
title RMS Co-pilot Server
REM Go to the folder this .bat lives in - NOT a hardcoded path. This is what
REM lets the same file work on the dev machine (D:\CLAUDE\rms-copilot) and the
REM server (D:\CONSOLE\rms-copilot) without editing it per machine.
REM
REM   START_SERVER.bat         normal start (double-click). Window stays open at the end.
REM   START_SERVER.bat auto    used by the Windows auto-start task (INSTALL_AUTOSTART.ps1).
REM                            Exits silently at the end so the task can start it again.
REM
REM SAFE TO RUN ANY TIME: if the server is already listening on port 8000 this does
REM NOT start a second copy - it just says so and exits.
cd /d "%~dp0"

set "PORT=8000"
set "MODE=%~1"
set "LOGDIR=%~dp0logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%" 2>nul
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set "TODAY=%%i"
set "LOG=%LOGDIR%\server_%TODAY%.log"
REM Full terminal output (requests, errors, tracebacks) when running hidden via the auto-start task.
set "OUT=%LOGDIR%\server_output_%TODAY%.txt"
REM keep 14 days of output files
forfiles /p "%LOGDIR%" /m server_output_*.txt /d -14 /c "cmd /c del @path" >nul 2>&1

REM ---- already running? (exit code 5 = something is listening on the port) ----
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { exit 5 } else { exit 0 }"
if "%errorlevel%"=="5" (
  echo RMS Co-pilot is ALREADY RUNNING on port %PORT% - not starting a second copy.
  if /i not "%MODE%"=="auto" (
    echo [%date% %time%] start skipped - already running ^(manual^)>>"%LOG%"
    pause
  )
  exit /b 0
)

call .venv\Scripts\activate.bat 2>nul || echo (no venv, using system python)
REM Printed text (emoji in log lines) must not crash when the output goes to a file instead of a console window.
REM Only the print/stdout encoding - NOT PYTHONUTF8, which would also change how scripts open files.
set "PYTHONIOENCODING=utf-8"
echo [%date% %time%] SERVER START  mode=%MODE% user=%USERNAME% host=%COMPUTERNAME%>>"%LOG%"
echo Starting RMS Co-pilot  [AUTO-RELOAD OFF]
echo The server does NOT restart on file changes - this keeps live runs (downloads,
echo captcha/token waits, long pipelines) from being killed mid-way when a file is saved.
echo To pick up code changes, stop with Ctrl+C and start this again.

set "HAS_CERT="
if exist certs\cert.pem if exist certs\key.pem set "HAS_CERT=1"

if defined HAS_CERT (
  echo Dashboard: https://localhost:8000  [HTTPS - self-signed cert found in certs\]
  echo First visit from each browser: click through the one-time "not trusted" warning.
  echo To go back to plain HTTP, delete the certs folder and restart this.
  if /i "%MODE%"=="auto" (
    uvicorn api:app --host 0.0.0.0 --port %PORT% --ssl-keyfile certs\key.pem --ssl-certfile certs\cert.pem >>"%OUT%" 2>&1
  ) else (
    uvicorn api:app --host 0.0.0.0 --port %PORT% --ssl-keyfile certs\key.pem --ssl-certfile certs\cert.pem
  )
) else (
  echo Dashboard: http://localhost:8000  [PLAIN HTTP - not encrypted]
  echo To switch to HTTPS ^(recommended if others access this over the LAN^),
  echo run:  python generate_ssl_cert.py    then start this again.
  if /i "%MODE%"=="auto" (
    uvicorn api:app --host 0.0.0.0 --port %PORT% >>"%OUT%" 2>&1
  ) else (
    uvicorn api:app --host 0.0.0.0 --port %PORT%
  )
)
set "RC=%errorlevel%"
echo [%date% %time%] SERVER STOPPED  exit code=%RC%  ^(0 = normal stop / Ctrl+C, anything else = crashed^)>>"%LOG%"
if /i not "%MODE%"=="auto" pause
