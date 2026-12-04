param([string]$SupportPath = $PSScriptRoot, [string]$Python = 'D:\Developer\Python313\python.exe')
$ErrorActionPreference = 'Stop'
$archive = Join-Path $SupportPath 'storyengine-video-0.6.0.zip'
$archiveHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
$package = Join-Path $SupportPath ('video-worker-0.6.0-' + $archiveHash.Substring(0,12))
$runtime = Join-Path $SupportPath 'video-runtime'
if (-not (Test-Path -LiteralPath $archive)) { throw 'Missing StoryEngine Video release archive.' }
Expand-Archive -LiteralPath $archive -DestinationPath $package -Force
if (-not (Test-Path -LiteralPath (Join-Path $runtime 'Scripts\python.exe'))) {
    & $Python -m venv $runtime
    if ($LASTEXITCODE -ne 0) { throw 'Could not prepare Video runtime.' }
}
& (Join-Path $runtime 'Scripts\python.exe') -m pip install --disable-pip-version-check $package
if ($LASTEXITCODE -ne 0) { throw 'Could not install Video worker.' }
& (Join-Path $runtime 'Scripts\python.exe') (Join-Path $package 'scripts\verify_runtime.py')
if ($LASTEXITCODE -ne 0) { throw 'Installed Video worker differs from release source.' }
Write-Host 'StoryEngine Video media runtime installed. AI calls remain inside Docker.'
