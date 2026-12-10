# Checks that Python 3.8+ is available for nx.py and installs it when it isn't (Windows).
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1          check, install if missing
#        powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Check   only check (exit 1 when missing)
# Also installs tzdata (time zones for `nx event`). Prints the command to run nx with.

param([switch]$Check)
$ErrorActionPreference = 'Continue'
$nx = Join-Path $PSScriptRoot 'nx.py'

function Test-Python([string[]]$cmd) {
    # The "python" alias Windows ships opens the Microsoft Store instead of running: it fails this test.
    try {
        $exe = $cmd[0]
        $rest = @($cmd | Select-Object -Skip 1)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
        & $exe @rest -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Find-Python {
    foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
        if (Test-Python $c) { return , $c }
    }
    return $null
}

function Update-Path {
    # A fresh install isn't on this session's PATH yet: reload it from the registry.
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machine;$user"
}

function Show-Ready($py) {
    & $py[0] @($py | Select-Object -Skip 1) -m pip install --user --quiet tzdata 2>$null | Out-Null
    $version = & $py[0] @($py | Select-Object -Skip 1) --version 2>&1
    Write-Host "Python OK: $version"
    Write-Host "Run nx with: $($py -join ' ') `"$nx`""
}

$py = Find-Python
if ($py) { Show-Ready $py; exit 0 }

Write-Host 'Python 3.8+ was not found.'
if ($Check) { exit 1 }

if (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host 'Installing with winget: Python.Python.3.12 (for this user, no admin needed)'
    winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
    Update-Path
    $py = Find-Python
    if ($py) { Show-Ready $py; exit 0 }
    Write-Host 'Installed, but this terminal does not see it yet: open a new terminal and run this script again.'
    exit 1
}

Write-Host 'winget is not available. Install Python 3 from https://www.python.org/downloads/windows/'
Write-Host '(check "Add python.exe to PATH" in the installer), then run this script again.'
exit 1
