$AppArgs = $args
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYGAME_HIDE_SUPPORT_PROMPT = '1'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
Set-Location -LiteralPath $PSScriptRoot
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($version in @('-3.12', '-3.11')) {
            try {
                $candidate = & py $version -c 'import sys; print(sys.executable)' 2>$null
                if ($LASTEXITCODE -eq 0) { $candidates += $candidate }
            } catch { }
        }
    }
    $candidates += (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
    $command = Get-Command python -ErrorAction SilentlyContinue
    if ($command) { $candidates += $command.Source }
    $selectedPython = $null
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            & $candidate -c 'import sys; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $selectedPython = $candidate; break }
        }
    }
    if (-not $selectedPython) { throw 'Python 3.11 or 3.12 is required. Install a supported version, then run again.' }
    & $selectedPython -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}
$ErrorActionPreference = 'Continue'
& $venvPython -c 'import pygame; assert pygame.version.vernum == (2,6,1)' 2>$null
$pygameStatus = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($pygameStatus -ne 0) {
    & $venvPython -m pip install --no-index --find-links vendor -r requirements.txt --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) {
        & $venvPython -m pip install -r requirements.txt --index-url https://pypi.org/simple --disable-pip-version-check --timeout 20 --retries 1
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. See requirements.txt.' }
    }
}
& $venvPython main.py @AppArgs
exit $LASTEXITCODE
