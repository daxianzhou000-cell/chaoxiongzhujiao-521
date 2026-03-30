param(
    [Parameter(Mandatory = $true)]
    [string]$RootPath,

    [int]$Limit = 0,

    [switch]$Overwrite
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $RootPath)) {
    throw "Root path not found: $RootPath"
}

$root = (Resolve-Path -LiteralPath $RootPath).Path
$docFiles = Get-ChildItem -LiteralPath $root -Recurse -File |
    Where-Object { $_.Extension -ieq ".doc" } |
    Sort-Object FullName

if ($Limit -gt 0) {
    $docFiles = $docFiles | Select-Object -First $Limit
}

if (-not $docFiles) {
    Write-Output "No .doc files found under $root"
    exit 0
}

$word = $null
$converted = 0
$skipped = 0
$failed = 0

try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0

    foreach ($file in $docFiles) {
        $targetPath = [System.IO.Path]::ChangeExtension($file.FullName, ".docx")
        if ((-not $Overwrite) -and (Test-Path -LiteralPath $targetPath)) {
            $skipped++
            Write-Output "[SKIP] $targetPath"
            continue
        }

        $doc = $null
        try {
            $doc = $word.Documents.Open($file.FullName, $false, $true)
            $doc.SaveAs([ref]$targetPath, [ref]16)
            $converted++
            Write-Output "[OK] $targetPath"
        } catch {
            $failed++
            Write-Output "[FAIL] $($file.FullName) :: $($_.Exception.Message)"
        } finally {
            if ($doc -ne $null) {
                $doc.Close()
            }
        }
    }
}
finally {
    if ($word -ne $null) {
        $word.Quit()
    }
}

Write-Output "Converted=$converted Skipped=$skipped Failed=$failed"
