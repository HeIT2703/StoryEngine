# Launchers resolve the current local release from the same repository.
function Get-StoryEnginePluginRelease {
    param([Parameter(Mandatory)][ValidateSet('A','B')][string]$Stage)
    $repoRoot = Split-Path -Parent $PSScriptRoot
    $pluginName = if ($Stage -eq 'A') { 'seed-to-novel-engine' } else { 'story-to-manhua' }
    $source = Join-Path $repoRoot $pluginName
    $manifest = Get-Content -LiteralPath (Join-Path $source 'plugin.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $codexManifest = Get-Content -LiteralPath (Join-Path $source '.codex-plugin/plugin.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $releaseVersion = [string]$manifest.version
    if ($manifest.name -ne $pluginName -or $codexManifest.name -ne $manifest.name -or
        $releaseVersion -notmatch '^\d+\.\d+\.\d+$' -or $releaseVersion -ne $codexManifest.version) {
        throw "The source and Codex manifests for Plugin $Stage disagree."
    }
    $archiveName = "$pluginName-$releaseVersion.zip"
    $archivePath = Join-Path $repoRoot "dist/$archiveName"
    if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath "$archivePath.sha256" -PathType Leaf)) {
        throw "Plugin $Stage $releaseVersion is the current source version and its release package is missing."
    }
    $digest = ((Get-Content -LiteralPath "$archivePath.sha256" -Raw -Encoding UTF8).Trim() -split '\s+')[0].ToLowerInvariant()
    if ($digest -notmatch '^[a-f0-9]{64}$' -or
        (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash -ne $digest) {
        throw "The Plugin $Stage $releaseVersion release package failed checksum verification."
    }
    [pscustomobject]@{Version=$releaseVersion; ArchiveName=$archiveName; ArchivePath=$archivePath; Sha256=$digest}
}

function Get-StoryEngineNovelRelease { Get-StoryEnginePluginRelease -Stage A }

function Get-StoryEngineVisualRelease {
    $release = Get-StoryEnginePluginRelease -Stage B
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($release.ArchivePath)
    try {
        $entry = $zip.GetEntry('RELEASE-FILES.json')
        if ($null -eq $entry) { throw 'The Plugin B ZIP has no release manifest.' }
        $stream = $entry.Open()
        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $manifestDigest = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()
        } finally {
            $sha.Dispose()
            $stream.Dispose()
        }
    } finally { $zip.Dispose() }
    $release | Add-Member -NotePropertyName ManifestSha256 -NotePropertyValue $manifestDigest -PassThru
}

function Assert-StoryEngineVisualImage($Image, $Release) {
    # The verified archive manifest also works with earlier images that have no B hash label.
    $verify = @'
import hashlib
import json
import sys
from pathlib import Path
from story_manhua import __version__

expected_version, expected_manifest = sys.argv[1:]
root = Path("/opt/novel-marketplace/plugins/story-to-manhua")
raw = (root / "RELEASE-FILES.json").read_bytes()
if hashlib.sha256(raw).hexdigest() != expected_manifest or __version__ != expected_version:
    raise SystemExit("Plugin B image does not match the current release")
for name, digest in json.loads(raw).items():
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Plugin B release file differs from the archive: {name}")
'@
    $verify | & docker run --rm -i --network none --user node --entrypoint /opt/novel-venv/bin/python $Image -B - $Release.Version $Release.ManifestSha256
    if ($LASTEXITCODE -ne 0) { throw "Codex Docker failed the Plugin B $($Release.Version) release check." }
}

function Assert-StoryEngineNovelImage($Image, $Release) {
    $imageDetails = & docker image inspect $Image --format '{{json .}}'
    if ($LASTEXITCODE -ne 0) { throw "Cannot inspect the Codex Docker image: $Image" }
    $info = $imageDetails | ConvertFrom-Json
    $releaseLabels = $info.Config.Labels
    $versionLabel = if ($releaseLabels) { $releaseLabels.PSObject.Properties['local.novel.version'] }
    $hashLabel = if ($releaseLabels) { $releaseLabels.PSObject.Properties['local.novel.release-sha256'] }
    if ($null -eq $versionLabel -or $null -eq $hashLabel -or
        $versionLabel.Value -ne $Release.Version -or $hashLabel.Value -ne $Release.Sha256) {
        throw "Codex Docker does not match the current Plugin A release ($($Release.Version), SHA-256 $($Release.Sha256))."
    }
    [pscustomobject]@{Id=$info.Id; Labels=$releaseLabels}
}
