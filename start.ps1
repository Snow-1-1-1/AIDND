param([ValidateRange(1,65535)][int]$Port = 8766, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$latestSource = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.py' -File |
    Where-Object { $_.Name -notmatch '^(test_|bench_|audit_|report_|book_audit)' } |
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
    py -3.11 -m venv .venv
    if ($LASTEXITCODE) { throw '请安装 Python 3.11 后重新启动。' }
}
if (!(Get-Command pdftotext -ErrorAction SilentlyContinue)) { throw '读取本地规则书需要 Poppler 的 pdftotext。' }
& $runtime -c "import importlib.util as u,sys;sys.exit(0 if all(u.find_spec(x) for x in ('fastapi','uvicorn','pymupdf')) else 1)"
if ($LASTEXITCODE) {
    & $runtime -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw '依赖安装失败，请检查 Python 的网络连接。' }
}
Write-Host "正在读取本地资料，跑团桌地址为 $url"
& $runtime -X utf8 -c "import library;library.prepare()"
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

