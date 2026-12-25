<#
.SYNOPSIS
    Validates and deploys drone_logistics_1 to Steam TF3 staging_area.
#>
$ErrorActionPreference = 'Stop'

$ModName = 'drone_logistics_1'
$SourceDir = Join-Path $PSScriptRoot $ModName
if (-not (Test-Path $SourceDir)) {
    throw "Source mod directory not found: $SourceDir"
}

# Locate Steam path dynamically from registry
$SteamPath = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam' -ErrorAction SilentlyContinue).InstallPath
if (-not $SteamPath) {
    $SteamPath = (Get-ItemProperty -Path 'HKCU:\SOFTWARE\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
}
if (-not $SteamPath) {
    throw "Could not detect Steam installation path from registry."
}

$UserDataRoot = Join-Path $SteamPath 'userdata'
$StagingCandidates = Get-ChildItem -Path $UserDataRoot -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $p = Join-Path $_.FullName '3493540\local\staging_area'
    if (Test-Path $p) { $p }
}
if (-not $StagingCandidates) {
    throw "No TF3 (3493540) staging_area found under $UserDataRoot"
}

$StagingArea = $StagingCandidates | Select-Object -First 1
$TargetDir = Join-Path $StagingArea $ModName

# Validate JSON files
Write-Host "Validating JSON files..."
$JsonFiles = @('mod.json', '_content.json', '_metadata/modinfo.json', 'strings.json')
foreach ($rel in $JsonFiles) {
    $full = Join-Path $SourceDir $rel
    Get-Content -Raw -Encoding UTF8 $full | ConvertFrom-Json | Out-Null
    Write-Host "  [OK] $rel"
}

# Mirror to staging_area
Write-Host "Deploying to: $TargetDir"
if (Test-Path $TargetDir) {
    Remove-Item -Path $TargetDir -Recurse -Force
}
Copy-Item -Path $SourceDir -Destination $TargetDir -Recurse -Force
Write-Host "Deploy complete!"
