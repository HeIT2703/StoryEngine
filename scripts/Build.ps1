param([string]$Python = (Join-Path $PSScriptRoot '..\.venv-dev\Scripts\python.exe'))
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Python = [IO.Path]::GetFullPath($Python)
if (-not (Test-Path -LiteralPath $Python)) { throw 'Create .venv-dev and install requirements-dev.txt first.' }
foreach ($module in @('seed-to-novel-engine','story-to-manhua','storyengine-render')) {
    & $Python (Join-Path $root "$module\scripts\build_release.py") --output (Join-Path $root 'dist')
    if ($LASTEXITCODE -ne 0) { throw "Build failed: $module" }
}
