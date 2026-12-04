[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$BProject,
    [Parameter(Mandatory)][string]$CDelivery,
    [Parameter(Mandatory)][string]$Alignment,
    [Parameter(Mandatory)][string]$Project,
    [string]$Logo,
    [string]$Brand,
    [string]$Watermark,
    [string]$Font,
    [string]$EditGuide,
    [ValidateSet('cinematic','restrained')][string]$EditStyle,
    [ValidateRange(6,120)][int]$WatermarkPeriod = 12,
    [Nullable[int]]$SubtitleSize,
    [switch]$NoChapterCards,
    [ValidateSet('off','intro','always')][string]$Avatar = 'off',
    [ValidateSet('auto','nvenc','x264')][string]$Encoder = 'auto',
    [double]$Start = 0,
    [Nullable[double]]$Duration,
    [int]$ChunkSeconds = 60,
    [switch]$SoftOnly,
    [string]$Python = (Join-Path (Split-Path -Parent $PSScriptRoot) '.runtime/render-d/.venv/Scripts/python.exe')
)

$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Missing D runtime at $Python. Read storyengine-render/README.md."
}
$oldPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
try {
    $arguments = @('-X','utf8','-m','storyengine_render.cli',
        '--b-project',$BProject,'--c-delivery',$CDelivery,
        '--alignment',$Alignment,'--project',$Project,'--avatar',$Avatar,
        '--encoder',$Encoder,'--chunk-seconds',[string]$ChunkSeconds,
        '--watermark-period',[string]$WatermarkPeriod,
        '--start',$Start.ToString([cultureinfo]::InvariantCulture))
    if ($null -ne $Duration) { $arguments += @('--duration', $Duration.ToString([cultureinfo]::InvariantCulture)) }
    if ($Logo) { $arguments += @('--logo',$Logo) }
    if ($Brand) { $arguments += @('--brand',$Brand) }
    if ($Watermark) { $arguments += @('--watermark',$Watermark) }
    if ($Font) { $arguments += @('--font',$Font) }
    if ($EditGuide) { $arguments += @('--edit-guide',$EditGuide) }
    if ($EditStyle) { $arguments += @('--edit-style',$EditStyle) }
    if ($null -ne $SubtitleSize) { $arguments += @('--subtitle-size',[string]$SubtitleSize) }
    if ($NoChapterCards) { $arguments += '--no-chapter-cards' }
    if ($SoftOnly) { $arguments += '--soft-only' }
    & $Python @arguments
    if ($LASTEXITCODE) { throw "StoryEngine D exited with code $LASTEXITCODE" }
} finally {
    $env:PYTHONPATH = $oldPythonPath
}
