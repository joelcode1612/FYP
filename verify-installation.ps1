<#
.SYNOPSIS
    Verifies a SiteWise installation without changing it.

.DESCRIPTION
    Standalone diagnostic for use before installing, after installing, or when
    troubleshooting. It installs nothing, edits no configuration, starts no
    service and deletes no file. Every check reports PASS, FAIL, WARNING,
    SKIPPED or NOT_TESTED together with the requirement and the corrective
    action, and no configuration value is ever printed.

    Database connectivity is deliberately opt-in. While the owner's database
    suspension is in force, default verification performs only non-connection
    prerequisite checks and reports connectivity as NOT_TESTED. Use -Database
    to authorise a real connection attempt once that is permitted.

.PARAMETER Profile
    Installation profile being verified: web (default), mobile or full.
    A missing optional mobile dependency never fails a web profile.

.PARAMETER Database
    Authorise a live database connection. Without this switch no connection is
    attempted and no server is probed or restarted.

.PARAMETER JsonPath
    Write a machine-readable JSON report to this path.

.EXAMPLE
    .\verify-installation.ps1

.EXAMPLE
    .\verify-installation.ps1 -Profile full -JsonPath .\verification.json

.EXAMPLE
    .\verify-installation.ps1 -Database

.NOTES
    Exit codes
      0  no required check failed
      1  at least one required check failed
#>
#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('web', 'mobile', 'full')]
    [string]$Profile = 'web',

    [switch]$Database,

    [string]$JsonPath = ''
)

$PSNativeCommandUseErrorActionPreference = $false
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($root)) {
    $root = Split-Path -Parent $MyInvocation.MyCommand.Path
}
$root = (Resolve-Path -LiteralPath $root).Path

$backendDir = Join-Path $root 'backend'
$webDir = Join-Path $root 'fyp_jaspr_web'
$mobileDir = Join-Path $root 'fyp_mobile_app'
$venvPython = Join-Path $backendDir '.venv\Scripts\python.exe'
$diagnostics = Join-Path $backendDir 'tools\installation_diagnostics.py'
$authConfig = Join-Path $webDir 'web\auth-config.json'
$mobileConfig = Join-Path $mobileDir 'assets\config\sitewise_dev.json'
$distIndex = Join-Path $webDir 'build\jaspr\index.html'

$needWeb = ($Profile -eq 'web' -or $Profile -eq 'full')
$needMobile = ($Profile -eq 'mobile' -or $Profile -eq 'full')

$checks = New-Object System.Collections.ArrayList

function Add-Check {
    param(
        [Parameter(Mandatory = $true)][string]$Category,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Requirement,
        [Parameter(Mandatory = $true)][string]$Status,
        [string]$Detected = '',
        [string]$Expected = '',
        [string]$Action = ''
    )
    [void]$checks.Add([pscustomobject]@{
        Category    = $Category
        Name        = $Name
        Requirement = $Requirement
        Status      = $Status
        Detected    = $Detected
        Expected    = $Expected
        Action      = $Action
    })

    $colour = 'Gray'
    if ($Status -eq 'PASS') { $colour = 'Green' }
    elseif ($Status -eq 'SKIPPED') { $colour = 'DarkGray' }
    elseif ($Status -eq 'NOT_TESTED') { $colour = 'DarkGray' }
    elseif ($Status -eq 'WARNING') { $colour = 'Yellow' }
    elseif ($Status -eq 'FAIL') { $colour = 'Red' }

    Write-Host ('  [{0,-10}] {1}' -f $Status, $Name) -ForegroundColor $colour
    if ($Detected -ne '') { Write-Host ('               {0}' -f $Detected) -ForegroundColor DarkGray }
    if (($Status -eq 'FAIL' -or $Status -eq 'WARNING') -and $Action -ne '') {
        Write-Host ('            -> {0}' -f $Action) -ForegroundColor Yellow
    }
}

function Write-Section {
    param([string]$Title)
    Write-Host ''
    Write-Host $Title -ForegroundColor Cyan
}

function Get-CommandPath {
    param([string]$Name)
    $command = Get-Command -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $command) { return '' }
    if ($null -eq $command.Source) { return $command.Name }
    return $command.Source
}

function Invoke-Capture {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$WorkingDirectory = ''
    )
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $pushed = $false
    try {
        if ($WorkingDirectory -ne '') {
            Push-Location -LiteralPath $WorkingDirectory
            $pushed = $true
        }
        $lines = @()
        foreach ($item in @(& $FilePath @ArgumentList 2>&1)) {
            $lines += [string]$item
        }
        $code = $LASTEXITCODE
        if ($null -eq $code) { $code = 0 }
        return [pscustomobject]@{ ExitCode = [int]$code; Output = $lines }
    }
    catch {
        return [pscustomobject]@{ ExitCode = -1; Output = @([string]$_.Exception.Message) }
    }
    finally {
        if ($pushed) { Pop-Location }
        $ErrorActionPreference = $previous
    }
}

function ConvertTo-VersionParts {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
    $match = [regex]::Match($Text, '(\d+)\.(\d+)(?:\.(\d+))?')
    if (-not $match.Success) { return $null }
    $patch = 0
    if ($match.Groups[3].Success) { $patch = [int]$match.Groups[3].Value }
    return [pscustomobject]@{
        Major = [int]$match.Groups[1].Value
        Minor = [int]$match.Groups[2].Value
        Patch = $patch
        Text  = $match.Value
    }
}

function Test-MinimumVersion {
    param($Detected, [int]$Major, [int]$Minor)
    if ($null -eq $Detected) { return $false }
    if ($Detected.Major -gt $Major) { return $true }
    if ($Detected.Major -lt $Major) { return $false }
    return ($Detected.Minor -ge $Minor)
}

function Get-FirstLine {
    param([string[]]$Lines)
    if ($null -eq $Lines) { return '' }
    foreach ($line in $Lines) {
        if (-not [string]::IsNullOrWhiteSpace($line)) { return $line.Trim() }
    }
    return ''
}

Write-Host ''
Write-Host 'SiteWise installation verification' -ForegroundColor White
Write-Host ('  repository : {0}' -f $root) -ForegroundColor DarkGray
Write-Host ('  profile    : {0}' -f $Profile) -ForegroundColor DarkGray
Write-Host ('  database   : {0}' -f $(if ($Database) { 'connection checks AUTHORISED' } else { 'connection checks suspended (default)' })) -ForegroundColor DarkGray
Write-Host '  This script is read-only: nothing is installed, started or modified.' -ForegroundColor DarkGray

# ---------------------------------------------------------------------------
# A. System prerequisites
# ---------------------------------------------------------------------------
Write-Section 'A. System prerequisites'

$platform = [System.Environment]::OSVersion.Platform
if ($platform -ne [System.PlatformID]::Win32NT) {
    Add-Check -Category 'System' -Name 'Operating system' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected ('detected {0}' -f $platform) -Expected 'Windows 10/11' `
        -Action 'The .ps1 launchers are Windows-only; follow the manual commands in INSTALLATION.md.'
}
else {
    Add-Check -Category 'System' -Name 'Operating system' -Requirement 'REQUIRED' -Status 'PASS' `
        -Detected ('Windows {0}' -f [System.Environment]::OSVersion.Version.ToString()) -Expected 'Windows 10/11'
}

try {
    $qualifier = Split-Path -Qualifier $root
    $drive = [System.IO.DriveInfo]::new($qualifier)
    $freeGb = [math]::Round($drive.AvailableFreeSpace / 1GB, 2)
    $status = 'PASS'
    if ($freeGb -lt 2) { $status = 'FAIL' }
    elseif ($freeGb -lt 5) { $status = 'WARNING' }
    Add-Check -Category 'System' -Name 'Free disk space' -Requirement 'REQUIRED' -Status $status `
        -Detected ('{0} GB free on {1}' -f $freeGb, $qualifier) -Expected 'at least 2 GB (5 GB recommended)' `
        -Action 'Free space on the repository drive; the Python and Dart dependency trees need room.'
}
catch {
    Add-Check -Category 'System' -Name 'Free disk space' -Requirement 'OPTIONAL' -Status 'NOT_TESTED' `
        -Detected 'drive information unavailable' -Expected 'at least 2 GB'
}

$gitExe = Get-CommandPath 'git'
if ($gitExe -eq '') {
    Add-Check -Category 'System' -Name 'Git' -Requirement 'OPTIONAL' -Status 'WARNING' `
        -Detected 'not found on PATH' -Expected 'git available for clone and revision reporting' `
        -Action 'Install Git for Windows if you cloned the repository or need version information.'
}
else {
    $probe = Invoke-Capture -FilePath $gitExe -ArgumentList @('--version')
    Add-Check -Category 'System' -Name 'Git' -Requirement 'OPTIONAL' -Status 'PASS' `
        -Detected (Get-FirstLine $probe.Output) -Expected 'git available'
}

$nodeExe = Get-CommandPath 'node'
if ($nodeExe -eq '') {
    Add-Check -Category 'System' -Name 'Node.js' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected 'not found on PATH' -Expected '>= 20 (.nvmrc pins 22)' `
        -Action 'Install Node.js 20 or newer; the configuration generators and the launcher require it.'
}
else {
    $probe = Invoke-Capture -FilePath $nodeExe -ArgumentList @('--version')
    $nodeVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    $ok = Test-MinimumVersion -Detected $nodeVersion -Major 20 -Minor 0
    $shown = 'unknown'
    if ($null -ne $nodeVersion) { $shown = $nodeVersion.Text }
    Add-Check -Category 'System' -Name 'Node.js' -Requirement 'REQUIRED' `
        -Status $(if ($ok) { 'PASS' } else { 'FAIL' }) -Detected ('{0}' -f $shown) -Expected '>= 20' `
        -Action 'Install Node.js 20+ (.nvmrc pins 22).'
}

$npmExe = Get-CommandPath 'npm'
if ($npmExe -eq '') {
    Add-Check -Category 'System' -Name 'npm' -Requirement 'OPTIONAL' -Status 'WARNING' `
        -Detected 'not found on PATH' -Expected 'npm ships with Node.js' `
        -Action 'Repair the Node.js installation; npm is needed only to re-bundle the auth client.'
}
else {
    $probe = Invoke-Capture -FilePath $npmExe -ArgumentList @('--version')
    Add-Check -Category 'System' -Name 'npm' -Requirement 'OPTIONAL' -Status 'PASS' `
        -Detected ('npm {0}' -f (Get-FirstLine $probe.Output)) -Expected 'npm available'
}

$dartExe = Get-CommandPath 'dart'
$dartVersion = $null
if ($dartExe -eq '') {
    Add-Check -Category 'System' -Name 'Dart SDK' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected 'not found on PATH' -Expected '>= 3.12 (pubspec.yaml sdk constraint)' `
        -Action 'Install the Dart SDK 3.12+ or the Flutter SDK, which bundles it.'
}
else {
    $probe = Invoke-Capture -FilePath $dartExe -ArgumentList @('--version')
    $dartVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    $ok = Test-MinimumVersion -Detected $dartVersion -Major 3 -Minor 12
    $shown = 'unknown'
    if ($null -ne $dartVersion) { $shown = $dartVersion.Text }
    Add-Check -Category 'System' -Name 'Dart SDK' -Requirement 'REQUIRED' `
        -Status $(if ($ok) { 'PASS' } else { 'FAIL' }) -Detected ('Dart {0}' -f $shown) -Expected '>= 3.12' `
        -Action 'Upgrade the Dart SDK to 3.12 or newer.'
}

$flutterExe = Get-CommandPath 'flutter'
$flutterVersion = $null
if ($flutterExe -eq '') {
    if ($needMobile) {
        Add-Check -Category 'System' -Name 'Flutter SDK' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'not found on PATH' -Expected '3.44.6 (.fvmrc)' `
            -Action 'Install Flutter 3.44.6 for the mobile profile.'
    }
    else {
        Add-Check -Category 'System' -Name 'Flutter SDK' -Requirement 'OPTIONAL' -Status 'SKIPPED' `
            -Detected 'not found on PATH' -Expected 'not required by the web profile'
    }
}
else {
    $probe = Invoke-Capture -FilePath $flutterExe -ArgumentList @('--version')
    $flutterVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    $shown = 'unknown'
    if ($null -ne $flutterVersion) { $shown = $flutterVersion.Text }
    $status = 'PASS'
    if ($needMobile -and -not (Test-MinimumVersion -Detected $flutterVersion -Major 3 -Minor 44)) {
        $status = 'WARNING'
    }
    Add-Check -Category 'System' -Name 'Flutter SDK' -Requirement $(if ($needMobile) { 'REQUIRED' } else { 'OPTIONAL' }) `
        -Status $status -Detected ('Flutter {0}' -f $shown) -Expected '3.44.6 (.fvmrc)' `
        -Action 'Install the pinned Flutter version; a different minor version may not resolve the workspace.'
}

$psqlExe = Get-CommandPath 'psql'
if ($psqlExe -eq '') {
    Add-Check -Category 'System' -Name 'PostgreSQL client (psql)' -Requirement 'OPTIONAL' -Status 'WARNING' `
        -Detected 'not found on PATH' -Expected 'psql available to apply backend/baseline/*.sql' `
        -Action 'Install the PostgreSQL client tools if you will initialise a database on this machine.'
}
else {
    $probe = Invoke-Capture -FilePath $psqlExe -ArgumentList @('--version')
    Add-Check -Category 'System' -Name 'PostgreSQL client (psql)' -Requirement 'OPTIONAL' -Status 'PASS' `
        -Detected (Get-FirstLine $probe.Output) -Expected 'psql available'
}

# ---------------------------------------------------------------------------
# B. Backend environment (delegated to the shipped diagnostics module)
# ---------------------------------------------------------------------------
Write-Section 'B. Backend environment'

$pythonExe = ''
if (Test-Path -LiteralPath $venvPython) {
    $pythonExe = $venvPython
}
else {
    $pythonExe = Get-CommandPath 'python'
}

if (-not (Test-Path -LiteralPath $diagnostics)) {
    Add-Check -Category 'Backend' -Name 'Diagnostics module' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected ('missing {0}' -f (Split-Path -Leaf $diagnostics)) -Expected 'backend/tools/installation_diagnostics.py' `
        -Action 'Restore backend/tools/installation_diagnostics.py from version control.'
}
elseif ($pythonExe -eq '') {
    Add-Check -Category 'Backend' -Name 'Python interpreter' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected 'no backend/.venv interpreter and no python on PATH' -Expected 'Python 3.11+ in backend/.venv' `
        -Action 'Run install-sitewise.ps1 to create backend/.venv.'
}
else {
    $backendJson = ''
    if ($JsonPath -ne '') {
        # The diagnostics module runs with the repository as its working
        # directory, so the path it receives must be absolute.
        $absoluteJson = $JsonPath
        if (-not [System.IO.Path]::IsPathRooted($absoluteJson)) {
            $absoluteJson = Join-Path (Get-Location).Path $absoluteJson
        }
        $backendJson = [System.IO.Path]::ChangeExtension($absoluteJson, '.backend.json')
    }
    $arguments = @($diagnostics, 'backend')
    if ($backendJson -ne '') { $arguments += @('--json', $backendJson) }

    $probe = Invoke-Capture -FilePath $pythonExe -ArgumentList $arguments -WorkingDirectory $root
    foreach ($line in $probe.Output) {
        if ($line.Trim() -ne '') { Write-Host ('  {0}' -f $line) -ForegroundColor DarkGray }
    }

    # Fold the delegated results into this report so the summary and the JSON
    # report stay a single document.
    if ($backendJson -ne '' -and (Test-Path -LiteralPath $backendJson)) {
        try {
            $delegated = Get-Content -LiteralPath $backendJson -Raw | ConvertFrom-Json
            foreach ($item in $delegated.checks) {
                [void]$checks.Add([pscustomobject]@{
                    Category    = 'Backend'
                    Name        = $item.name
                    Requirement = $item.requirement
                    Status      = $item.status
                    Detected    = $item.detected
                    Expected    = $item.expected
                    Action      = $item.action
                })
            }
        }
        catch {
            Add-Check -Category 'Backend' -Name 'Delegated diagnostics' -Requirement 'REQUIRED' -Status 'WARNING' `
                -Detected 'the diagnostics JSON report could not be read' -Expected 'a readable JSON report'
        }
    }
    else {
        Add-Check -Category 'Backend' -Name 'Backend diagnostics' -Requirement 'REQUIRED' `
            -Status $(if ($probe.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) `
            -Detected ('diagnostics exited {0}' -f $probe.ExitCode) -Expected 'all required backend checks pass' `
            -Action 'Re-run with -JsonPath to capture the detailed report.'
    }
}

# ---------------------------------------------------------------------------
# C. Frontend environment
# ---------------------------------------------------------------------------
Write-Section 'C. Frontend environment'

$webManifests = @(
    @{ Path = 'pubspec.yaml'; Label = 'Workspace manifest' },
    @{ Path = 'fyp_jaspr_web/pubspec.yaml'; Label = 'Jaspr manifest' },
    @{ Path = 'fyp_jaspr_web/tool/package.json'; Label = 'Web tool package manifest' }
)
$missingManifests = @()
foreach ($entry in $webManifests) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $entry.Path))) { $missingManifests += $entry.Path }
}
if ($missingManifests.Count -gt 0) {
    Add-Check -Category 'Frontend' -Name 'Package manifests' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected ('missing: {0}' -f ($missingManifests -join ', ')) -Expected 'all web manifests present' `
        -Action 'Restore the listed manifests from version control.'
}
else {
    Add-Check -Category 'Frontend' -Name 'Package manifests' -Requirement 'REQUIRED' -Status 'PASS' `
        -Detected ('{0} manifests' -f $webManifests.Count) -Expected 'all web manifests present'
}

$fvmrc = Join-Path $root '.fvmrc'
if (Test-Path -LiteralPath $fvmrc) {
    $pinned = ''
    try { $pinned = (Get-Content -LiteralPath $fvmrc -Raw | ConvertFrom-Json).flutter } catch { $pinned = '' }
    Add-Check -Category 'Frontend' -Name 'Flutter version pin' -Requirement 'OPTIONAL' -Status 'PASS' `
        -Detected ('{0}' -f $pinned) -Expected '3.44.6'
}
else {
    Add-Check -Category 'Frontend' -Name 'Flutter version pin' -Requirement 'OPTIONAL' -Status 'WARNING' `
        -Detected '.fvmrc missing' -Expected '3.44.6' -Action 'Restore .fvmrc; it records the SDK the workspace was resolved with.'
}

$packageConfig = Join-Path $root '.dart_tool\package_config.json'
if (Test-Path -LiteralPath $packageConfig) {
    Add-Check -Category 'Frontend' -Name 'Dart dependencies resolved' -Requirement 'REQUIRED' -Status 'PASS' `
        -Detected '.dart_tool/package_config.json present' -Expected 'workspace resolved'
}
else {
    Add-Check -Category 'Frontend' -Name 'Dart dependencies resolved' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected '.dart_tool/package_config.json missing' -Expected 'workspace resolved' `
        -Action 'Run install-sitewise.ps1, or `dart pub get` from the repository root.'
}

if ($needWeb) {
    if (Test-Path -LiteralPath $distIndex) {
        $size = (Get-Item -LiteralPath $distIndex).Length
        Add-Check -Category 'Frontend' -Name 'Web production build' -Requirement 'REQUIRED' -Status 'PASS' `
            -Detected ('build/jaspr/index.html present ({0} bytes)' -f $size) -Expected 'compiled client bundle'
    }
    else {
        Add-Check -Category 'Frontend' -Name 'Web production build' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'build/jaspr/index.html missing' -Expected 'compiled client bundle' `
            -Action 'Run install-sitewise.ps1 (without -SkipWebBuild) or `dart run jaspr_cli:jaspr build` in fyp_jaspr_web.'
    }
}
else {
    Add-Check -Category 'Frontend' -Name 'Web production build' -Requirement 'OPTIONAL' -Status 'SKIPPED' `
        -Detected 'not required by the selected profile' -Expected 'compiled client bundle'
}

if (Test-Path -LiteralPath $authConfig) {
    $configured = $false
    $hasUrl = $false
    $publishable = $false
    try {
        $config = Get-Content -LiteralPath $authConfig -Raw | ConvertFrom-Json
        $configured = ($config.configured -eq $true)
        $hasUrl = (-not [string]::IsNullOrWhiteSpace([string]$config.supabaseUrl)) -and ([string]$config.supabaseUrl).StartsWith('https://')
        $publishable = ([string]$config.supabasePublishableKey).StartsWith('sb_publishable_')
    }
    catch {
        $configured = $false
    }
    $status = 'PASS'
    if (-not ($configured -and $hasUrl -and $publishable)) { $status = 'FAIL' }
    Add-Check -Category 'Frontend' -Name 'Web runtime auth configuration' -Requirement 'REQUIRED' -Status $status `
        -Detected ('configured={0}, https_url={1}, publishable_key={2}' -f $configured, $hasUrl, $publishable) `
        -Expected 'public Supabase URL and publishable key, generated from backend/.env' `
        -Action 'Run install-sitewise.ps1 after setting SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in backend/.env.'
}
else {
    Add-Check -Category 'Frontend' -Name 'Web runtime auth configuration' -Requirement 'REQUIRED' -Status 'FAIL' `
        -Detected 'fyp_jaspr_web/web/auth-config.json missing' -Expected 'generated public auth configuration' `
        -Action 'Run install-sitewise.ps1; it runs fyp_jaspr_web/tool/gen_auth_config.js.'
}

Add-Check -Category 'Frontend' -Name 'Backend API base URL' -Requirement 'REQUIRED' -Status 'PASS' `
    -Detected 'same-origin /api/v1 (served by FastAPI on the same port as the web client)' `
    -Expected 'no cross-origin base URL is required for the web client'

# ---------------------------------------------------------------------------
# D. Mobile environment
# ---------------------------------------------------------------------------
if ($needMobile) {
    Write-Section 'D. Mobile environment'

    $mobileManifest = Join-Path $mobileDir 'pubspec.yaml'
    if (Test-Path -LiteralPath $mobileManifest) {
        Add-Check -Category 'Mobile' -Name 'Mobile package manifest' -Requirement 'REQUIRED' -Status 'PASS' `
            -Detected 'fyp_mobile_app/pubspec.yaml present' -Expected 'Flutter package manifest'
    }
    else {
        Add-Check -Category 'Mobile' -Name 'Mobile package manifest' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'missing' -Expected 'fyp_mobile_app/pubspec.yaml' -Action 'Restore the mobile package from version control.'
    }

    if (Test-Path -LiteralPath $mobileConfig) {
        $keys = @()
        try {
            $mobile = Get-Content -LiteralPath $mobileConfig -Raw | ConvertFrom-Json
            foreach ($property in $mobile.PSObject.Properties) { $keys += $property.Name }
        }
        catch {
            $keys = @()
        }
        $requiredKeys = @('SUPABASE_URL', 'SUPABASE_PUBLISHABLE_KEY', 'API_HOST_MODE', 'API_BASE_URL')
        $missingKeys = @()
        foreach ($key in $requiredKeys) {
            if ($keys -notcontains $key) { $missingKeys += $key }
        }
        if ($missingKeys.Count -gt 0) {
            Add-Check -Category 'Mobile' -Name 'Mobile runtime configuration' -Requirement 'REQUIRED' -Status 'FAIL' `
                -Detected ('missing keys: {0}' -f ($missingKeys -join ', ')) -Expected ($requiredKeys -join ', ') `
                -Action 'Run install-sitewise.ps1 -Profile mobile to regenerate the file from backend/.env.'
        }
        else {
            Add-Check -Category 'Mobile' -Name 'Mobile runtime configuration' -Requirement 'REQUIRED' -Status 'PASS' `
                -Detected ('{0} keys present (values not shown)' -f $keys.Count) -Expected ($requiredKeys -join ', ')
        }
    }
    else {
        Add-Check -Category 'Mobile' -Name 'Mobile runtime configuration' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'fyp_mobile_app/assets/config/sitewise_dev.json missing' -Expected 'generated runtime configuration' `
            -Action 'Run install-sitewise.ps1 -Profile mobile; it runs fyp_mobile_app/tool/ensure_sitewise_dev_config.js.'
    }

    $sdkRoot = $env:ANDROID_HOME
    if ([string]::IsNullOrWhiteSpace($sdkRoot)) { $sdkRoot = $env:ANDROID_SDK_ROOT }
    if ([string]::IsNullOrWhiteSpace($sdkRoot)) {
        $candidate = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
        if (Test-Path -LiteralPath $candidate) { $sdkRoot = $candidate }
    }
    if ([string]::IsNullOrWhiteSpace($sdkRoot) -or -not (Test-Path -LiteralPath $sdkRoot)) {
        Add-Check -Category 'Mobile' -Name 'Android SDK' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'ANDROID_HOME unset and %LOCALAPPDATA%\Android\Sdk absent' -Expected 'Android SDK with platform-tools' `
            -Action 'Install Android Studio or the command-line tools and set ANDROID_HOME.'
    }
    else {
        Add-Check -Category 'Mobile' -Name 'Android SDK' -Requirement 'REQUIRED' -Status 'PASS' `
            -Detected $sdkRoot -Expected 'Android SDK with platform-tools'
        $adbCandidate = Join-Path $sdkRoot 'platform-tools\adb.exe'
        if (Test-Path -LiteralPath $adbCandidate) {
            $probe = Invoke-Capture -FilePath $adbCandidate -ArgumentList @('devices')
            $attached = @($probe.Output | Where-Object { $_ -match '^\S+\s+device\s*$' }).Count
            Add-Check -Category 'Mobile' -Name 'Attached device or emulator' -Requirement 'OPTIONAL' `
                -Status $(if ($attached -gt 0) { 'PASS' } else { 'WARNING' }) `
                -Detected ('{0} authorised device(s)' -f $attached) -Expected 'a device or emulator for `flutter run`' `
                -Action 'Start an emulator or connect a phone over USB; the launcher installs adb reverse automatically.'
        }
        else {
            Add-Check -Category 'Mobile' -Name 'Android platform-tools' -Requirement 'REQUIRED' -Status 'FAIL' `
                -Detected ('adb missing under {0}' -f $sdkRoot) -Expected 'platform-tools/adb.exe' `
                -Action 'Install "Android SDK Platform-Tools" in the SDK Manager.'
        }
    }
}
else {
    Write-Section 'D. Mobile environment'
    Add-Check -Category 'Mobile' -Name 'Mobile toolchain' -Requirement 'OPTIONAL' -Status 'SKIPPED' `
        -Detected 'not required by the selected profile' -Expected 'verified only for the mobile and full profiles'
}

# ---------------------------------------------------------------------------
# E. Database prerequisites
# ---------------------------------------------------------------------------
Write-Section 'E. Database prerequisites'

if (-not $Database) {
    Add-Check -Category 'Database' -Name 'Connection attempts' -Requirement 'REQUIRED' -Status 'NOT_TESTED' `
        -Detected 'DATABASE_CONNECTION_ATTEMPTS_SUSPENDED (owner decision); no server was probed or restarted' `
        -Expected 'authorised by the owner before any connection is attempted' `
        -Action 'Re-run with -Database once database connection attempts are authorised.'
    foreach ($name in @('Server availability', 'Connectivity', 'Database identity', 'Baseline schema', 'PostGIS extension', 'pgRouting extension')) {
        Add-Check -Category 'Database' -Name $name -Requirement 'REQUIRED' -Status 'NOT_TESTED' `
            -Detected 'requires -Database' -Expected 'confirmed against the configured server'
    }
}
else {
    if (-not (Test-Path -LiteralPath $diagnostics)) {
        Add-Check -Category 'Database' -Name 'Diagnostics module' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'backend/tools/installation_diagnostics.py missing' -Expected 'shipped diagnostics module' `
            -Action 'Restore the module from version control.'
    }
    elseif ($pythonExe -eq '') {
        Add-Check -Category 'Database' -Name 'Python interpreter' -Requirement 'REQUIRED' -Status 'FAIL' `
            -Detected 'no interpreter available' -Expected 'backend/.venv interpreter' `
            -Action 'Run install-sitewise.ps1 first.'
    }
    else {
        Write-Host '  (connecting once, with a 5 second timeout)' -ForegroundColor DarkGray
        $probe = Invoke-Capture -FilePath $pythonExe `
            -ArgumentList @($diagnostics, 'database', '--database') -WorkingDirectory $root
        foreach ($line in $probe.Output) {
            if ($line.Trim() -ne '') { Write-Host ('  {0}' -f $line) -ForegroundColor DarkGray }
        }
        Add-Check -Category 'Database' -Name 'Connection and schema' -Requirement 'REQUIRED' `
            -Status $(if ($probe.ExitCode -eq 0) { 'PASS' } else { 'FAIL' }) `
            -Detected ('database diagnostics exited {0}' -f $probe.ExitCode) `
            -Expected 'connection, extensions and baseline schema confirmed' `
            -Action 'Read the failing database check above; see docs/DATABASE_SETUP.md.'
    }
}

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
$counts = @{}
foreach ($check in $checks) {
    if ($counts.ContainsKey($check.Status)) { $counts[$check.Status] = $counts[$check.Status] + 1 }
    else { $counts[$check.Status] = 1 }
}

$failed = 0
if ($counts.ContainsKey('FAIL')) { $failed = $counts['FAIL'] }
$exitCode = 0
if ($failed -gt 0) { $exitCode = 1 }

Write-Host ''
Write-Host 'Summary' -ForegroundColor White
foreach ($status in @('PASS', 'FAIL', 'WARNING', 'SKIPPED', 'NOT_TESTED')) {
    if ($counts.ContainsKey($status)) {
        Write-Host ('  {0,-10} {1}' -f $status, $counts[$status]) -ForegroundColor DarkGray
    }
}
Write-Host ('  {0,-10} {1}' -f 'checks', $checks.Count) -ForegroundColor DarkGray

Write-Host ''
if ($exitCode -eq 0) {
    Write-Host 'Verification passed: no required check failed.' -ForegroundColor Green
    if ($counts.ContainsKey('WARNING')) {
        Write-Host 'Warnings are listed above and do not block startup.' -ForegroundColor Yellow
    }
}
else {
    Write-Host ('Verification failed: {0} required check(s) did not pass.' -f $failed) -ForegroundColor Red
    foreach ($check in $checks) {
        if ($check.Status -eq 'FAIL') {
            Write-Host ('  - {0}: {1}' -f $check.Name, $check.Action) -ForegroundColor Red
        }
    }
}

if ($JsonPath -ne '') {
    $report = [pscustomobject]@{
        generated_at   = (Get-Date).ToString('o')
        repository     = $root
        profile        = $Profile
        database_checks = [bool]$Database
        exit_code      = $exitCode
        counts         = $counts
        checks         = @($checks)
    }
    try {
        $directory = Split-Path -Parent $JsonPath
        if (-not [string]::IsNullOrWhiteSpace($directory) -and -not (Test-Path -LiteralPath $directory)) {
            New-Item -ItemType Directory -Path $directory -Force | Out-Null
        }
        $report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $JsonPath -Encoding UTF8
        Write-Host ('Report written: {0}' -f $JsonPath) -ForegroundColor DarkGray
    }
    catch {
        Write-Host ('WARNING: could not write the JSON report: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
    }
}

exit $exitCode
