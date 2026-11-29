#Requires -Version 5.1
<#
.SYNOPSIS
    Code review gate for SiteWise - implements docs/13_CODE_REVIEW_STANDARD_AND_PROCESS.md sec 7.

.DESCRIPTION
    L0  Static bans with two-sided ratchets (no database required, < 5 s).
    L1  Architectural guard tests (pure AST, no database required).

    Exit codes (sec 7 "Gate exit semantics"):
        0   all runnable layers green
        10  L0 violation not present in the baseline (or a baseline entry is now clean)
        11  L1 architecture guard failed
        12  gate could not run (missing tool / missing baseline) -- NOT a pass

.PARAMETER UpdateBaseline
    Rewrite scripts/review-baseline.json from the current tree. Use only when
    accepting a new violation under the waiver policy (docs/13 sec 8): dated entry,
    named owner, 90-day expiry, linked register entry.

.PARAMETER SkipTests
    L0 only. Intended for a pre-commit hook, which must stay fast.

.EXAMPLE
    ./scripts/review-gate.ps1
    ./scripts/review-gate.ps1 -SkipTests
    ./scripts/review-gate.ps1 -UpdateBaseline
#>
[CmdletBinding()]
param(
    [switch]$UpdateBaseline,
    [switch]$SkipTests,
    [string]$BaselinePath
)

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
if (-not $Root) { $Root = (Get-Location).Path }
$Root = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\', '/')

if (-not $BaselinePath) {
    $BaselinePath = Join-Path $PSScriptRoot 'review-baseline.json'
}

# ---------------------------------------------------------------------------
# Checks. Each is a ratchet: the baseline records today's accepted offenders,
# and the gate fails both on a NEW offender and on a baseline entry that has
# since been cleaned (the second assertion is what stops the baseline rotting).
# ---------------------------------------------------------------------------
$Checks = @(
    @{
        Id      = 'R1'
        Name    = 'ORM / session / repository access in the API layer'
        Doc     = 'docs/12 sec 7.2.1, sec 8.2 Rule 1'
        Dirs    = @('backend/src/sitewise/api/v1')
        Ext     = '*.py'
        Pattern = '(from\s+(sqlmodel|sqlalchemy)|sitewise\.db\.models|sitewise\.repositories|Depends\(get_(analytics_)?db\)|session\.(exec|execute)\()'
    },
    @{
        Id      = 'R2'
        Name    = 'Handler returns an untyped dict'
        Doc     = 'docs/12 sec 7.2.4'
        Dirs    = @('backend/src/sitewise/api/v1')
        Ext     = '*.py'
        Pattern = '->\s*dict'
    },
    @{
        Id      = 'R3'
        Name    = 'Scoring / rating / permission logic in the shared Dart data layer'
        Doc     = 'docs/12 sec 7.3.5'
        Dirs    = @('shared_logic/lib/src/data/repositories')
        Ext     = '*.dart'
        Pattern = '(_rating|_competitionRating|_populationRating|can_administer|threshold)'
    },
    @{
        Id         = 'R4'
        Name       = 'Transport client used directly in a UI tree'
        Doc        = 'docs/12 sec 7.3.6, sec 8.2 Rule 4'
        Dirs       = @(
            'fyp_jaspr_web/lib/features',
            'fyp_mobile_app/lib/presentation'
        )
        Ext        = '*.dart'
        # The Jaspr app moved from lib/pages|components to a feature-sliced
        # layout (lib/features/<feature>/presentation/...). docs/12 sec 8.2 still
        # greps the old paths and therefore reports a false clean.
        PathFilter = 'presentation/'
        Pattern    = '(WebAuth\.|HttpClient\(|http\.Client\(|IOClient\(|package:http)'
    }
)

function Get-RelativePath([string]$FullName) {
    return $FullName.Substring($Root.Length).TrimStart('\', '/').Replace('\', '/')
}

function Get-OffendersForDir([string]$Pattern, [string]$RelativeDir, [string]$Ext, [string]$PathFilter) {
    $path = Join-Path $Root $RelativeDir
    if (-not (Test-Path -LiteralPath $path)) { return @() }

    $files = @(Get-ChildItem -LiteralPath $path -Recurse -File -Filter $Ext -ErrorAction SilentlyContinue)

    $found = @()
    foreach ($f in $files) {
        $rel = Get-RelativePath $f.FullName
        if ($PathFilter -and ($rel -notmatch $PathFilter)) { continue }
        $hits = @(Select-String -LiteralPath $f.FullName -Pattern $Pattern -ErrorAction SilentlyContinue)
        if ($hits.Count -gt 0) { $found += $rel }
    }
    return $found
}

function Get-CheckOffenders($Check) {
    $all = @()
    foreach ($dir in $Check.Dirs) {
        $all += Get-OffendersForDir -Pattern $Check.Pattern -RelativeDir $dir -Ext $Check.Ext -PathFilter $Check.PathFilter
    }
    return @($all | Sort-Object -Unique)
}

# ---------------------------------------------------------------------------
# Collect current state
# ---------------------------------------------------------------------------
$current = @{}
foreach ($check in $Checks) {
    $current[$check.Id] = @(Get-CheckOffenders $check)
}

if ($UpdateBaseline) {
    $payload = [ordered]@{
        generated = (Get-Date -Format 'yyyy-MM-dd')
        note      = 'Accepted pre-existing violations. Each entry needs an owner and a 90-day expiry (docs/13 sec 8).'
        checks    = [ordered]@{}
    }
    foreach ($check in $Checks) { $payload.checks[$check.Id] = @($current[$check.Id]) }
    $json = $payload | ConvertTo-Json -Depth 6
    Set-Content -LiteralPath $BaselinePath -Value $json -Encoding utf8
    Write-Host "Baseline written to $BaselinePath" -ForegroundColor Yellow
    foreach ($check in $Checks) {
        Write-Host ("  {0}: {1} accepted" -f $check.Id, @($current[$check.Id]).Count)
    }
    exit 0
}

if (-not (Test-Path -LiteralPath $BaselinePath)) {
    Write-Host "GATE COULD NOT RUN: no baseline at $BaselinePath" -ForegroundColor Red
    Write-Host "Run: ./scripts/review-gate.ps1 -UpdateBaseline" -ForegroundColor Yellow
    exit 12
}

$baseline = Get-Content -LiteralPath $BaselinePath -Raw | ConvertFrom-Json

# ---------------------------------------------------------------------------
# L0
# ---------------------------------------------------------------------------
Write-Host ''
Write-Host "L0  static bans (ratcheted)" -ForegroundColor Cyan

$l0Failed = $false
foreach ($check in $Checks) {
    $accepted = @()
    if ($baseline.checks.PSObject.Properties.Name -contains $check.Id) {
        $accepted = @($baseline.checks.($check.Id))
    }

    $now     = @($current[$check.Id])
    $new     = @($now | Where-Object { $accepted -notcontains $_ })
    $cleaned = @($accepted | Where-Object { $now -notcontains $_ })

    $status = 'PASS'
    if ($new.Count -gt 0 -or $cleaned.Count -gt 0) { $status = 'FAIL'; $l0Failed = $true }

    $colour = 'Green'
    if ($status -eq 'FAIL') { $colour = 'Red' }
    Write-Host ("  [{0}] {1}  {2}" -f $status, $check.Id, $check.Name) -ForegroundColor $colour

    foreach ($n in $new) {
        Write-Host ("        NEW VIOLATION: {0}" -f $n) -ForegroundColor Red
        Write-Host ("        rule: {0}" -f $check.Doc) -ForegroundColor DarkGray
    }
    foreach ($c in $cleaned) {
        Write-Host ("        NOW CLEAN, remove from baseline: {0}" -f $c) -ForegroundColor Yellow
    }
}

if ($l0Failed) {
    Write-Host ''
    Write-Host "L0 failed. Fix the violation, or accept it under the waiver policy (docs/13 sec 8)" -ForegroundColor Red
    Write-Host 'and re-run with -UpdateBaseline.' -ForegroundColor Red
    exit 10
}

if ($SkipTests) {
    Write-Host ''
    Write-Host "L1  skipped (-SkipTests)" -ForegroundColor DarkGray
    Write-Host "GATE PASSED (L0 only)" -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------------------
# L1
# ---------------------------------------------------------------------------
Write-Host ''
Write-Host "L1  architectural guard tests" -ForegroundColor Cyan

$backend = Join-Path $Root 'backend'
$python  = Join-Path $backend '.venv/Scripts/python.exe'

if (-not (Test-Path -LiteralPath $python)) {
    Write-Host "GATE COULD NOT RUN: no interpreter at $python" -ForegroundColor Red
    exit 12
}

# The 16 guards in tests/test_architecture.py are pure AST/regex over source
# files and issue no SQL. The session fixture in tests/conftest.py:196 still
# demands a database identity before collecting anything, so an AST-only run
# has to acknowledge the override. This is the documented workaround in
# docs/13 sec 7 L1 -- remove it once those tests carry a no_db marker.
Write-Host '  WARN  running with SITEWISE_TEST_ISOLATION=off (AST-only; no SQL is issued)' -ForegroundColor DarkYellow

Push-Location -LiteralPath $backend
try {
    $previous = $env:SITEWISE_TEST_ISOLATION
    $env:SITEWISE_TEST_ISOLATION = 'off'
    & $python -m pytest tests/test_architecture.py -q --no-header -p no:cacheprovider
    $testExit = $LASTEXITCODE
    if ($null -eq $previous) { Remove-Item Env:SITEWISE_TEST_ISOLATION -ErrorAction SilentlyContinue }
    else { $env:SITEWISE_TEST_ISOLATION = $previous }
}
finally {
    Pop-Location
}

if ($testExit -ne 0) {
    Write-Host ''
    Write-Host ("L1 failed (pytest exit {0})" -f $testExit) -ForegroundColor Red
    exit 11
}

Write-Host ''
Write-Host "GATE PASSED" -ForegroundColor Green
exit 0
