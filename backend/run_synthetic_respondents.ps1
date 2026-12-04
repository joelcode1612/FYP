param([switch]$Execute)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$arguments = @(
  'simulate_dynamic_cq_respondents_fixed.py',
  '--run-id', 'b41300e7-7c71-5079-a8ec-a18e3f0c2c30',
  '--campaign-id', 'a8cf9ac8-0c11-561a-810d-e58b363ee0e4',
  '--release-id', 'd90251ff-b774-5da4-b4d3-0d13dc6af226',
  '--manifest-hash', 'f42e19f0e034406a3b1509a7aa391907041258ddc6bebb40fa231d285243931c',
  '--target', '60', '--workers', '5', '--login', '--login-method', 'browser'
)
if ($Execute) { $arguments += '--execute' } else { $arguments += '--check-auth' }
& $pythonPath @arguments
if ($LASTEXITCODE -ne 0) {
  Write-Host 'Stopped. See the specific sign-in/API error above. No authentication bypass was attempted.' -ForegroundColor Yellow
  exit $LASTEXITCODE
}
