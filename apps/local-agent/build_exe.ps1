# Build the standalone NEXORA Local Agent executable with PyInstaller.
#
#   pwsh -File .\build_exe.ps1                  # nexora-agent.exe + Tauri sidecar copy
#   pwsh -File .\build_exe.ps1 -SkipTauriSidecar
#   pwsh -File .\build_exe.ps1 -SkipDepsInstall # reuse already-installed deps
#
# Output (built artifacts are gitignored; nothing secret is embedded):
#   apps/local-agent/dist/nexora-agent.exe       (--onefile --noconsole)
#   dist/windows/nexora-agent.exe                (repo-root convenience copy)
#   apps/desktop-tauri/src-tauri/binaries/nexora-agent-<target-triple>.exe
#                                                (Tauri externalBin sidecar)
#
# The executable still reads its paired agent_config.json from the folder it
# runs in (pass --config to override). No tokens are baked into the binary.

param(
    [switch]$SkipTauriSidecar,
    [switch]$SkipDepsInstall
)

$ErrorActionPreference = "Stop"
$agentDir = $PSScriptRoot
$repoRoot = (Resolve-Path (Join-Path $agentDir "..\..")).Path

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = "py" }

function Test-PythonModule([string]$Name) {
    & $python -c "import $Name" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

if (-not $SkipDepsInstall) {
    $missing = @()
    foreach ($module in @("PyInstaller", "edge_tts", "websocket")) {
        if (-not (Test-PythonModule $module)) { $missing += $module }
    }
    if ($missing.Count -gt 0) {
        Write-Host "Installing build/agent deps ($($missing -join ', ')) ..."
        & $python -m pip install --user pyinstaller edge-tts websocket-client
        if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
    }
}

$distDir = Join-Path $agentDir "dist"
$workDir = Join-Path $agentDir "build"
Write-Host "Building nexora-agent.exe (PyInstaller --onefile --noconsole) ..."
& $python -m PyInstaller `
    --onefile `
    --noconsole `
    --clean `
    --noconfirm `
    --name nexora-agent `
    --distpath $distDir `
    --workpath $workDir `
    --specpath $agentDir `
    --hidden-import edge_tts `
    --hidden-import websocket `
    (Join-Path $agentDir "nexora_agent.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

$agentExe = Join-Path $distDir "nexora-agent.exe"
if (-not (Test-Path $agentExe)) { throw "Expected output missing: $agentExe" }

$windowsDir = Join-Path $repoRoot "dist\windows"
New-Item -ItemType Directory -Force $windowsDir | Out-Null
Copy-Item $agentExe (Join-Path $windowsDir "nexora-agent.exe") -Force
Write-Host "agent exe: $agentExe"
Write-Host "copy:      $(Join-Path $windowsDir 'nexora-agent.exe')"

if (-not $SkipTauriSidecar) {
    $triple = "x86_64-pc-windows-msvc"
    try {
        $hostLine = (& rustc -vV 2>$null | Select-String "^host:").Line
        if ($hostLine) { $triple = $hostLine.Split(":")[1].Trim() }
    } catch { }
    $binDir = Join-Path $repoRoot "apps\desktop-tauri\src-tauri\binaries"
    New-Item -ItemType Directory -Force $binDir | Out-Null
    $sidecar = Join-Path $binDir "nexora-agent-$triple.exe"
    Copy-Item $agentExe $sidecar -Force
    Write-Host "sidecar:   $sidecar"
}

Write-Host "Done. Pair/update agent_config.json next to the exe (see README), then:"
Write-Host "  .\install_autostart.ps1 -Enable"
