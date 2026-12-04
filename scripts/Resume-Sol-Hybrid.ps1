param(
    [string]$ProjectPath = 'D:\My Job\Youtube\New_2\codex-novel\Kenh-A',
    [string]$RunId = 'lam-huyen-huyet-sa-20261114-ab-3h-ntt-medium',
    [string]$SupportPath = 'D:\My Job\Code_Tool\Tool\Source_V3\Phase1\.codex-docker',
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
$volume = 'codex-proxypal-7964d6b385d0-home'
$image = 'codex-proxypal-local:0.166.0'
if ($RunId -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Invalid run ID.' }
$workspace = [IO.Path]::GetFullPath($ProjectPath)
$jobRoot = Join-Path $workspace "runs\$RunId"
$jobPath = Join-Path $jobRoot 'job.json'
$routing = Join-Path $SupportPath 'sol-hybrid-routing.json'
$proxyEnv = Join-Path $SupportPath 'proxypal.env'
$protectedKey = Join-Path $SupportPath 'nttcodex-key.dpapi'
foreach ($path in @($jobPath, $routing, $proxyEnv)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing required file: $path" }
}
if (-not $env:NTTCODEX_API_KEY -and -not (Test-Path -LiteralPath $protectedKey)) {
    throw 'The isolated NTT environment key has not been prepared.'
}
$job = Get-Content -LiteralPath $jobPath -Raw | ConvertFrom-Json
if ($job.inputs.novel_project -ne "/workspace/projects/$RunId" -or
    $job.inputs.visual_project -ne "/workspace/illustrations/$RunId") { throw 'Saved job paths differ from this resume target.' }
$profile = Get-Content -LiteralPath $routing -Raw | ConvertFrom-Json
if ($profile.policy -ne 'provider_roles_v1') { throw 'Unsupported routing policy.' }
$seedPath = Join-Path $workspace 'seed.txt'
if ((Get-FileHash -LiteralPath $seedPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $job.inputs.seed_sha256) {
    throw 'The saved seed changed. Resume must use the original source.'
}
$novel = Join-Path $workspace "projects\$RunId"
$scriptHash = (Get-FileHash -LiteralPath (Join-Path $novel 'output\full_novel_audio.txt') -Algorithm SHA256).Hash.ToLowerInvariant()
if ($job.stages.A.status -ne 'completed' -or $scriptHash -ne $job.stages.A.script_sha256) {
    throw 'This resume requires the unchanged completed A script.'
}
$imageInfo = & docker image inspect $image
if ($LASTEXITCODE -ne 0) { throw 'The isolated Docker image is unavailable.' }
$labels = @($imageInfo | ConvertFrom-Json)[0].Config.Labels
if ($labels.'local.novel.version' -ne '4.9.1' -or $labels.'local.manhua.version' -ne '3.14.1') {
    throw 'Install StoryEngine Novel 4.9.1 and Visual 3.14.1 in Docker before resuming.'
}
if ($PrepareOnly) {
    [pscustomobject]@{ ready = $true; production_started = $false; run_id = $RunId;
        workspace = $workspace; home_volume = $volume; routing = $profile.name } | ConvertTo-Json
    exit 0
}
$attemptsPath = Join-Path $jobRoot 'hybrid-resume-attempts.json'
$attempts = @()
if (Test-Path -LiteralPath $attemptsPath) { $attempts = @(Get-Content -LiteralPath $attemptsPath -Raw | ConvertFrom-Json) }
$log = Join-Path $jobRoot 'hybrid-resume.log'
$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ('storyengine-hybrid-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $tempRoot
try {
    $secret = $env:NTTCODEX_API_KEY
    if (-not $secret) {
        $secure = Get-Content -LiteralPath $protectedKey -Raw | ConvertTo-SecureString
        $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $secret = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer) }
    }
    $lines = @(Get-Content -LiteralPath $proxyEnv | Where-Object { $_ -notmatch '^NTTCODEX_API_KEY=' })
    if (-not ($lines | Where-Object { $_ -match '^PROXYPAL_API_KEY=.+$' })) { throw 'ProxyPal environment key is missing.' }
    $lines += "NTTCODEX_API_KEY=$secret"
    $lines += 'STORYENGINE_ROUTING_FILE=/run/storyengine-routing.json'
    $envPath = Join-Path $tempRoot 'providers.env'
    [IO.File]::WriteAllText($envPath, ($lines -join "`n") + "`n", [Text.UTF8Encoding]::new($false))
    $secret = $null
    while ($true) {
        $started = (Get-Date).ToString('o')
        $container = 'storyengine-hybrid-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
        $dockerArgs = @('run', '--rm', '--init', '--name', $container,
            '--cap-drop=ALL', '--security-opt=no-new-privileges:true', '--env-file', $envPath,
            '--mount', "type=bind,source=$workspace,target=/workspace",
            '--mount', "type=volume,source=$volume,target=/home/node/.codex",
            '--mount', "type=bind,source=$routing,target=/run/storyengine-routing.json,readonly",
            '--workdir', '/workspace', $image, '--storyengine-ab',
            '--job-root', "/workspace/runs/$RunId", '--novel-project', "/workspace/projects/$RunId",
            '--visual-project', "/workspace/illustrations/$RunId", '--seed-file', '/workspace/seed.txt',
            '--duration', $job.inputs.duration, '--genres', $job.inputs.genres, '--lang', $job.inputs.language,
            '--visual-plugin', '/opt/novel-marketplace/plugins/story-to-manhua', '--resume')
        if ($job.inputs.visual_plan_only) { $dockerArgs += '--visual-plan-only' }
        if ($null -ne $job.inputs.max_shots) { $dockerArgs += @('--max-shots', [string]$job.inputs.max_shots) }
        Write-Output "Resuming $RunId; attempt $($attempts.Count + 1); $started"
        $previousPreference = $ErrorActionPreference
        try {
            # Windows PowerShell must not turn routine native stderr into a terminating exception.
            $ErrorActionPreference = 'Continue'
            & docker @dockerArgs 2>&1 | Tee-Object -FilePath $log -Append
            $exitCode = $LASTEXITCODE
        } finally { $ErrorActionPreference = $previousPreference }
        $state = Get-Content -LiteralPath $jobPath -Raw | ConvertFrom-Json
        $code = [string]$state.error.details.child_error.code
        $attempts += [pscustomobject]@{ started_at = $started; finished_at = (Get-Date).ToString('o');
            exit_code = $exitCode; phase = $state.phase; stage = $state.error.details.stage; child_error = $code }
        $attempts | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $attemptsPath -Encoding utf8
        if ($exitCode -eq 0 -and $state.phase -eq 'COMPLETED') { break }
        if ($state.phase -eq 'PAUSED' -or $exitCode -eq 130) { throw 'User pause preserved; resume again when requested.' }
        if ($state.error.details.automatic_resume -ne $true -or
            $code -notin @('UPSTREAM_TIMEOUT','UPSTREAM_NETWORK','UPSTREAM_UNAVAILABLE','RATE_LIMIT')) {
            throw "Resume needs a concrete correction: stage=$($state.error.details.stage), code=$code. Checkpoint preserved."
        }
        Write-Output "Provider returned $code. Checkpoint preserved; retrying the unfinished task in 30 seconds."
        Start-Sleep -Seconds 30
        $job = $state
    }
} finally {
    $resolved = [IO.Path]::GetFullPath($tempRoot)
    $allowed = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\storyengine-hybrid-'
    if ($resolved.StartsWith($allowed, [StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $resolved) -match '^storyengine-hybrid-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
