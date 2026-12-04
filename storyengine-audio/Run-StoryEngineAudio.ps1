[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Workspace,
    [Parameter(Mandatory)][string]$AOutput,
    [Parameter(Mandatory)][string]$Project,
    [string]$BProject,
    [string]$RemixFrom,
    [ValidateSet('short', 'sentence')][string]$Chunking = 'short',
    [string[]]$Protect = @(),
    [string]$Launcher = 'D:\My Job\Code_Tool\Tool\Source_V3\Phase1\.codex-docker',
    [string]$TtsHome = 'D:\Develop\MCP\tts',
    [string]$MediumPython = 'D:\Develop\MCP\image\.venv-anime\Scripts\python.exe',
    [string]$MediumRuntime = (Join-Path (Split-Path -Parent $PSScriptRoot) '.runtime\audio-gpu-benchmark')
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $TtsHome '.venv\Scripts\python.exe'
$packageSource = Join-Path $PSScriptRoot 'src'
$ttsLauncher = Join-Path $TtsHome 'tts-mcp.cmd'
foreach ($dependency in @($python, $packageSource, $ttsLauncher, $MediumPython, $MediumRuntime)) {
    if (-not (Test-Path -LiteralPath $dependency)) {
        throw "Missing StoryEngine Audio dependency: $dependency"
    }
}
$oldPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = $packageSource
try {
    $engineArgs = @(
        '-X', 'utf8', '-m', 'storyengine_audio.production',
        '--workspace', $Workspace, '--a-output', $AOutput, '--project', $Project,
        '--launcher', $Launcher, '--tts-launcher', $ttsLauncher,
        '--medium-python', $MediumPython, '--medium-runtime', $MediumRuntime,
        '--chunking', $Chunking
    )
    if ($BProject) { $engineArgs += @('--b-project', $BProject) }
    if ($RemixFrom) { $engineArgs += @('--remix-from', $RemixFrom) }
    foreach ($term in $Protect) { $engineArgs += @('--protect', $term) }
    & $python @engineArgs
    $engineExit = $LASTEXITCODE
    if ($engineExit -ne 0) { throw "StoryEngine Audio exited with code $engineExit" }
}
finally {
    $env:PYTHONPATH = $oldPythonPath
}
