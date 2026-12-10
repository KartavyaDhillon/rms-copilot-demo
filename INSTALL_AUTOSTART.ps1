# Installs a Windows Task Scheduler task that keeps the RMS Co-pilot server running.
#
#   * Starts the server AT SYSTEM STARTUP - no one needs to log in (no RDP needed).
#   * Re-checks every 2 minutes. If the server is already running it does nothing
#     (START_SERVER.bat refuses to start a second copy); if it crashed, it starts again.
#   * Runs hidden in the background as the user you give (needs that user's Windows
#     password once; Windows stores it for the task).
#
# Run ONCE on the server, in PowerShell opened as Administrator:
#     cd D:\CONSOLE\rms-copilot
#     powershell -ExecutionPolicy Bypass -File .\INSTALL_AUTOSTART.ps1
#     powershell -ExecutionPolicy Bypass -File .\INSTALL_AUTOSTART.ps1 -Remove
#
# Because it runs hidden there is no server window. Use RESTART_SERVER.bat to restart
# after copying new Python files, and logs\server_<date>.log to see start/stop times.

param([switch]$Remove)

$TaskName = "RMS Copilot Server"
$Here     = Split-Path -Parent $MyInvocation.MyCommand.Path
$Bat      = Join-Path $Here "START_SERVER.bat"

if ($Remove) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed task '$TaskName'."
    exit 0
}

if (-not (Test-Path $Bat)) { throw "START_SERVER.bat not found next to this script ($Bat)" }

$User = "$env:USERDOMAIN\$env:USERNAME"
$Cred = Get-Credential -UserName $User -Message "Windows password for the account that runs the console server"
$Pwd  = $Cred.GetNetworkCredential().Password

$Action  = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$Bat`" auto" -WorkingDirectory $Here
$Trigger = New-ScheduledTaskTrigger -AtStartup
$Trigger.Delay = "PT1M"      # give the network a minute after boot
# repeat every 2 minutes, forever (watchdog)
$Trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 2)).Repetition
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
            -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -User $Cred.UserName -Password $Pwd -RunLevel Limited -Force | Out-Null

Write-Host "Installed task '$TaskName' (runs as $($Cred.UserName), at startup, hidden)."
Write-Host "  Checks every 2 min, never starts a second copy."
Write-Host "  Logs: $Here\logs\server_<date>.log"
Write-Host "Starting it now..."
Start-ScheduledTask -TaskName $TaskName
