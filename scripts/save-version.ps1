param(
    [Parameter(Position = 0)]
    [string]$Message
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

if (-not $Message -or [string]::IsNullOrWhiteSpace($Message)) {
    $Message = "checkpoint " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
}

$status = git status --short
if (-not $status) {
    Write-Output "No changes to commit."
    exit 0
}

git add .
git commit -m $Message
Write-Output "Saved version: $Message"
