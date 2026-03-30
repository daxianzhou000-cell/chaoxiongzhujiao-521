param(
    [Parameter(Position = 0)]
    [int]$Count = 20
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

Write-Host ""
Write-Host "最近的 Git 历史版本：" -ForegroundColor Cyan
Write-Host ""
git log --oneline -n $Count
Write-Host ""
Write-Host "按任意键关闭窗口..." -ForegroundColor DarkGray
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
