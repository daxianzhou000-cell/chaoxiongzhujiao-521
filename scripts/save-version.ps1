$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

param(
    [Parameter(Position = 0)]
    [string]$Message
)

if (-not $Message -or [string]::IsNullOrWhiteSpace($Message)) {
    $Message = "checkpoint " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
}

$status = git status --short
if (-not $status) {
    Write-Output "没有可提交的改动。"
    exit 0
}

git add .
git commit -m $Message
Write-Output "已保存版本：$Message"
