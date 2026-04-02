$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$outLog = Join-Path $projectRoot "shared-search-api.out.log"
$errLog = Join-Path $projectRoot "shared-search-api.err.log"

$candidatePythonPaths = @(
    (Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\python.exe"),
    (Join-Path $env:LOCALAPPDATA "Python\bin\python.exe")
)
$pythonPath = $candidatePythonPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pythonPath) {
    $pythonPath = "python"
}

$existingProcesses = Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue |
    Where-Object { $_.OwningProcess -and $_.OwningProcess -ne 0 } |
    Select-Object -ExpandProperty OwningProcess -Unique

foreach ($processId in $existingProcesses) {
    Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
}
if ($existingProcesses) {
    Start-Sleep -Seconds 1
}

$command = "/c cd /d `"$projectRoot`" && `"$pythonPath`" -m uvicorn question_bank.api:app --host 0.0.0.0 --port 8765 > `"$outLog`" 2> `"$errLog`""
$process = Start-Process -FilePath "cmd.exe" `
    -ArgumentList $command `
    -WindowStyle Hidden `
    -PassThru

Start-Sleep -Seconds 4
Write-Output "PID=$($process.Id)"
Write-Output "URL=http://localhost:8765"
