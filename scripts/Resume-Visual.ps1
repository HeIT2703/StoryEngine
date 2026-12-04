param(
    [string]$Workspace = 'D:\My Job\Youtube\New_2\codex-novel\Kenh-A',
    [Parameter(Mandatory=$true)][string]$VisualProject,
    [string]$Support = 'D:\My Job\Code_Tool\Tool\Source_V3\Phase1\.codex-docker',
    [string]$StoryEngineRoot = 'D:\Develop\skill-plugin\codex-novel\StoryEngine',
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
$image = 'codex-proxypal-local:0.166.0'
$volume = 'codex-proxypal-7964d6b385d0-home'
$workspaceRoot = [IO.Path]::GetFullPath($Workspace).TrimEnd('\')
if ($VisualProject -notmatch '^illustrations/[a-zA-Z0-9_-]+$') { throw 'Expected a project directly under workspace/illustrations.' }
$visualRoot = [IO.Path]::GetFullPath((Join-Path $workspaceRoot $VisualProject))
if (-not $visualRoot.StartsWith($workspaceRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Project is outside workspace.' }
$routingPath = Join-Path $Support 'sol-hybrid-routing.json'
$envPath = Join-Path $Support 'proxypal.env'
$protectedKey = Join-Path $Support 'nttcodex-key.dpapi'
foreach ($path in @((Join-Path $visualRoot 'project.json'),(Join-Path $visualRoot 'state.json'),$routingPath,$envPath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing required resume input: $path" }
}
$config = (Get-Content -LiteralPath (Join-Path $visualRoot 'project.json') -Raw -Encoding UTF8 | ConvertFrom-Json).data
$state = (Get-Content -LiteralPath (Join-Path $visualRoot 'state.json') -Raw -Encoding UTF8 | ConvertFrom-Json).data
$profile = $state.text_model_profile_override
if (-not $profile) { $profile = $config.text_model_profile }
if (-not $profile) { $profile = 'inherit' }
$routing = Get-Content -LiteralPath $routingPath -Raw | ConvertFrom-Json
$routeName = [string]$routing.plugins.B.default
$route = $routing.routes.$routeName
if ($routing.policy -ne 'provider_roles_v1' -or $route.provider_id -ne 'nttcodex' -or
    $route.model -ne 'gpt-6.1-sol' -or $route.effort -ne 'medium' -or
    @($routing.plugins.B.roles.PSObject.Properties | Where-Object Value -ne $routeName).Count) {
    throw 'B must use the approved NTT Sol/medium route for every role.'
}
. (Join-Path $StoryEngineRoot 'scripts/StoryEngineNovelRelease.ps1')
$visualRelease = Get-StoryEngineVisualRelease
$imageId = & docker image inspect $image --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'The isolated Docker image is unavailable.' }
Assert-StoryEngineVisualImage $imageId $visualRelease
$container = 'storyengine-visual-' + (Split-Path -Leaf $visualRoot)
$running = @(& docker ps --filter "label=storyengine.visual.project=$VisualProject" --format '{{.Names}}')
if ($running.Count) { throw 'The target B project is already running; refusing a duplicate launch.' }
if ($PrepareOnly) {
    @{ready=$true;production_started=$false;project=$visualRoot;plugin=$visualRelease.Version;visual_release_sha256=$visualRelease.Sha256;provider='nttcodex';
      text_model_profile=$profile;provider_default_model=$route.model;provider_default_effort=$route.effort;
      entrypoint='illustrate.py supervise';home_volume=$volume} | ConvertTo-Json
    exit 0
}
$previous = [Environment]::GetEnvironmentVariable('NTTCODEX_API_KEY','Process')
try {
    if (-not $previous) {
        $secure = Get-Content -LiteralPath $protectedKey -Raw | ConvertTo-SecureString
        $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $secret = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer) }
        [Environment]::SetEnvironmentVariable('NTTCODEX_API_KEY',$secret,'Process')
        $secret = $null
    }
    $logRoot = Join-Path $workspaceRoot ('runs/visual-resume-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $logRoot
    $usagePath = Join-Path $visualRoot 'output/usage_report.json'
    if (Test-Path -LiteralPath $usagePath) { Copy-Item -LiteralPath $usagePath -Destination (Join-Path $logRoot 'usage-before.json') }
    Copy-Item -LiteralPath $routingPath -Destination (Join-Path $logRoot 'routing.json')
    $started = Get-Date
    $previousPreference = $ErrorActionPreference
    try {
      $ErrorActionPreference = 'Continue'
      & docker run --rm --init --user node --name $container --label "storyengine.visual.project=$VisualProject" `
        --cap-drop=ALL --security-opt=no-new-privileges:true --env-file $envPath --env NTTCODEX_API_KEY `
        --env STORYENGINE_ROUTING_FILE=/run/storyengine-routing.json `
        --mount "type=bind,source=$workspaceRoot,target=/workspace" `
        --mount "type=volume,source=$volume,target=/home/node/.codex" `
        --mount "type=bind,source=$routingPath,target=/run/storyengine-routing.json,readonly" `
        --workdir /workspace --entrypoint /opt/novel-venv/bin/python $imageId `
        /opt/novel-marketplace/plugins/story-to-manhua/scripts/illustrate.py supervise `
        --project "/workspace/$VisualProject" --resume-paused 2>&1 |
        Tee-Object -FilePath (Join-Path $logRoot 'plugin-b.log')
      $resultCode = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previousPreference }
    @{started_at=$started.ToString('o');finished_at=(Get-Date).ToString('o');exit_code=$resultCode;
      wall_seconds=((Get-Date)-$started).TotalSeconds;project=$VisualProject;plugin=$visualRelease.Version;visual_release_sha256=$visualRelease.Sha256;
      provider='nttcodex';text_model_profile=$profile;provider_default_model=$route.model;provider_default_effort=$route.effort} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logRoot 'attempt.json') -Encoding utf8
    if ($resultCode -ne 0) { throw "B stopped with exit code $resultCode; checkpoint and log: $logRoot" }
} finally {
    [Environment]::SetEnvironmentVariable('NTTCODEX_API_KEY',$previous,'Process')
}
