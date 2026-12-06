# Starts two instances of the portable bot PPSSPP (minimized, muted, no game loaded),
# checks each instance's debugger port and instance id, then closes both.
# Waits until enough RAM is free first (2 heavy jobs need > 4.5 GB).
param([int]$WaitMinutes = 30, [double]$NeedGB = 4.5)

$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))  # ...\work
$pp   = Join-Path $root "tools\ppsspp"
$exe  = Join-Path $pp "PPSSPPWindows64.exe"
$out  = Join-Path $root "re\notes\two-instance-check.txt"
$logs = Join-Path $pp "logs"
New-Item -ItemType Directory -Force $logs | Out-Null

function FreeGB { (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB }
$deadline = (Get-Date).AddMinutes($WaitMinutes)
while ((FreeGB) -lt $NeedGB) {
    if ((Get-Date) -gt $deadline) { "SKIPPED: free RAM stayed below $NeedGB GB for $WaitMinutes min (last {0:N2} GB)" -f (FreeGB) | Set-Content $out; exit 2 }
    Start-Sleep -Seconds 20
}

$procs = @()
$report = @("two-instance check $(Get-Date -Format s)", ("free RAM at start: {0:N2} GB" -f (FreeGB)))
try {
    foreach ($n in 1, 2) {
        $log = Join-Path $logs "instance-$n.log"
        Remove-Item $log -ErrorAction SilentlyContinue
        $a = @("--appendconfig=$(Join-Path $pp "instances\instance-$n.ini")", "--windowed", "--log=$log", "--loglevel=4")
        $procs += Start-Process -FilePath $exe -ArgumentList $a -WindowStyle Minimized -PassThru
        Start-Sleep -Seconds 6
    }
    Start-Sleep -Seconds 10
    foreach ($n in 1, 2) {
        $port = 45000 + $n
        $p = $procs[$n - 1]
        $alive = -not $p.HasExited
        $listening = [bool](Get-NetTCPConnection -State Listen -LocalPort $port -OwningProcess $p.Id -ErrorAction SilentlyContinue)
        $http = try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$port/").StatusCode } catch { "err: $($_.Exception.Message)" }
        $lines = if (Test-Path (Join-Path $logs "instance-$n.log")) { Select-String (Join-Path $logs "instance-$n.log") -Pattern "instance|PPSSPP_ID|Secondary|web server|Listening|LocalHost IP|adhoc" | Select-Object -First 8 | ForEach-Object { "    " + $_.Line.Trim() } } else { @("    (no log)") }
        $report += "instance $n pid $($p.Id): alive=$alive debugger-port $port listening=$listening http=$http"
        $report += $lines
    }
} finally {
    foreach ($p in $procs) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
    $report += "closed pids: $(($procs | ForEach-Object Id) -join ', ')"
    $report | Set-Content $out
}
