# Installs a Windows Task Scheduler task that keeps the RMS Co-pilot server running.
#
#   * Starts the server when the user LOGS ON (after a restart, crash-reboot, power cut).
#   * Re-checks every 5 minutes. If the server is already running it does nothing
#     (START_SERVER.bat refuses to start a second copy); if it crashed, it starts again.
#   * Runs in the logged-on user's session, so the server window is visible as before.
#
# Run ONCE on the server, in PowerShell opened as Administrator:
#     cd D:\CONSOLE\rms-copilot
#     .\INSTALL_AUTOSTART.ps1            # install / update
#     .\INSTALL_AUTOSTART.ps1 -Remove    # uninstall
#
# NOTE: the server only comes back after a reboot if someone logs in. To make Windows
# log in by itself, enable auto-logon (netplwiz) for the server user - your IT decision.

param([switch]$Remove)

$TaskName = "RMS Copilot Server"
$Here     = Split-Path -Parent $MyInvocation.MyCommand.Path
$Bat      = Join-Path $Here "START_SERVER.bat"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed task '$TaskName'."
    exit 0
}

if (-not (Test-Path $Bat)) { throw "START_SERVER.bat not found next to this script ($Bat)" }

$User    = "$env:USERDOMAIN\$env:USERNAME"
$Action  = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$Bat`" auto" -WorkingDirectory $Here
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
# repeat every 5 minutes, forever (watchdog)
$Rep     = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)).Repetition
$Trigger.Repetition = $Rep
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
            -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Principal $Principal -Force | Out-Null

Write-Host "Installed task '$TaskName' for $User."
Write-Host "  Starts at logon, checks every 5 min, never starts a second copy."
Write-Host "  Logs: $Here\logs\server_<date>.log"
Write-Host "Test: close the server window, wait up to 5 minutes - it should come back."
