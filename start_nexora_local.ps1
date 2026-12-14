# NEXORA local launcher (one click)
#
# Starts:
#   1. apps/api  — FastAPI on http://127.0.0.1:8000 (Windows venv or WSL)
#   2. apps/web  — Next.js on http://localhost:3000
#   3. apps/local-agent/nexora_agent.py — paired PC agent + 127.0.0.1:8765 bridge
#
# The bridge is loopback-only and accepts only the production origin and
# http://localhost:3000. Pair the agent once with agent_config.json; secrets
# never appear in this script.
#
# Usage:
#   pwsh -File .\start_nexora_local.ps1
#   pwsh -File .\start_nexora_local.ps1 -NoBrowser

param(
    [switch]$NoBrowser,
    [switch]$SkipAgent
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ApiDir = Join-Path $RepoRoot "apps\api"
$WebDir = Join-Path $RepoRoot "apps\web"
$AgentDir = Join-Path $RepoRoot "apps\local-agent"

function Test-Http([string]$Url, [int]$TimeoutSec = 2) {
    try {
        $response = Invoke-WebRequest -Uri $Url -TimeoutSec $TimeoutSec -UseBasicParsing
        return ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500)
    } catch {
        return $false
    }
}

function Wait-Http([string]$Url, [int]$Seconds, [string]$Label) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Http $Url 2) { return $true }
        Start-Sleep -Milliseconds 700
    }
    Write-Host "  ! $Label did not become ready in ${Seconds}s" -ForegroundColor Yellow
    return $false
}

function Start-Detached([string]$FilePath, [string[]]$Arguments, [string]$WorkingDirectory) {
    $params = @{
        FilePath = $FilePath
        ArgumentList = $Arguments
        WorkingDirectory = $WorkingDirectory
        WindowStyle = "Hidden"
        PassThru = $true
    }
    return Start-Process @params
}

Write-Host ""
Write-Host "NEXORA local stack" -ForegroundColor Cyan
Write-Host "repo: $RepoRoot"
Write-Host ""

# ---- 1. API ---------------------------------------------------------------
$ApiPing = "http://127.0.0.1:8000/api/v1/system/ping"
if (Test-Http $ApiPing 2) {
    Write-Host "[1/3] API already running on :8000" -ForegroundColor Green
} else {
    $WindowsPython = Join-Path $ApiDir ".venv\Scripts\python.exe"
    if (Test-Path $WindowsPython) {
        Write-Host "[1/3] starting API (Windows venv) ..."
        $null = Start-Detached $WindowsPython @(
            "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"
        ) $ApiDir
    } else {
        $wslReady = $false
        try {
            & wsl.exe -d Ubuntu -- true 2>$null
            $wslReady = ($LASTEXITCODE -eq 0)
        } catch {
            $wslReady = $false
        }
        if ($wslReady) {
            $WslRepo = (& wsl.exe wslpath -a $RepoRoot).Trim()
            # Start-Process joins ArgumentList with spaces, so the WSL path
            # (which contains spaces) must carry its own quotes.
            $WslApi = '"{0}/apps/api"' -f $WslRepo
            Write-Host "[1/3] starting API (WSL Ubuntu venv) ..."
            $null = Start-Detached "wsl.exe" @(
                "-d", "Ubuntu",
                "--cd", $WslApi,
                "--", ".venv/bin/python", "-m", "uvicorn",
                "app.main:app", "--host", "127.0.0.1", "--port", "8000"
            ) $RepoRoot
        } else {
            Write-Host "[1/3] ! no Windows venv or WSL distro found; trying PATH python" -ForegroundColor Yellow
            $null = Start-Detached "python" @(
                "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"
            ) $ApiDir
        }
    }
    $null = Wait-Http $ApiPing 45 "API"
}

# ---- 2. Web ---------------------------------------------------------------
$WebUrl = "http://localhost:3000"
if (Test-Http $WebUrl 2) {
    Write-Host "[2/3] Web already running on :3000" -ForegroundColor Green
} else {
    Write-Host "[2/3] starting Web (Next.js) ..."
    $npm = (Get-Command "npm.cmd" -ErrorAction SilentlyContinue).Source
    if (-not $npm) { $npm = "npm" }
    $null = Start-Detached $npm @("run", "dev", "--workspace", "@nexora/web") $RepoRoot
    $null = Wait-Http $WebUrl 75 "Web"
}

# ---- 3. Local agent + bridge ---------------------------------------------
$BridgeHealth = "http://127.0.0.1:8765/health"
$AgentConfig = Join-Path $AgentDir "agent_config.json"
if ($SkipAgent) {
    Write-Host "[3/3] Local agent skipped (-SkipAgent)" -ForegroundColor Yellow
} elseif (Test-Http $BridgeHealth 1) {
    Write-Host "[3/3] Local bridge already live on :8765" -ForegroundColor Green
} elseif (-not (Test-Path $AgentConfig)) {
    Write-Host "[3/3] ! agent_config.json missing; pair the agent first (see apps/local-agent/README.md)" -ForegroundColor Yellow
} else {
    Write-Host "[3/3] starting Local Agent ..."
    $agentPython = (Get-Command "pythonw.exe" -ErrorAction SilentlyContinue).Source
    if (-not $agentPython) {
        $agentPython = (Get-Command "python.exe" -ErrorAction SilentlyContinue).Source
    }
    if (-not $agentPython) {
        Write-Host "  ! Python not found on PATH; cannot start the agent" -ForegroundColor Yellow
    } else {
        $null = Start-Detached $agentPython @(
            "nexora_agent.py", "--config", "agent_config.json", "--log", "agent.log"
        ) $AgentDir
        $null = Wait-Http $BridgeHealth 12 "Local bridge"
    }
}

# ---- summary --------------------------------------------------------------
$apiUp = Test-Http $ApiPing 2
$webUp = Test-Http $WebUrl 2
$bridgeUp = Test-Http $BridgeHealth 1
$bridge = $null
if ($bridgeUp) {
    try { $bridge = Invoke-RestMethod -Uri $BridgeHealth -TimeoutSec 2 } catch { $bridge = $null }
}

Write-Host ""
Write-Host "Status" -ForegroundColor Cyan
Write-Host ("  API    : {0}" -f $(if ($apiUp) { "live  http://127.0.0.1:8000" } else { "down" }))
Write-Host ("  Web    : {0}" -f $(if ($webUp) { "live  http://localhost:3000" } else { "down" }))
if ($SkipAgent) {
    Write-Host "  PC LINK: skipped"
} elseif ($bridgeUp) {
    $tts = if ($bridge.tts) { "local Edge TTS" } else { "cloud TTS fallback" }
    Write-Host ("  PC LINK: live  {0}  ({1})" -f $bridge.device, $tts) -ForegroundColor Green
} else {
    Write-Host "  PC LINK: offline (cloud PC routing stays available)" -ForegroundColor Yellow
}
Write-Host ""
if (-not $apiUp) {
    Write-Host "API hint: start PostgreSQL in WSL (sudo service postgresql start) and check apps/api/.env.local" -ForegroundColor Yellow
}
Write-Host "Jarvis: http://localhost:3000/jarvis"
if ($bridgeUp -and $bridge.tts) {
    Write-Host "Voice: Edge Neural TTS is running on this PC (bn-BD / en-US)."
}
Write-Host ""

if (-not $NoBrowser -and $webUp) {
    Start-Process "http://localhost:3000/jarvis" | Out-Null
}
