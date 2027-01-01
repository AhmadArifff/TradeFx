<#
.SYNOPSIS
  TradeFX 24/7 Windows Watchdog Runner (Zero-Cost Forward Testing & Live Operations).
.DESCRIPTION
  1. Ensures MetaTrader 5 (terminal64.exe) is running before starting the bot.
  2. Launches `tradefx run` inside the local Python 3.12 venv.
  3. Automatically restarts with exponential backoff (5s -> 10s -> 20s -> max 60s) on unexpected crashes.
  4. Writes daily rotated logs into apps/bot-engine/logs/watchdog-YYYY-MM-DD.log.
#>
param(
    [string]$Mt5Exe = "C:\Program Files\MetaTrader 5\terminal64.exe",
    [int]$MaxBackoffSeconds = 60,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Continue"
$BotDir = Split-Path -Parent $PSScriptRoot
$VenvExe = Join-Path $BotDir ".venv\Scripts\tradefx.exe"
$LogDir = Join-Path $BotDir "logs"

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

function Write-WatchdogLog {
    param([string]$Message)
    $stamp = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    $logFile = Join-Path $LogDir ("watchdog-" + (Get-Date).ToString("yyyy-MM-dd") + ".log")
    $line = "[$stamp] $Message"
    Write-Output $line
    Add-Content -Path $logFile -Value $line -Encoding UTF8
}

function Ensure-Mt5Running {
    $proc = Get-Process -Name "terminal64" -ErrorAction SilentlyContinue
    if (-not $proc) {
        if (Test-Path $Mt5Exe) {
            Write-WatchdogLog "MT5 terminal64.exe not running. Starting $Mt5Exe ..."
            Start-Process -FilePath $Mt5Exe
            Start-Sleep -Seconds 8
        } else {
            Write-WatchdogLog "WARN: MT5 executable not found at $Mt5Exe"
        }
    }
}

if (-not (Test-Path $VenvExe)) {
    Write-WatchdogLog "ERROR: $VenvExe not found. Run uv venv + pip install first."
    exit 1
}

if ($CheckOnly) {
    Write-WatchdogLog "WATCHDOG SELF-CHECK OK | BotDir=$BotDir | VenvExe=$VenvExe | Mt5Exists=$(Test-Path $Mt5Exe)"
    exit 0
}

Set-Location $BotDir
$backoff = 5
Write-WatchdogLog "Starting TradeFX 24/7 Watchdog in $BotDir"

while ($true) {
    Ensure-Mt5Running
    $startTime = Get-Date
    Write-WatchdogLog "Launching tradefx run ..."

    & $VenvExe run 2>&1 | ForEach-Object {
        $logFile = Join-Path $LogDir ("watchdog-" + (Get-Date).ToString("yyyy-MM-dd") + ".log")
        $line = "$_"
        Write-Output $line
        Add-Content -Path $logFile -Value $line -Encoding UTF8
    }
    $exitCode = $LASTEXITCODE
    $uptimeSec = [int]((Get-Date) - $startTime).TotalSeconds

    if ($uptimeSec -ge 300) {
        # Reset backoff if the worker ran stably for at least 5 minutes
        $backoff = 5
    }

    Write-WatchdogLog "Worker exited (code=$exitCode, uptime=${uptimeSec}s). Restarting in ${backoff}s..."
    Start-Sleep -Seconds $backoff
    $backoff = [Math]::Min($backoff * 2, $MaxBackoffSeconds)
}
