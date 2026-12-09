<#
.SYNOPSIS
    Installs the SiteWise development and runtime dependencies for this checkout.

.DESCRIPTION
    Automated, idempotent installer for the SiteWise repository. It performs only
    repository-local work: it never installs system software, never edits the
    global PowerShell execution policy, never downloads and executes a remote
    script, never creates or restarts a PostgreSQL server, and never applies a
    database schema.

    Profiles
      web     Backend virtual environment + Python dependencies, Dart/Jaspr
              dependencies, generated public configuration, runtime asset check
              and the production web build. No Android SDK or emulator needed.
      mobile  Backend virtual environment + Python dependencies, Flutter/Dart
              workspace dependencies, mobile runtime configuration, Android
              toolchain report.
      full    Everything in web and mobile, plus backend development extras
              (pytest, ruff) used by the verification suite.

    Every step reports COMPLETED, SKIPPED, PENDING, MISSING or FAILED. A step is
    PENDING when it needs a value only the operator can supply (for example the
    Supabase project URL); a step is FAILED only when the installer itself could
    not do its job. The exit code distinguishes the two.

    Safe to re-run. An existing backend/.venv is reused, an existing backend/.env
    is never overwritten, and no file outside this repository is modified.

.PARAMETER Profile
    Installation profile: web (default), mobile or full.

.PARAMETER SkipWebBuild
    Skip the production Jaspr build. The web application needs
    fyp_jaspr_web/build/jaspr/index.html before it can start, so this is only for
    a machine that builds elsewhere.

.PARAMETER WithDevDependencies
    Install the backend `dev` extra (pytest, ruff, openai) in any profile.

.PARAMETER RebuildAuthBundle
    Re-bundle fyp_jaspr_web/web/auth_bundle.js with esbuild. Only needed when
    fyp_jaspr_web/tool/auth_client.js changed; the committed bundle is used
    otherwise.

.PARAMETER PythonExe
    Absolute path to the Python interpreter used to create backend/.venv.
    Default: an existing backend/.venv interpreter, then `python`, then `py -3`.

.PARAMETER ReportPath
    Optional path for a machine-readable JSON summary of this run.

.EXAMPLE
    .\install-sitewise.ps1

.EXAMPLE
    .\install-sitewise.ps1 -Profile full -WithDevDependencies

.EXAMPLE
    .\install-sitewise.ps1 -Profile web -SkipWebBuild -ReportPath .\install-report.json

.NOTES
    Exit codes
      0  every requested step completed
      1  at least one required step failed
      3  installation completed but operator action is still required
         (unfilled configuration or a missing system prerequisite)
#>
#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('web', 'mobile', 'full')]
    [string]$Profile = 'web',

    [switch]$SkipWebBuild,

    [switch]$WithDevDependencies,

    [switch]$RebuildAuthBundle,

    [string]$PythonExe = '',

    [string]$ReportPath = ''
)

# Native commands write progress to stderr. Windows PowerShell 5.1 promotes a
# redirected stderr line to a terminating NativeCommandError under
# $ErrorActionPreference = 'Stop'; pwsh 7.3+ honours the variable below. Both
# paths are handled: this flag for 7.x, and the Invoke-* helpers below, which
# lower the preference around every native call.
$PSNativeCommandUseErrorActionPreference = $false
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# ---------------------------------------------------------------------------
# Paths. Everything is derived from the script location, so the checkout can
# live in any directory, including one whose path contains spaces.
# ---------------------------------------------------------------------------
$root = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($root)) {
    $root = Split-Path -Parent $MyInvocation.MyCommand.Path
}
$root = (Resolve-Path -LiteralPath $root).Path

$backendDir = Join-Path $root 'backend'
$webDir = Join-Path $root 'fyp_jaspr_web'
$mobileDir = Join-Path $root 'fyp_mobile_app'
$venvDir = Join-Path $backendDir '.venv'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
$envFile = Join-Path $backendDir '.env'
$envTemplate = Join-Path $backendDir '.env.example'
$authConfigPath = Join-Path $webDir 'web\auth-config.json'
$distIndex = Join-Path $webDir 'build\jaspr\index.html'

$results = New-Object System.Collections.ArrayList

function Add-Result {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Status,
        [string]$Detail = '',
        [string]$Action = ''
    )
    [void]$results.Add([pscustomobject]@{
        Name   = $Name
        Status = $Status
        Detail = $Detail
        Action = $Action
    })

    $colour = 'Gray'
    if ($Status -eq 'COMPLETED') { $colour = 'Green' }
    elseif ($Status -eq 'SKIPPED') { $colour = 'DarkGray' }
    elseif ($Status -eq 'PENDING') { $colour = 'Yellow' }
    elseif ($Status -eq 'MISSING') { $colour = 'Yellow' }
    elseif ($Status -eq 'FAILED') { $colour = 'Red' }
    elseif ($Status -eq 'INFO') { $colour = 'Cyan' }

    Write-Host ('  [{0}] {1}' -f $Status, $Name) -ForegroundColor $colour
    if ($Detail -ne '') { Write-Host ('          {0}' -f $Detail) -ForegroundColor DarkGray }
    if ($Action -ne '') { Write-Host ('          -> {0}' -f $Action) -ForegroundColor Yellow }
}

function Write-Section {
    param([string]$Title)
    Write-Host ''
    Write-Host $Title -ForegroundColor Cyan
}

# ---------------------------------------------------------------------------
# Native command helpers. Both return an exit code; the first also captures
# output so version probes can be parsed without leaking stray console text.
# ---------------------------------------------------------------------------
function Invoke-NativeCapture {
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

function Invoke-NativeStream {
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
        & $FilePath @ArgumentList
        $code = $LASTEXITCODE
        if ($null -eq $code) { $code = 0 }
        return [int]$code
    }
    catch {
        Write-Host ('          {0}' -f $_.Exception.Message) -ForegroundColor Red
        return -1
    }
    finally {
        if ($pushed) { Pop-Location }
        $ErrorActionPreference = $previous
    }
}

# ---------------------------------------------------------------------------
# Version parsing. Accepts "3.13.14", "v22.23.4", "Dart SDK version: 3.12.2 ..."
# and returns $null when no dotted version is present.
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Prerequisite resolution
# ---------------------------------------------------------------------------
function Resolve-PythonCandidate {
    if ($PythonExe -ne '') {
        if (-not (Test-Path -LiteralPath $PythonExe)) {
            return $null
        }
        return [pscustomobject]@{
            Exe        = (Resolve-Path -LiteralPath $PythonExe).Path
            PrefixArgs = @()
            Display    = $PythonExe
        }
    }
    if (Test-Path -LiteralPath $venvPython) {
        return [pscustomobject]@{
            Exe        = $venvPython
            PrefixArgs = @()
            Display    = 'backend\.venv\Scripts\python.exe'
        }
    }
    $onPath = Get-Command -Name 'python' -ErrorAction SilentlyContinue
    if ($null -ne $onPath) {
        return [pscustomobject]@{
            Exe        = $onPath.Source
            PrefixArgs = @()
            Display    = 'python'
        }
    }
    $launcher = Get-Command -Name 'py' -ErrorAction SilentlyContinue
    if ($null -ne $launcher) {
        return [pscustomobject]@{
            Exe        = $launcher.Source
            PrefixArgs = @('-3')
            Display    = 'py -3'
        }
    }
    return $null
}

function Get-CommandPath {
    param([string]$Name)
    $command = Get-Command -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $command) { return '' }
    if ($null -eq $command.Source) { return $command.Name }
    return $command.Source
}

# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------
Write-Host ''
Write-Host 'SiteWise installer' -ForegroundColor White
Write-Host ('  repository : {0}' -f $root) -ForegroundColor DarkGray
Write-Host ('  profile    : {0}' -f $Profile) -ForegroundColor DarkGray
Write-Host ('  powershell : {0}' -f $PSVersionTable.PSVersion.ToString()) -ForegroundColor DarkGray

$needWeb = ($Profile -eq 'web' -or $Profile -eq 'full')
$needMobile = ($Profile -eq 'mobile' -or $Profile -eq 'full')
$needDevDeps = ($WithDevDependencies -or $Profile -eq 'full')
$needDartBuild = ($needWeb -and -not $SkipWebBuild)

# ---------------------------------------------------------------------------
# 1. Operating system and repository structure
# ---------------------------------------------------------------------------
Write-Section '1. Environment'

$platform = [System.Environment]::OSVersion.Platform
if ($platform -ne [System.PlatformID]::Win32NT) {
    Add-Result -Name 'Operating system' -Status 'FAILED' `
        -Detail ('Windows is required by the .ps1 launchers; detected {0}.' -f $platform) `
        -Action 'Run the documented manual commands instead (see INSTALLATION.md).'
}
else {
    Add-Result -Name 'Operating system' -Status 'COMPLETED' `
        -Detail ('Windows {0}' -f [System.Environment]::OSVersion.Version.ToString())
}

$requiredPaths = @(
    @{ Path = 'backend/pyproject.toml'; Label = 'Backend dependency manifest' },
    @{ Path = 'backend/.env.example'; Label = 'Backend environment template' },
    @{ Path = 'backend/src/sitewise/main.py'; Label = 'Backend application entry point' },
    @{ Path = 'pubspec.yaml'; Label = 'Dart workspace manifest' },
    @{ Path = 'fyp_jaspr_web/pubspec.yaml'; Label = 'Jaspr web manifest' },
    @{ Path = 'fyp_jaspr_web/tool/gen_auth_config.js'; Label = 'Web auth config generator' }
)
if ($needMobile) {
    $requiredPaths += @{ Path = 'fyp_mobile_app/pubspec.yaml'; Label = 'Flutter mobile manifest' }
    $requiredPaths += @{ Path = 'fyp_mobile_app/tool/ensure_sitewise_dev_config.js'; Label = 'Mobile config generator' }
}

$missingPaths = @()
foreach ($entry in $requiredPaths) {
    $full = Join-Path $root $entry.Path
    if (-not (Test-Path -LiteralPath $full)) {
        $missingPaths += $entry.Path
    }
}
if ($missingPaths.Count -gt 0) {
    Add-Result -Name 'Repository structure' -Status 'FAILED' `
        -Detail ('missing: {0}' -f ($missingPaths -join ', ')) `
        -Action 'Run this script from a complete checkout of the SiteWise repository.'
}
else {
    Add-Result -Name 'Repository structure' -Status 'COMPLETED' `
        -Detail ('{0} required files present' -f $requiredPaths.Count)
}

# ---------------------------------------------------------------------------
# 2. Prerequisite programs and versions
# ---------------------------------------------------------------------------
Write-Section '2. Prerequisites'

$python = Resolve-PythonCandidate
if ($null -eq $python) {
    Add-Result -Name 'Python interpreter' -Status 'MISSING' `
        -Detail 'No python, py launcher or backend\.venv interpreter found.' `
        -Action 'Install Python 3.11+ from https://www.python.org/downloads/windows/ and re-run.'
}
else {
    $probe = Invoke-NativeCapture -FilePath $python.Exe -ArgumentList (@($python.PrefixArgs) + @('--version'))
    $version = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    if ($probe.ExitCode -ne 0 -or $null -eq $version) {
        Add-Result -Name 'Python interpreter' -Status 'FAILED' `
            -Detail ('{0} --version exited {1}' -f $python.Display, $probe.ExitCode) `
            -Action 'Verify the interpreter runs: python --version'
    }
    elseif (-not (Test-MinimumVersion -Detected $version -Major 3 -Minor 11)) {
        Add-Result -Name 'Python interpreter' -Status 'FAILED' `
            -Detail ('{0} is Python {1}; 3.11 or newer is required (backend/pyproject.toml).' -f $python.Display, $version.Text) `
            -Action 'Install Python 3.11+ and re-run with -PythonExe <path>.'
    }
    else {
        Add-Result -Name 'Python interpreter' -Status 'COMPLETED' `
            -Detail ('{0} -> Python {1}' -f $python.Display, $version.Text)
    }
}

$nodeExe = Get-CommandPath 'node'
$nodeVersion = $null
if ($nodeExe -eq '') {
    Add-Result -Name 'Node.js runtime' -Status 'MISSING' `
        -Detail 'node was not found on PATH; the configuration generators and the launcher require it.' `
        -Action 'Install Node.js 20 or newer (.nvmrc pins 22) from https://nodejs.org/ and re-run.'
}
else {
    $probe = Invoke-NativeCapture -FilePath $nodeExe -ArgumentList @('--version')
    $nodeVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    if (-not (Test-MinimumVersion -Detected $nodeVersion -Major 20 -Minor 0)) {
        $shown = 'unknown'
        if ($null -ne $nodeVersion) { $shown = $nodeVersion.Text }
        Add-Result -Name 'Node.js runtime' -Status 'FAILED' `
            -Detail ('detected {0}; 20 or newer is required (package.json engines).' -f $shown) `
            -Action 'Install Node.js 20+ (.nvmrc pins 22) and re-run.'
    }
    else {
        Add-Result -Name 'Node.js runtime' -Status 'COMPLETED' -Detail ('Node.js {0}' -f $nodeVersion.Text)
    }
}

$npmExe = Get-CommandPath 'npm'
if ($npmExe -eq '') {
    Add-Result -Name 'npm' -Status 'MISSING' `
        -Detail 'npm was not found on PATH.' `
        -Action 'npm ships with Node.js; repair the Node.js installation.'
}
else {
    $probe = Invoke-NativeCapture -FilePath $npmExe -ArgumentList @('--version')
    $npmVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    $shown = 'unknown'
    if ($null -ne $npmVersion) { $shown = $npmVersion.Text }
    Add-Result -Name 'npm' -Status 'COMPLETED' -Detail ('npm {0}' -f $shown)
}

$dartExe = Get-CommandPath 'dart'
$dartVersion = $null
if ($dartExe -eq '') {
    Add-Result -Name 'Dart SDK' -Status 'MISSING' `
        -Detail 'dart was not found on PATH; the Dart workspace cannot be resolved or built.' `
        -Action 'Install the Dart SDK 3.12+ (or the Flutter SDK, which bundles it) and re-run.'
}
else {
    $probe = Invoke-NativeCapture -FilePath $dartExe -ArgumentList @('--version')
    $dartVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    if (-not (Test-MinimumVersion -Detected $dartVersion -Major 3 -Minor 12)) {
        $shown = 'unknown'
        if ($null -ne $dartVersion) { $shown = $dartVersion.Text }
        Add-Result -Name 'Dart SDK' -Status 'FAILED' `
            -Detail ('detected {0}; 3.12 or newer is required (pubspec.yaml).' -f $shown) `
            -Action 'Upgrade the Dart SDK to 3.12+ and re-run.'
    }
    else {
        Add-Result -Name 'Dart SDK' -Status 'COMPLETED' -Detail ('Dart {0}' -f $dartVersion.Text)
    }
}

$flutterExe = Get-CommandPath 'flutter'
$flutterVersion = $null
if ($flutterExe -eq '') {
    $status = 'SKIPPED'
    $detail = 'Not required by the web profile.'
    $action = ''
    if ($needMobile) {
        $status = 'MISSING'
        $detail = 'flutter was not found on PATH; the mobile client cannot be resolved or built.'
        $action = 'Install Flutter (.fvmrc pins 3.44.6) and re-run.'
    }
    elseif ($needWeb) {
        # Not fatal for a web-only machine: `dart pub get` is attempted first.
        # If it fails because the workspace also contains the Flutter app, the
        # dependency step below names Flutter as the fix.
        $status = 'SKIPPED'
        $detail = 'Not found on PATH. The pub workspace also contains the Flutter app; install Flutter 3.44.6 if dependency resolution fails.'
        $action = ''
    }
    Add-Result -Name 'Flutter SDK' -Status $status -Detail $detail -Action $action
}
else {
    $probe = Invoke-NativeCapture -FilePath $flutterExe -ArgumentList @('--version')
    $flutterVersion = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
    $shown = 'unknown'
    if ($null -ne $flutterVersion) { $shown = $flutterVersion.Text }
    $status = 'COMPLETED'
    if ($needMobile -and -not (Test-MinimumVersion -Detected $flutterVersion -Major 3 -Minor 44)) {
        $status = 'PENDING'
    }
    Add-Result -Name 'Flutter SDK' -Status $status `
        -Detail ('Flutter {0} (repository pin: 3.44.6)' -f $shown) `
        -Action ''
}

$gitExe = Get-CommandPath 'git'
if ($gitExe -eq '') {
    Add-Result -Name 'Git' -Status 'MISSING' `
        -Detail 'git was not found on PATH.' `
        -Action 'Install Git for Windows if you cloned the repository or need version information.'
}
else {
    $probe = Invoke-NativeCapture -FilePath $gitExe -ArgumentList @('--version')
    Add-Result -Name 'Git' -Status 'COMPLETED' -Detail (Get-FirstLine $probe.Output)
}

# ---------------------------------------------------------------------------
# 3. Backend virtual environment and Python dependencies
# ---------------------------------------------------------------------------
Write-Section '3. Backend environment'

$venvUsable = $false
if (Test-Path -LiteralPath $venvPython) {
    $probe = Invoke-NativeCapture -FilePath $venvPython -ArgumentList @('--version')
    if ($probe.ExitCode -eq 0) {
        $venvUsable = $true
        $existing = ConvertTo-VersionParts (Get-FirstLine $probe.Output)
        $shown = 'unknown'
        if ($null -ne $existing) { $shown = $existing.Text }
        Add-Result -Name 'backend/.venv' -Status 'COMPLETED' -Detail ('reused existing environment (Python {0})' -f $shown)
    }
    else {
        Add-Result -Name 'backend/.venv' -Status 'FAILED' `
            -Detail 'the existing interpreter does not run.' `
            -Action 'Delete backend\.venv and re-run this installer.'
    }
}

if (-not $venvUsable) {
    if ($null -eq $python) {
        Add-Result -Name 'backend/.venv' -Status 'SKIPPED' -Detail 'no usable Python interpreter'
    }
    else {
        Write-Host '          creating backend\.venv ...' -ForegroundColor DarkGray
        $code = Invoke-NativeStream -FilePath $python.Exe `
            -ArgumentList (@($python.PrefixArgs) + @('-m', 'venv', $venvDir)) `
            -WorkingDirectory $root
        if ($code -eq 0 -and (Test-Path -LiteralPath $venvPython)) {
            $venvUsable = $true
            Add-Result -Name 'backend/.venv' -Status 'COMPLETED' -Detail 'created'
        }
        else {
            Add-Result -Name 'backend/.venv' -Status 'FAILED' `
                -Detail ('python -m venv exited {0}' -f $code) `
                -Action ('Create it manually: {0} -m venv "{1}"' -f $python.Display, $venvDir)
        }
    }
}

$backendSpec = 'backend'
if ($needDevDeps) { $backendSpec = 'backend[dev]' }

if ($venvUsable) {
    Write-Host ('          installing {0} (this can take several minutes) ...' -f $backendSpec) -ForegroundColor DarkGray
    $code = Invoke-NativeStream -FilePath $venvPython `
        -ArgumentList @('-m', 'pip', 'install', '--disable-pip-version-check', '-e', $backendSpec) `
        -WorkingDirectory $root
    if ($code -eq 0) {
        Add-Result -Name 'Backend dependencies' -Status 'COMPLETED' -Detail ('pip install -e {0}' -f $backendSpec)
    }
    else {
        Add-Result -Name 'Backend dependencies' -Status 'FAILED' `
            -Detail ('pip exited {0}' -f $code) `
            -Action ('Re-run manually: "{0}" -m pip install -e {1}' -f $venvPython, $backendSpec)
    }
}
else {
    Add-Result -Name 'Backend dependencies' -Status 'SKIPPED' -Detail 'backend/.venv is not usable'
}

# ---------------------------------------------------------------------------
# 4. Dart / Flutter workspace dependencies
# ---------------------------------------------------------------------------
Write-Section '4. Dart and Flutter dependencies'

$pubResolved = $false
if ($needMobile) {
    # `flutter pub get` resolves the whole pub workspace, including the Jaspr
    # member, so it is the authoritative command for a mobile or full profile.
    if ($flutterExe -eq '') {
        Add-Result -Name 'Flutter packages' -Status 'SKIPPED' -Detail 'Flutter SDK unavailable'
    }
    else {
        Write-Host '          resolving the pub workspace (flutter pub get) ...' -ForegroundColor DarkGray
        $code = Invoke-NativeStream -FilePath $flutterExe -ArgumentList @('pub', 'get') -WorkingDirectory $root
        if ($code -eq 0) {
            $pubResolved = $true
            Add-Result -Name 'Flutter packages' -Status 'COMPLETED' -Detail 'flutter pub get'
        }
        else {
            Add-Result -Name 'Flutter packages' -Status 'FAILED' `
                -Detail ('flutter pub get exited {0}' -f $code) `
                -Action 'Fix the pub resolution error above, then re-run.'
        }
    }
}
elseif ($dartExe -eq '') {
    Add-Result -Name 'Dart workspace packages' -Status 'SKIPPED' -Detail 'Dart SDK unavailable'
}
else {
    Write-Host '          resolving the pub workspace (dart pub get) ...' -ForegroundColor DarkGray
    $code = Invoke-NativeStream -FilePath $dartExe -ArgumentList @('pub', 'get') -WorkingDirectory $root
    if ($code -eq 0) {
        $pubResolved = $true
        Add-Result -Name 'Dart workspace packages' -Status 'COMPLETED' -Detail 'dart pub get'
    }
    elseif ($flutterExe -ne '') {
        Write-Host '          dart pub get failed; retrying with flutter pub get ...' -ForegroundColor DarkGray
        $code = Invoke-NativeStream -FilePath $flutterExe -ArgumentList @('pub', 'get') -WorkingDirectory $root
        if ($code -eq 0) {
            $pubResolved = $true
            Add-Result -Name 'Dart workspace packages' -Status 'COMPLETED' -Detail 'flutter pub get'
        }
        else {
            Add-Result -Name 'Dart workspace packages' -Status 'FAILED' `
                -Detail ('flutter pub get exited {0}' -f $code) `
                -Action 'Fix the pub resolution error above, then re-run.'
        }
    }
    else {
        Add-Result -Name 'Dart workspace packages' -Status 'FAILED' `
            -Detail ('dart pub get exited {0}; the pub workspace also contains the Flutter app.' -f $code) `
            -Action 'Install the Flutter SDK 3.44.6 (see .fvmrc) and re-run, or resolve the pub error above.'
    }
}

# ---------------------------------------------------------------------------
# 5. Node package dependencies (only when the auth bundle must be rebuilt)
# ---------------------------------------------------------------------------
Write-Section '5. Node packages'

$toolNodeModules = Join-Path $webDir 'tool\node_modules'
$authBundle = Join-Path $webDir 'web\auth_bundle.js'
$needNodeInstall = $RebuildAuthBundle -or (-not (Test-Path -LiteralPath $authBundle))

if (-not $needNodeInstall) {
    Add-Result -Name 'Web tool packages' -Status 'SKIPPED' `
        -Detail 'committed auth_bundle.js is present; esbuild is only needed to re-bundle it'
}
elseif ($npmExe -eq '') {
    Add-Result -Name 'Web tool packages' -Status 'MISSING' -Detail 'npm unavailable' `
        -Action 'Install Node.js 20+ and re-run with -RebuildAuthBundle.'
}
else {
    Write-Host '          installing fyp_jaspr_web/tool packages (npm ci) ...' -ForegroundColor DarkGray
    $code = Invoke-NativeStream -FilePath $npmExe `
        -ArgumentList @('ci', '--no-audit', '--no-fund') -WorkingDirectory (Join-Path $webDir 'tool')
    if ($code -eq 0) {
        Add-Result -Name 'Web tool packages' -Status 'COMPLETED' -Detail 'npm ci'
        Write-Host '          rebuilding auth_bundle.js (npm run build-auth) ...' -ForegroundColor DarkGray
        $code = Invoke-NativeStream -FilePath $npmExe -ArgumentList @('run', 'build-auth') `
            -WorkingDirectory (Join-Path $webDir 'tool')
        if ($code -eq 0) {
            Add-Result -Name 'Browser auth bundle' -Status 'COMPLETED' -Detail 'esbuild bundle regenerated'
        }
        else {
            Add-Result -Name 'Browser auth bundle' -Status 'FAILED' `
                -Detail ('npm run build-auth exited {0}' -f $code) `
                -Action 'Run `npm ci` then `npm run build-auth` in fyp_jaspr_web\tool.'
        }
    }
    else {
        Add-Result -Name 'Web tool packages' -Status 'FAILED' `
            -Detail ('npm ci exited {0}' -f $code) `
            -Action 'Run `npm ci` in fyp_jaspr_web\tool and read the error above.'
    }
}

# ---------------------------------------------------------------------------
# 6. Environment file
# ---------------------------------------------------------------------------
Write-Section '6. Configuration'

$envCreated = $false
if (Test-Path -LiteralPath $envFile) {
    Add-Result -Name 'backend/.env' -Status 'COMPLETED' -Detail 'existing file preserved (never overwritten)'
}
elseif (Test-Path -LiteralPath $envTemplate) {
    Copy-Item -LiteralPath $envTemplate -Destination $envFile -ErrorAction Stop
    $envCreated = $true
    Add-Result -Name 'backend/.env' -Status 'PENDING' `
        -Detail 'created from backend/.env.example; every value is still a placeholder' `
        -Action 'Fill DATABASE_URL, SECRET_KEY, SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY (see INSTALLATION.md).'
}
else {
    Add-Result -Name 'backend/.env' -Status 'FAILED' `
        -Detail 'neither backend/.env nor backend/.env.example exists' `
        -Action 'Restore backend/.env.example from version control.'
}

# Public web auth configuration. The generator refuses placeholder or malformed
# values, so a failure here means the operator still has to supply real values -
# not that the installer is broken.
$configPending = $false
if (-not (Test-Path -LiteralPath $envFile)) {
    Add-Result -Name 'Web auth configuration' -Status 'SKIPPED' -Detail 'backend/.env missing'
    $configPending = $true
}
elseif ($nodeExe -eq '') {
    Add-Result -Name 'Web auth configuration' -Status 'SKIPPED' -Detail 'Node.js unavailable'
    $configPending = $true
}
else {
    $code = Invoke-NativeStream -FilePath $nodeExe `
        -ArgumentList @((Join-Path $webDir 'tool\gen_auth_config.js')) -WorkingDirectory $root
    if ($code -eq 0) {
        Add-Result -Name 'Web auth configuration' -Status 'COMPLETED' -Detail 'fyp_jaspr_web/web/auth-config.json generated'
    }
    else {
        $configPending = $true
        Add-Result -Name 'Web auth configuration' -Status 'PENDING' `
            -Detail 'the generator rejected the values in backend/.env (public Supabase URL and publishable key required)' `
            -Action 'Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in backend/.env, then re-run this installer.'
    }
}

if ($needMobile) {
    if (-not (Test-Path -LiteralPath $envFile) -or $nodeExe -eq '') {
        Add-Result -Name 'Mobile runtime configuration' -Status 'SKIPPED' -Detail 'backend/.env or Node.js unavailable'
        $configPending = $true
    }
    else {
        $code = Invoke-NativeStream -FilePath $nodeExe `
            -ArgumentList @((Join-Path $mobileDir 'tool\ensure_sitewise_dev_config.js')) -WorkingDirectory $root
        if ($code -eq 0) {
            Add-Result -Name 'Mobile runtime configuration' -Status 'COMPLETED' -Detail 'fyp_mobile_app/assets/config/sitewise_dev.json generated'
        }
        else {
            $configPending = $true
            Add-Result -Name 'Mobile runtime configuration' -Status 'PENDING' `
                -Detail 'SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and GOOGLE_WEB_CLIENT_ID must be set in backend/.env' `
                -Action 'Fill those values, then re-run this installer.'
        }
    }
}
else {
    Add-Result -Name 'Mobile runtime configuration' -Status 'SKIPPED' -Detail 'not required by the selected profile'
}

# ---------------------------------------------------------------------------
# 7. Runtime assets
# ---------------------------------------------------------------------------
Write-Section '7. Runtime assets'

$runtimeAssets = @(
    'backend/src/sitewise/ml/Expanded64_v2.joblib',
    'backend/src/sitewise/ml/recommender_v3.joblib',
    'backend/src/sitewise/ml/sitewise_pu_47_experimental_features.json',
    'backend/src/sitewise/ml/frozen_pu_shap_background.json',
    'backend/src/sitewise/ml/expanded64_feature_definitions.py',
    'backend/src/sitewise/ml/pu_model_compat.py',
    'backend/src/sitewise/modules/decision_engine/domain/restored_v3_engine.cjs',
    'backend/src/sitewise/modules/decision_engine/domain/restored_v3_stage2_engine.cjs',
    'backend/src/sitewise/modules/decision_engine/domain/restored_v3_definition.json',
    'backend/src/sitewise/project1/research_artifacts.json',
    'backend/src/sitewise/project1/prompts.py',
    'backend/src/sitewise/instruments/m2v2_20261122/definition.json',
    'fyp_jaspr_web/web/index.html',
    'fyp_jaspr_web/web/styles.css',
    'fyp_jaspr_web/web/auth_bundle.js'
)
$missingAssets = @()
foreach ($rel in $runtimeAssets) {
    if (-not (Test-Path -LiteralPath (Join-Path $root $rel))) { $missingAssets += $rel }
}
if ($missingAssets.Count -gt 0) {
    Add-Result -Name 'Runtime assets' -Status 'FAILED' `
        -Detail ('missing: {0}' -f ($missingAssets -join ', ')) `
        -Action 'Restore the listed files from version control; they are required at runtime.'
}
else {
    Add-Result -Name 'Runtime assets' -Status 'COMPLETED' -Detail ('{0} required assets present' -f $runtimeAssets.Count)
}

$envExampleText = ''
if (Test-Path -LiteralPath $envTemplate) {
    $envExampleText = Get-Content -LiteralPath $envTemplate -Raw
}
if ($envExampleText -match 'SITEWISE_AGE_RASTER_DIR|SITEWISE_PU_GAP_DATA_ROOT') {
    Add-Result -Name 'Optional external datasets' -Status 'SKIPPED' `
        -Detail 'age-band rasters and PU gap-recovery data are external; the features report "unavailable" when unset'
}

# ---------------------------------------------------------------------------
# 8. Web production build
# ---------------------------------------------------------------------------
Write-Section '8. Web build'

if (-not $needWeb) {
    Add-Result -Name 'Web production build' -Status 'SKIPPED' -Detail 'not required by the selected profile'
}
elseif ($SkipWebBuild) {
    Add-Result -Name 'Web production build' -Status 'SKIPPED' -Detail '-SkipWebBuild was requested'
}
elseif (-not $pubResolved) {
    Add-Result -Name 'Web production build' -Status 'SKIPPED' -Detail 'packages did not resolve'
}
elseif ($null -eq $dartVersion) {
    Add-Result -Name 'Web production build' -Status 'SKIPPED' -Detail 'Dart SDK unavailable'
}
else {
    $buildScript = Join-Path $webDir 'tool\build_release.ps1'
    $buildOk = $false
    if (Test-Path -LiteralPath $buildScript) {
        Write-Host '          running fyp_jaspr_web/tool/build_release.ps1 ...' -ForegroundColor DarkGray
        try {
            & $buildScript
            if ($LASTEXITCODE -eq 0 -or $null -eq $LASTEXITCODE) { $buildOk = Test-Path -LiteralPath $distIndex }
        }
        catch {
            Write-Host ('          {0}' -f $_.Exception.Message) -ForegroundColor DarkGray
        }
    }
    if (-not $buildOk) {
        Write-Host '          falling back to `dart run jaspr_cli:jaspr build` ...' -ForegroundColor DarkGray
        $code = Invoke-NativeStream -FilePath $dartExe `
            -ArgumentList @('run', 'jaspr_cli:jaspr', 'build') -WorkingDirectory $webDir
        if ($code -eq 0) { $buildOk = Test-Path -LiteralPath $distIndex }
    }
    if ($buildOk) {
        Add-Result -Name 'Web production build' -Status 'COMPLETED' -Detail 'fyp_jaspr_web/build/jaspr/index.html produced'
    }
    else {
        Add-Result -Name 'Web production build' -Status 'FAILED' `
            -Detail 'the build did not produce fyp_jaspr_web/build/jaspr/index.html' `
            -Action 'Run `dart run jaspr_cli:jaspr build` in fyp_jaspr_web and read the compiler output.'
    }
}

# ---------------------------------------------------------------------------
# 9. Android toolchain (mobile profiles only, never fatal)
# ---------------------------------------------------------------------------
if ($needMobile) {
    Write-Section '9. Android toolchain'

    $sdkRoot = $env:ANDROID_HOME
    if ([string]::IsNullOrWhiteSpace($sdkRoot)) { $sdkRoot = $env:ANDROID_SDK_ROOT }
    if ([string]::IsNullOrWhiteSpace($sdkRoot)) {
        $candidate = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
        if (Test-Path -LiteralPath $candidate) { $sdkRoot = $candidate }
    }

    if ([string]::IsNullOrWhiteSpace($sdkRoot) -or -not (Test-Path -LiteralPath $sdkRoot)) {
        Add-Result -Name 'Android SDK' -Status 'MISSING' `
            -Detail 'ANDROID_HOME / ANDROID_SDK_ROOT is unset and %LOCALAPPDATA%\Android\Sdk does not exist' `
            -Action 'Install Android Studio or the command-line tools, then set ANDROID_HOME. See INSTALLATION.md.'
    }
    else {
        Add-Result -Name 'Android SDK' -Status 'COMPLETED' -Detail $sdkRoot
        $adbCandidate = Join-Path $sdkRoot 'platform-tools\adb.exe'
        if (Test-Path -LiteralPath $adbCandidate) {
            $probe = Invoke-NativeCapture -FilePath $adbCandidate -ArgumentList @('version')
            Add-Result -Name 'Android platform-tools' -Status 'COMPLETED' -Detail (Get-FirstLine $probe.Output)
        }
        else {
            Add-Result -Name 'Android platform-tools' -Status 'MISSING' `
                -Detail ('adb not found at {0}' -f $adbCandidate) `
                -Action 'Install "Android SDK Platform-Tools" in the SDK Manager.'
        }
    }
}

# ---------------------------------------------------------------------------
# 10. Summary
# ---------------------------------------------------------------------------
$counts = @{}
foreach ($result in $results) {
    if ($counts.ContainsKey($result.Status)) { $counts[$result.Status] = $counts[$result.Status] + 1 }
    else { $counts[$result.Status] = 1 }
}

$failed = 0
$pending = 0
if ($counts.ContainsKey('FAILED')) { $failed = $counts['FAILED'] }
if ($counts.ContainsKey('PENDING')) { $pending = $counts['PENDING'] }
if ($counts.ContainsKey('MISSING')) { $pending = $pending + $counts['MISSING'] }

$exitCode = 0
if ($failed -gt 0) { $exitCode = 1 }
elseif ($pending -gt 0) { $exitCode = 3 }

Write-Host ''
Write-Host 'Summary' -ForegroundColor White
foreach ($status in @('COMPLETED', 'SKIPPED', 'PENDING', 'MISSING', 'FAILED')) {
    if ($counts.ContainsKey($status)) {
        Write-Host ('  {0,-9} {1}' -f $status, $counts[$status]) -ForegroundColor DarkGray
    }
}

Write-Host ''
if ($exitCode -eq 0) {
    Write-Host 'Installation complete.' -ForegroundColor Green
    Write-Host 'Next: .\verify-installation.ps1   then   .\run-sitewise.ps1' -ForegroundColor Green
}
elseif ($exitCode -eq 3) {
    Write-Host 'Installation completed, but operator action is still required:' -ForegroundColor Yellow
    foreach ($result in $results) {
        if ($result.Status -eq 'PENDING' -or $result.Status -eq 'MISSING') {
            if ($result.Action -ne '') { Write-Host ('  - {0}: {1}' -f $result.Name, $result.Action) -ForegroundColor Yellow }
        }
    }
    Write-Host 'Re-run this installer after completing those steps.' -ForegroundColor Yellow
}
else {
    Write-Host 'Installation failed. Fix the FAILED steps above and re-run.' -ForegroundColor Red
}

if ($ReportPath -ne '') {
    $report = [pscustomobject]@{
        generated_at   = (Get-Date).ToString('o')
        repository     = $root
        profile        = $Profile
        skip_web_build = [bool]$SkipWebBuild
        dev_extras     = [bool]$needDevDeps
        exit_code      = $exitCode
        counts         = $counts
        steps          = @($results)
    }
    try {
        $directory = Split-Path -Parent $ReportPath
        if (-not [string]::IsNullOrWhiteSpace($directory) -and -not (Test-Path -LiteralPath $directory)) {
            New-Item -ItemType Directory -Path $directory -Force | Out-Null
        }
        $report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
        Write-Host ('Report written: {0}' -f $ReportPath) -ForegroundColor DarkGray
    }
    catch {
        Write-Host ('WARNING: could not write the report: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
    }
}

exit $exitCode
