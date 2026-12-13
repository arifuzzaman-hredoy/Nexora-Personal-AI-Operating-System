# NEXORA Local Agent autostart (owner-controlled, visible, reversible).
#
#   .\install_autostart.ps1 -Status     # show current state (default behaviour)
#   .\install_autostart.ps1 -Enable     # start with Windows (current user only)
#   .\install_autostart.ps1 -Disable    # remove it
#
# It creates/removes a normal shortcut in the user's Startup folder that runs the
# agent with pythonw (no console window) and writes the agent log to
# %LOCALAPPDATA%\NEXORA\agent.log. No admin rights, no registry persistence, no
# hidden service: delete the shortcut (or run -Disable) and nothing remains.

param(
    [switch]$Enable,
    [switch]$Disable,
    [switch]$Status
)

$ErrorActionPreference = "Stop"
$agentScript = Join-Path $PSScriptRoot "nexora_agent.py"
$configPath = Join-Path $PSScriptRoot "agent_config.json"
$startupDir = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupDir "NEXORA Local Agent.lnk"
$logPath = Join-Path $env:LOCALAPPDATA "NEXORA\agent.log"

function Show-Status {
    $exists = Test-Path $shortcutPath
    Write-Output "autostart: $(if ($exists) { 'ENABLED' } else { 'DISABLED' })"
    Write-Output "shortcut:   $shortcutPath"
    Write-Output "agent:      $agentScript"
    Write-Output "config:     $configPath $(if (Test-Path $configPath) { '(present)' } else { '(MISSING - pair the agent first)' })"
    Write-Output "log:        $logPath"
    Write-Output "note:       pythonw has no console; output is appended to the log above."
    $running = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*nexora_agent.py*" }
    Write-Output "running:    $(if ($running) { 'YES (' + @($running).Count + ' process)' } else { 'no' })"
}

if ($Enable) {
    if (-not (Test-Path $agentScript)) { throw "Agent script not found: $agentScript" }
    if (-not (Test-Path $configPath)) {
        throw "agent_config.json is missing. Pair the agent in NEXORA web first (see README)."
    }
    $pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if (-not $pythonw) { throw "pythonw.exe not found in PATH. Install Python for Windows first." }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    # Visible, inspectable command line: pythonw agent --config ... --log ...
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "`"$agentScript`" --config `"$configPath`" --log `"$logPath`""
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Description = "NEXORA Windows Local Agent (visible in Task Manager; disable with -Disable)"
    $shortcut.Save()
    Write-Output "Autostart ENABLED for the current user."
    Show-Status
    exit 0
}

if ($Disable) {
    if (Test-Path $shortcutPath) { Remove-Item $shortcutPath -Force }
    Write-Output "Autostart DISABLED (shortcut removed). A running agent keeps running until stopped."
    Show-Status
    exit 0
}

Show-Status
