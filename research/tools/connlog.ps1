# Log Game.exe TCP connections and UDP endpoints every 2 seconds (new entries only) to a CSV.
# Usage: powershell -ExecutionPolicy Bypass -File connlog.ps1 -Out <csv path>
param([Parameter(Mandatory)][string]$Out)
if (-not (Test-Path $Out)) { 'time,pid,proto,local,remote,state' | Out-File $Out -Encoding utf8 }
$seen = @{}
while ($true) {
    $procs = Get-Process -Name Game -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        $t = Get-Date -Format s
        foreach ($c in (Get-NetTCPConnection -OwningProcess $p.Id -ErrorAction SilentlyContinue)) {
            $k = "tcp|$($c.LocalPort)|$($c.RemoteAddress):$($c.RemotePort)|$($c.State)"
            if (-not $seen[$k]) { $seen[$k] = 1; "$t,$($p.Id),tcp,$($c.LocalAddress):$($c.LocalPort),$($c.RemoteAddress):$($c.RemotePort),$($c.State)" | Out-File $Out -Append -Encoding utf8 }
        }
        foreach ($u in (Get-NetUDPEndpoint -OwningProcess $p.Id -ErrorAction SilentlyContinue)) {
            $k = "udp|$($u.LocalAddress):$($u.LocalPort)"
            if (-not $seen[$k]) { $seen[$k] = 1; "$t,$($p.Id),udp,$($u.LocalAddress):$($u.LocalPort),," | Out-File $Out -Append -Encoding utf8 }
        }
    }
    Start-Sleep -Seconds 2
}
