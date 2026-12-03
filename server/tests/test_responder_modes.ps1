# No-admin check of the offline responder: starts mitmdump with the same modes as play_offline.ps1 on 127.0.0.1,
# reaches each SDK port the way the login SDK will (curl --resolve instead of the hosts file), then stops it.
. (Join-Path $PSScriptRoot '..\offline_common.ps1')
$mitm = (Get-Command mitmdump -ErrorAction SilentlyContinue).Source
if (-not $mitm) { $mitm = Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Python\Python313\Scripts\mitmdump.exe' }
$modes = @('--mode', 'socks5@18888')
foreach ($sp in $SnowpeakSdkPorts) { $h = if ($sp -eq 893) { $SnowpeakNames.sdk_data } else { $SnowpeakNames.sdk }; $modes += @('--mode', "reverse:https://${h}:$sp@$sp") }
$log = Join-Path $env:TEMP 'snowpeak_responder_test.log'
$env:SNOWPEAK_DATA = Join-Path $env:TEMP ('snowpeak_test_' + [guid]::NewGuid())   # never touch real server data
$p = Start-Process $mitm -ArgumentList (@('--listen-host', '127.0.0.1') + $modes + @('--set', 'connection_strategy=lazy', '--set', 'ssl_insecure=true',
     '-s', "`"$(Join-Path $PSScriptRoot '..\sdk_addon.py')`"")) -RedirectStandardOutput $log -WindowStyle Hidden -PassThru
$curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$fails = 0
try {
    Start-Sleep 6
    $sdk = $SnowpeakNames.sdk; $ch = $SnowpeakNames.channel
    foreach ($t in @(@(443, $sdk, "/$ch/config"), @(18443, $sdk, '/getGameConfig'),
                     @(31443, $sdk, '/data/report/v3'), @(13443, $sdk, "/$ch/getIpArea"),
                     @(893, $SnowpeakNames.sdk_data, '/bisdk/batchpush'))) {
        $r = & $curl -s -k --max-time 8 --resolve "$($t[1]):$($t[0]):127.0.0.1" -X POST -d '{}' "https://$($t[1]):$($t[0])$($t[2])"
        $ok = [bool]$r; if (-not $ok) { $fails++ }
        Write-Host ("{0} https://{1}:{2}{3} -> {4}" -f $(if ($ok) {'PASS'} else {'FAIL'}), $t[1], $t[0], $t[2], $(if ($r) { $r.Substring(0, [Math]::Min(80, $r.Length)) } else { 'no answer' }))
    }
    $g = & $curl -s -k --max-time 8 --resolve "${sdk}:443:127.0.0.1" -X POST -H 'Content-Type: application/json' `
         -d '{"thirdPartyType":"guest","deviceId":"responder-selftest"}' "https://$sdk/$ch/login"
    Write-Host "guest login (local account) -> $($g.Substring(0, [Math]::Min(80, $g.Length)))"
} finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 1
    Write-Host ("responder stopped; listening ports left: {0}" -f @(Get-NetTCPConnection -LocalPort (@(18888) + $SnowpeakSdkPorts) -State Listen -ErrorAction SilentlyContinue).Count)
    Write-Host $(if ($fails) { "FAILED $fails" } else { 'ALL PASSED' })
}
