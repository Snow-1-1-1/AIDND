param([ValidateRange(1,65535)][int]$Port = 8766, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtimeFiles = @(Get-Item -LiteralPath "$PSScriptRoot/app.py")
foreach ($package in 'books','llm','engine','adventures','storage','view','builder','dm') {
    $runtimeFiles += Get-ChildItem -LiteralPath "$PSScriptRoot/$package" -Recurse -Filter '*.py' -File
}
$latestSource = $runtimeFiles |
    Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
$latestMs = ([DateTimeOffset]$latestSource.LastWriteTimeUtc).ToUnixTimeMilliseconds()
$ports = if ($PSBoundParameters.ContainsKey('Port')) { @($Port) } else { 8766..8799 }
$listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
$openPort = $null
foreach ($candidate in $ports) {
    $candidateUrl = "http://127.0.0.1:$candidate"
    if ($candidate -notin $listeners.Port) {
        if ($null -eq $openPort) { $openPort = $candidate }
        continue
    }
    try { $version = Invoke-RestMethod "$candidateUrl/api/version" -TimeoutSec 2 } catch { continue }
    if ($version.app -eq 'aidm' -and $version.code_mtime_ms -ge $latestMs) {
        if (!$NoBrowser) { Start-Process $candidateUrl }
        Write-Host "跑团桌已运行在 $candidateUrl"
        exit 0
    }
}
if ($null -eq $openPort) { throw '本机指定端口正在使用。可用 start.ps1 -Port 端口号选择其他端口。' }
$Port = $openPort
$url = "http://127.0.0.1:$Port"
$runtime = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path $runtime)) {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $candidates += (& py -0p 2>$null | ForEach-Object {
            if ($_ -match '([A-Za-z]:\\.+?python(?:3(?:\.\d+)?)?\.exe)\s*$') { $Matches[1] }
        })
    }
    $candidates += @(Get-Command python,python3 -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object Source -NotLike '*\WindowsApps\*' | Select-Object -ExpandProperty Source)
    $chosen = $null
    foreach ($candidate in $candidates) {
        & $candidate -c "import sys;sys.exit(sys.version_info < (3,11))"
        if ($LASTEXITCODE -eq 0) { $chosen = $candidate; break }
    }
    if (!$chosen) { throw '请安装 Python 3.11 或更新版本。' }
    & $chosen -m venv .venv
    if ($LASTEXITCODE) { throw '创建 Python 虚拟环境失败。' }
}
& $runtime -c "import sys;sys.exit(sys.version_info < (3,11))"
if ($LASTEXITCODE) { throw '项目虚拟环境需要 Python 3.11 或更新版本，请重新创建 .venv。' }
$hasBundles = (Test-Path (Join-Path $PSScriptRoot 'books\data\phb.book.json.gz')) -and (Test-Path (Join-Path $PSScriptRoot 'books\data\dmg.book.json.gz'))
if (!$hasBundles) {
    $extractors = @(Get-Command pdftotext -All -CommandType Application -ErrorAction SilentlyContinue)
    $poppler = $null
    foreach ($extractor in $extractors) {
        $helpText = & $runtime -c "import subprocess,sys;r=subprocess.run([sys.argv[1],'-h'],capture_output=True);print((r.stdout+r.stderr).decode(errors='replace'))" $extractor.Source
        if ($helpText -match '^\s*-bbox\s') { $poppler = $extractor.Source; break }
    }
    if (!$poppler) { throw '请安装支持 -bbox 的 Poppler，并将 bin 目录加入 PATH。' }
    $env:Path = (Split-Path -Parent $poppler) + ';' + $env:Path
}
$importCheck = if ($hasBundles) { "import fastapi,pydantic,uvicorn,app;assert int(pydantic.__version__.split('.')[0])==2" } else { "import fastapi,pydantic,uvicorn,pymupdf,app;assert int(pydantic.__version__.split('.')[0])==2" }
& $runtime -c $importCheck
if ($LASTEXITCODE) {
    & $runtime -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw '依赖安装失败，请检查 Python 的网络连接。' }
}
Write-Host "正在读取本地资料，跑团桌地址为 $url"
& $runtime -X utf8 -c "from books import library;library.prepare()"
if ($LASTEXITCODE) { throw '资料未能建立索引，请检查上面的提示。' }
if (!$NoBrowser) {
    $job = Start-Job -ArgumentList $url -ScriptBlock {
        param($address)
        for ($i = 0; $i -lt 60; $i++) {
            try {
                $game = Invoke-RestMethod "$address/api/game" -TimeoutSec 2
                if ($game.id -eq 'local') { Start-Process $address; break }
            } catch { Start-Sleep -Milliseconds 500 }
        }
    }
}
& $runtime -m uvicorn app:app --host 127.0.0.1 --port $Port

