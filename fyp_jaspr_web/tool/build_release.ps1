<#
.SYNOPSIS
Builds the existing Jaspr release using a URI-safe temporary directory.

.DESCRIPTION
dart2js multi-root compilation fails when its scratch path contains '#'.
Some Windows execution hosts supply TEMP paths containing '#!sandbox'.
Keep this workaround local to the build process; do not change SDKs or
dependencies, user environment settings, or report components.
#>
[CmdletBinding()]
param([switch]$Clean)

$ErrorActionPreference = 'Stop'
$webRoot = Split-Path -Parent $PSScriptRoot
$buildTemp = Join-Path $env:LOCALAPPDATA 'Temp\sitewise-release-build'
if ($buildTemp.Contains('#')) {
    throw "The build temporary path contains '#'; choose a local temporary path without URI fragments."
}
New-Item -ItemType Directory -Path $buildTemp -Force | Out-Null
$previousTemp = $env:TEMP
$previousTmp = $env:TMP
Push-Location $webRoot
try {
    $env:TEMP = $buildTemp
    $env:TMP = $buildTemp
    # Use -Clean once when recovering a previously cached compiler failure.
    if ($Clean) {
        & dart run build_runner clean
        if ($LASTEXITCODE -ne 0) {
            throw "Build cleanup failed with exit code $LASTEXITCODE."
        }
    }
    & dart run build_runner build --release --output web:build/jaspr
    if ($LASTEXITCODE -ne 0) {
        throw "Jaspr release build failed with exit code $LASTEXITCODE."
    }
} finally {
    $env:TEMP = $previousTemp
    $env:TMP = $previousTmp
    Pop-Location
}
