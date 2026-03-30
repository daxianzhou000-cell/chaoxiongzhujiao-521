$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$outLog = Join-Path $projectRoot "shared-search-api.out.log"
$errLog = Join-Path $projectRoot "shared-search-api.err.log"
$preferredPython = "C:\Users\周宏伟\AppData\Local\Python\bin\python.exe"
$pythonPath = if (Test-Path $preferredPython) { $preferredPython } else { "python" }

$existingProcesses = Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue |
    Where-Object { $_.OwningProcess -and $_.OwningProcess -ne 0 } |
    Select-Object -ExpandProperty OwningProcess -Unique

foreach ($processId in $existingProcesses) {
    Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
}
if ($existingProcesses) {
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
