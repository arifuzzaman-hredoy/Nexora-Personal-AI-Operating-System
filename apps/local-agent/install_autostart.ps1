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

function Resolve-AgentLauncher {
    # Prefer the standalone PyInstaller executable when it has been built
    # (next to this script, the agent dist folder, or the repo dist/windows
    # copy); fall back to pythonw running the script.
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
    $candidates = @(
        (Join-Path $PSScriptRoot "nexora-agent.exe"),
        (Join-Path $PSScriptRoot "dist\nexora-agent.exe"),
        (Join-Path $repoRoot "dist\windows\nexora-agent.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            return @{
                Kind    = "exe"
                Target  = $candidate
                Args    = "--config `"$configPath`" --log `"$logPath`""
                Display = $candidate
            }
        }
    }
    $pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if (-not $pythonw) { $pythonw = (Get-Command python.exe -ErrorAction SilentlyContinue).Source }
    return @{
        Kind    = "pythonw"
        Target  = $pythonw
        Args    = "`"$agentScript`" --config `"$configPath`" --log `"$logPath`""
        Display = "$pythonw nexora_agent.py"
    }
}

function Show-Status {
    $exists = Test-Path $shortcutPath
    Write-Output "autostart: $(if ($exists) { 'ENABLED' } else { 'DISABLED' })"
    Write-Output "shortcut:   $shortcutPath"
    Write-Output "agent:      $agentScript"
    Write-Output "config:     $configPath $(if (Test-Path $configPath) { '(present)' } else { '(MISSING - pair the agent first)' })"
    Write-Output "log:        $logPath"
    $launcher = Resolve-AgentLauncher
    Write-Output "launcher:   $($launcher.Kind) -> $($launcher.Display)"
    Write-Output "note:       the exe/pythonw runs with no console; output is appended to the log above."
    $running = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe' OR Name = 'nexora-agent.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*nexora_agent.py*" -or $_.Name -eq "nexora-agent.exe" }
    Write-Output "running:    $(if ($running) { 'YES (' + @($running).Count + ' process)' } else { 'no' })"
}

if ($Enable) {
    if (-not (Test-Path $agentScript)) { throw "Agent script not found: $agentScript" }
    if (-not (Test-Path $configPath)) {
        throw "agent_config.json is missing. Pair the agent in NEXORA web first (see README)."
    }
    $launcher = Resolve-AgentLauncher
    if (-not $launcher.Target) { throw "No nexora-agent.exe or pythonw.exe found. Build the exe (build_exe.ps1) or install Python for Windows first." }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    # Visible, inspectable command line: nexora-agent.exe --config ... --log ...
    # (or pythonw nexora_agent.py --config ... --log ... as the fallback).
    $shortcut.TargetPath = $launcher.Target
    $shortcut.Arguments = $launcher.Args
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Description = "NEXORA Windows Local Agent (visible in Task Manager; disable with -Disable)"
    $shortcut.Save()
    Write-Output "Autostart ENABLED for the current user (launcher: $($launcher.Kind))."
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
