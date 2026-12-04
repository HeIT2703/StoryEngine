param([string]$Python = (Join-Path $PSScriptRoot '..\.venv-dev\Scripts\python.exe'))
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Python = [IO.Path]::GetFullPath($Python)
if (-not (Test-Path -LiteralPath $Python)) { throw 'Create .venv-dev and install requirements-dev.txt first.' }
$previousBytecode = $env:PYTHONDONTWRITEBYTECODE
$env:PYTHONDONTWRITEBYTECODE = '1'
try {
    foreach ($module in @('seed-to-novel-engine','story-to-manhua')) {
        Push-Location (Join-Path $root $module)
        try {
            Write-Host "Checking $module"
            & $Python -m ruff check --no-cache src tests
            if ($LASTEXITCODE -ne 0) { throw "Lint failed: $module" }
            & $Python -m pytest -q -p no:cacheprovider tests
            if ($LASTEXITCODE -ne 0) { throw "Tests failed: $module" }
        } finally { Pop-Location }
    }
    & $Python -m ruff check --no-cache storyengine-render/src storyengine-render/scripts
    if ($LASTEXITCODE -ne 0) { throw 'Lint failed: storyengine-render' }
} finally {
    if ($null -eq $previousBytecode) { Remove-Item Env:PYTHONDONTWRITEBYTECODE -ErrorAction SilentlyContinue }
    else { $env:PYTHONDONTWRITEBYTECODE = $previousBytecode }
}
