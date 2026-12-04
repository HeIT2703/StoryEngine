param(
    [string]$ProjectPath = 'D:\My Job\Youtube\New_2\codex-novel-video\Kenh-A',
    [string]$NovelRoot = 'D:\My Job\Youtube\New_2\codex-novel\Kenh-A',
    [string]$VisualRoot = 'D:\My Job\Youtube\New_2\codex-novel-image\Kenh-A',
    [string]$HomeVolume = 'codex-proxypal-7964d6b385d0-home',
    [string]$SupportPath = 'D:\My Job\Code_Tool\Tool\Source_V3\Phase1\.codex-docker',
    [string]$GeminiRoot = 'D:\Develop\MCP\gemini',
    [int]$WorkerPort = 8781,
    [switch]$Check,
    [Parameter(ValueFromRemainingArguments=$true)][string[]]$CodexArguments
)
$ErrorActionPreference = 'Stop'
$runtimePython = Join-Path $SupportPath 'video-runtime\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $runtimePython)) { throw 'Missing Video runtime. Run Install-VideoRuntime.ps1 in the Docker launcher folder.' }
$workspace = [IO.Path]::GetFullPath($ProjectPath)
[IO.Directory]::CreateDirectory($workspace) > $null
$env:STORYENGINE_FFMPEG = 'D:\Develop\MCP\tts\runtime\bin\ffmpeg.exe'
$env:STORYENGINE_FFPROBE = 'D:\Develop\MCP\tts\runtime\bin\ffprobe.exe'
$env:PYTHONUTF8 = '1'
$tts = 'D:\Develop\MCP\tts\tts-mcp.cmd'
$worker = $null
$ttsOwnedInstance = $null
$geminiOwnedInstance = $null
$geminiCommand = Join-Path $GeminiRoot 'gemini-mcp.cmd'
$geminiCacheRoot = Join-Path $GeminiRoot 'cache'
$geminiPort = 8780
$exitCode = 1
try {
    $statePath = Join-Path $workspace '.storyengine-render\worker.json'
    $workerReady = $false
    if (Test-Path -LiteralPath $statePath) {
        try {
            $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
            $health = Invoke-RestMethod ($state.local_url + '/health') -Headers @{Authorization=('Bearer '+$state.token)} -TimeoutSec 3
            $workerReady = ($health.status -eq 'READY' -and $health.pid -eq $state.pid)
        } catch { $workerReady = $false }
    }
    if (-not $workerReady) {
        $workerArgs = @('-m','storyengine_video.cli','worker','--project',('"'+$workspace+'"'),'--port',[string]$WorkerPort)
        $worker = Start-Process -FilePath $runtimePython -ArgumentList $workerArgs -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $workspace 'render-worker.stdout.log') `
            -RedirectStandardError (Join-Path $workspace 'render-worker.stderr.log')
        $deadline = [DateTime]::UtcNow.AddSeconds(20)
        do {
            Start-Sleep -Milliseconds 300
            if ($worker.HasExited) { throw 'Video worker could not start; inspect render-worker.stderr.log.' }
            if (Test-Path -LiteralPath $statePath) {
                $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
                # Python's Windows venv launcher can own a separate interpreter child.
                $stateProcess = Get-CimInstance Win32_Process -Filter ('ProcessId = ' + [int]$state.pid) -ErrorAction SilentlyContinue
                $belongsToWorker = ($state.pid -eq $worker.Id) -or ($stateProcess -and $stateProcess.ParentProcessId -eq $worker.Id)
                if ($belongsToWorker) {
                    try {
                        $health = Invoke-RestMethod ($state.local_url + '/health') -Headers @{Authorization=('Bearer '+$state.token)} -TimeoutSec 3
                        if ($health.status -eq 'READY' -and $health.pid -eq $state.pid) { $workerReady = $true; break }
                    } catch { $workerReady = $false }
                }
            }
        } while ([DateTime]::UtcNow -lt $deadline)
        if (-not $workerReady) { throw 'Video worker did not become ready.' }
    }
    if (-not $Check) {
        $status = (& $tts status | ConvertFrom-Json)
        if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect VieNeu MCP.' }
        if (-not $status.running) {
            $started = (& $tts start --device cuda | ConvertFrom-Json)
            if ($LASTEXITCODE -ne 0 -or -not $started.ready) { throw 'Cannot start VieNeu MCP on GPU.' }
            $ttsOwnedInstance = $started.instance_id
        }
        try {
            if (-not (Test-Path -LiteralPath $geminiCommand)) { throw 'Gemini MCP launcher is missing.' }
            $geminiStatus = (& $geminiCommand status | ConvertFrom-Json)
            if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Gemini MCP.' }
            if (-not $geminiStatus.running) {
                $geminiStatus = (& $geminiCommand start | ConvertFrom-Json)
                if ($LASTEXITCODE -ne 0 -or -not $geminiStatus.ready) { throw 'Cannot start Gemini MCP.' }
                if (-not $geminiStatus.already_running) {
                    $geminiHealth = Invoke-RestMethod ('http://127.0.0.1:' + $geminiStatus.port + '/health') -TimeoutSec 5
                    $geminiOwnedInstance = $geminiHealth.instance_id
                }
            }
            $geminiPort = [int]$geminiStatus.port
        } catch {
            Write-Warning 'Gemini intro service is unavailable. Main narration can continue; its intro job can resume later.'
        }
    }
    $argsCodex = @('-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $SupportPath 'Start-Codex.ps1'),
                   '-ProjectPath',$workspace,'-HomeVolume',$HomeVolume,'-NovelRoot',$NovelRoot,'-VisualRoot',$VisualRoot)
    if (Test-Path -LiteralPath $geminiCacheRoot -PathType Container) {
        $argsCodex += @('-GeminiCacheRoot',$geminiCacheRoot,'-GeminiPort',[string]$geminiPort)
    }
    if ($Check) { $argsCodex += '-PluginCheck' }
    if ($CodexArguments) { $argsCodex += $CodexArguments }
    & powershell.exe @argsCodex
    $exitCode = $LASTEXITCODE
} finally {
    if ($geminiOwnedInstance) {
        try {
            $geminiHealth = Invoke-RestMethod ('http://127.0.0.1:' + $geminiPort + '/health') -TimeoutSec 5
            if ($geminiHealth.instance_id -eq $geminiOwnedInstance) { & $geminiCommand end }
        } catch { Write-Warning 'Gemini service cleanup was left to its own launcher.' }
    }
    if ($null -ne $worker) {
        if (-not $worker.HasExited) { $worker.Kill(); $worker.WaitForExit() }
        $worker.Dispose()
    }
    if ($ttsOwnedInstance) {
        $current = (& $tts status | ConvertFrom-Json)
        if ($current.instance_id -eq $ttsOwnedInstance) { & $tts end }
    }
}
exit $exitCode
