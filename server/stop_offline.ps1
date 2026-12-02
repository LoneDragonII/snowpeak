# Emergency cleanup (run as admin via Stop-Offline.bat): stops everything Snowpeak may have started, removes the
# hosts-file lines, and shows that nothing is left.
. (Join-Path $PSScriptRoot 'offline_common.ps1')
$null = Clear-SnowpeakLeftovers
Get-Process windows-redirector -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
$hostsMsg = 'not present'
if (Test-SnowpeakHostsPresent) {
    if (Test-SnowpeakAdmin) { Remove-SnowpeakHosts | Out-Null; $hostsMsg = 'removed' } else { $hostsMsg = 'STILL PRESENT (run Stop-Offline.bat as administrator)' }
}
Start-Sleep 1
Write-Host '--- check ---'
$p = @(Get-Process mitmdump, windows-redirector -ErrorAction SilentlyContinue)
$l = @(Get-NetTCPConnection -LocalPort (@(5200, 18888) + $SnowpeakSdkPorts) -State Listen -ErrorAction SilentlyContinue)
$i = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
Write-Host "Snowpeak processes left: $($p.Count)"
Write-Host "Snowpeak local ports listening: $($l.Count)"
Write-Host "Snowpeak hosts-file lines: $hostsMsg"
Write-Host "System proxy enabled: $([bool]$i.ProxyEnable)"
$fw = @(Get-NetFirewallRule -DisplayName "$SnowpeakFirewallRule*" -ErrorAction SilentlyContinue)
Write-Host "Firewall rules blocking the offline copy from the internet: $($fw.Count) (kept on purpose)"
netsh winhttp show proxy | Select-String 'Direct|Proxy Server'
if ($p.Count -eq 0 -and $l.Count -eq 0 -and -not (Test-SnowpeakHostsPresent)) { Write-Host 'OK: nothing from Snowpeak is running.' }
else { Write-Host 'Something is still active: run this again as administrator, or reboot.' }
