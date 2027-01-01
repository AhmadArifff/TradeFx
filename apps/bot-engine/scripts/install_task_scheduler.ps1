<#
.SYNOPSIS
  Registers or removes a Windows Task Scheduler job so TradeFX Watchdog starts automatically on logon.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\install_task_scheduler.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\install_task_scheduler.ps1 -Uninstall
#>
param(
    [string]$TaskName = "TradeFX_Bot_Watchdog",
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Removed Scheduled Task: $TaskName"
    exit 0
}

$WatchdogScript = Join-Path $PSScriptRoot "run_watchdog.ps1"
if (-not (Test-Path $WatchdogScript)) {
    Write-Error "Watchdog script missing: $WatchdogScript"
    exit 1
}

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$WatchdogScript`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 365)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "TradeFX MT5 Automated Trading 24/7 Watchdog" `
    -Force | Out-Null

Write-Output "Registered Windows Scheduled Task '$TaskName' -> $WatchdogScript"
Write-Output "To start immediately: Start-ScheduledTask -TaskName '$TaskName'"
Write-Output "To remove later     : powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Uninstall"
