<#
.SYNOPSIS
    Stops the SiteWise application server started by run-sitewise.ps1.

.DESCRIPTION
    Terminates only the FastAPI/uvicorn process that serves this checkout. A
    process is stopped only when BOTH conditions hold:

      1. its command line contains `sitewise.main:app` (the application entry
         point), and
      2. its executable or command line references this repository root.

    Every other python.exe, node.exe, java.exe, dart.exe or postgres.exe process
    is left untouched. PostgreSQL is never stopped: it is an external service,
    not part of the application launcher.

    A SiteWise server belonging to a DIFFERENT checkout is reported and left
    running, because stopping it would affect a workspace this script does not
    own.

    If nothing matches, the script reports that SiteWise is already stopped and
    exits successfully.

.PARAMETER DryRun
    List what would be stopped without stopping anything.

.EXAMPLE
    .\stop-sitewise.ps1

.EXAMPLE
    .\stop-sitewise.ps1 -DryRun

.NOTES
    Exit codes
      0  SiteWise is stopped (or was already stopped)
      1  a matched SiteWise process could not be stopped
#>
#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($root)) {
    $root = Split-Path -Parent $MyInvocation.MyCommand.Path
}
$root = (Resolve-Path -LiteralPath $root).Path
$venvPrefix = Join-Path $root 'backend\.venv'

function Test-PathUnder {
    param([string]$Candidate, [string]$Prefix)
    if ([string]::IsNullOrWhiteSpace($Candidate)) { return $false }
    return $Candidate.IndexOf($Prefix, [System.StringComparison]::OrdinalIgnoreCase) -ge 0
}

Write-Host ''
Write-Host 'SiteWise shutdown' -ForegroundColor White
Write-Host ('  repository : {0}' -f $root) -ForegroundColor DarkGray

if ($DryRun) {
    Write-Host '  mode       : dry run (nothing will be stopped)' -ForegroundColor Yellow
}

# Enumerate python processes once. CIM exposes the command line, which is the
# only reliable way to tell the application server apart from an unrelated
# Python process.
$candidates = @()
try {
    $candidates = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" -ErrorAction Stop)
}
catch {
    Write-Host ('ERROR: cannot enumerate processes: {0}' -f $_.Exception.Message) -ForegroundColor Red
    Write-Host '       Run this script in an elevated PowerShell window if access is denied.' -ForegroundColor Yellow
    exit 1
}

$owned = @()
$foreign = @()
foreach ($process in $candidates) {
    $commandLine = [string]$process.CommandLine
    if ($commandLine -notmatch 'sitewise\.main:app') { continue }

    $executable = [string]$process.ExecutablePath
    $belongsToThisCheckout = (Test-PathUnder -Candidate $executable -Prefix $venvPrefix) -or
                             (Test-PathUnder -Candidate $commandLine -Prefix $root)
    if ($belongsToThisCheckout) {
        $owned += $process
    }
    else {
        $foreign += $process
    }
}

if ($foreign.Count -gt 0) {
    foreach ($process in $foreign) {
        Write-Host ('  NOT STOPPING PID {0}: sitewise.main:app outside this repository' -f $process.ProcessId) -ForegroundColor Yellow
    }
}

if ($owned.Count -eq 0) {
    if ($foreign.Count -gt 0) {
        Write-Host 'No SiteWise server for this checkout is running.' -ForegroundColor Green
    }
    else {
        Write-Host 'SiteWise is already stopped.' -ForegroundColor Green
    }
    exit 0
}

$failures = 0
foreach ($process in $owned) {
    $pidValue = [int]$process.ProcessId
    $display = 'PID {0}' -f $pidValue
    if ($DryRun) {
        Write-Host ('  would stop {0} (sitewise.main:app)' -f $display) -ForegroundColor Yellow
        continue
    }
    try {
        Stop-Process -Id $pidValue -ErrorAction Stop
        # Confirm the process really exited instead of reporting a request that
        # may have been ignored.
        $exited = $false
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            if ($null -eq (Get-Process -Id $pidValue -ErrorAction SilentlyContinue)) {
                $exited = $true
                break
            }
            Start-Sleep -Milliseconds 250
        }
        if ($exited) {
            Write-Host ('  stopped {0}' -f $display) -ForegroundColor Green
        }
        else {
            Write-Host ('  WARNING: {0} is still running after the stop request' -f $display) -ForegroundColor Yellow
            $failures = $failures + 1
        }
    }
    catch {
        Write-Host ('  FAILED to stop {0}: {1}' -f $display, $_.Exception.Message) -ForegroundColor Red
        $failures = $failures + 1
    }
}

Write-Host ''
if ($DryRun) {
    Write-Host ('Dry run complete: {0} process(es) would be stopped.' -f $owned.Count) -ForegroundColor Yellow
    exit 0
}
if ($failures -gt 0) {
    Write-Host ('{0} process(es) could not be stopped.' -f $failures) -ForegroundColor Red
    exit 1
}
Write-Host 'SiteWise stopped. PostgreSQL was not touched.' -ForegroundColor Green
exit 0
