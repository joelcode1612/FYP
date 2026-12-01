<#
SiteWise port health debug monitor (live terminal).

Shows, refreshed every 2 seconds:
  - TCP state (Listen/Bound) + owning process for the unified port 8090
    and the profile server port 8093
  - HTTP health endpoint status + body for each reachable port

Run from the FYP project root:
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Watch-SiteWise-Debug.ps1
Optional different ports:
  .\Watch-SiteWise-Debug.ps1 -Ports 8090,8099

Press Ctrl+C (or close the window) to stop. Nothing is modified; read-only.
#>
[CmdletBinding()]
param(
    # 8090 = unified SiteWise (run-sitewise), 8093 = pg18 profile server.
    [int[]]$Ports = @(8090, 8093),
    [int]$IntervalSeconds = 2
)
$ErrorActionPreference = 'Continue'

function Get-Snapshot {
    foreach ($port in $Ports) {
        $conn = Get-NetTCPConnection -LocalPort $port -State Listen, Bound -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($conn) {
            $procName = try {
                $p = Get-Process -Id $conn.OwningProcess -ErrorAction Stop
                '{0} (PID {1}, started {2:HH:mm:ss})' -f $p.ProcessName, $p.Id, $p.StartTime
            } catch { "PID $($conn.OwningProcess) (process gone?)" }
            $stateLine = '{0,-6} {1,-9} owner: {2}' -f $port, $conn.State, $procName
        } else {
            $stateLine = '{0,-6} FREE (nothing listening or bound)' -f $port
        }

        $httpLine = '        http://127.0.0.1:{0}/health ...' -f $port
        try {
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$port/health" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
            $sw.Stop()
            $body = ($resp.Content | Out-String).Trim()
            if ($body.Length -gt 60) { $body = $body.Substring(0, 60) + '...' }
            $httpLine = '        /health -> {0} in {1} ms   body: {2}' -f $resp.StatusCode, $sw.ElapsedMilliseconds, $body
        } catch {
            $reason = $_.Exception.Message
            if ($reason.Length -gt 70) { $reason = $reason.Substring(0, 70) + '...' }
            $httpLine = '        /health -> UNREACHABLE  ({0})' -f $reason
        }

        $color = if ($conn -and $httpLine -match '/health -> 200') {
            'Green'
        } elseif ($conn) {
            'Yellow'   # bound but health not OK
        } else {
            'DarkGray' # port free
        }
        [pscustomobject]@{ Line = $stateLine; Http = $httpLine; Color = $color }
    }
}

Clear-Host
Write-Host 'SiteWise port health debug monitor - Ctrl+C to stop' -ForegroundColor Cyan
Write-Host ''

while ($true) {
    $snap = Get-Snapshot
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Write-Host "== $stamp ==" -ForegroundColor White
    foreach ($item in $snap) {
        Write-Host $item.Line -ForegroundColor $item.Color
        Write-Host $item.Http -ForegroundColor $item.Color
        Write-Host ''
    }
    Start-Sleep -Seconds $IntervalSeconds
}
