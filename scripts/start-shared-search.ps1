$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$outLog = Join-Path $projectRoot "shared-search-api.out.log"
$errLog = Join-Path $projectRoot "shared-search-api.err.log"
$preferredPython = "C:\Users\周宏伟\AppData\Local\Python\bin\python.exe"
$pythonPath = if (Test-Path $preferredPython) { $preferredPython } else { "python" }

$existing = Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue | Select-Object -First 1
if ($existing -and $existing.OwningProcess -and $existing.OwningProcess -ne 0) {
    Stop-Process -Id $existing.OwningProcess -Force
    Start-Sleep -Seconds 1
}

$process = Start-Process -FilePath $pythonPath `
    -ArgumentList @("shared_search_server.py") `
    -WorkingDirectory $projectRoot `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog `
    -PassThru

Start-Sleep -Seconds 4
Write-Output "PID=$($process.Id)"
Write-Output "URL=http://localhost:8765"
