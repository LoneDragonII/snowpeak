# Play the game fully offline (works with every network adapter disabled). Started by Snowpeak.bat (quiet) or server\Play-Offline.bat (console).
#
#   server\Play-Offline.bat            start the local server + responder, launch the game, clean up when the game closes
#   server\Play-Offline.bat -DryRun    start everything, self-test it, clean up (does not launch the game)
#
# What it does, all on this PC (127.0.0.1) only:
#  - gameserver.py on 127.0.0.1:5200 (the game connects there because our server list says so).
#  - mitmproxy + sdk_addon.py answer every web request locally and never connect anywhere:
#      * as a SOCKS5 proxy on 127.0.0.1:18888, used by the game's own HTTP library via ALL_PROXY (game process only);
#      * as TLS listeners on 127.0.0.1:443/18443/31443/13443/893 for the login SDK, which ignores proxies.
#  - The SDK's host names (offline_common.ps1) are pointed at 127.0.0.1 with tagged lines in the hosts file, because
#    with no network there is no DNS. This is the only system change, and it is undone in the finally block (game exit,
#    Ctrl+C, any error). Stop-Offline.bat also removes it.
# Logs: server\logs\<timestamp>\ (play.log, gameserver.log, responder.log).
param(
    [string]$Game = (Join-Path $PSScriptRoot '..\work\v36_run'),
    [string]$UserDir = (Join-Path $PSScriptRoot 'data\client_userdir'),
    [int]$Port = 5200,
    [int]$ProxyPort = 18888,
    [switch]$DryRun,
    [switch]$Elevated,          # set by the self-elevation below
    [switch]$ShowElevation,     # print the elevation command instead of running it (testing)
    [string]$LogDir = '',
    [switch]$Quiet,             # no console window: progress goes to the splash (snowpeak.ps1 / Snowpeak.bat)
    [string]$StatusFile = ''    # the splash window's status file
)
$ErrorActionPreference = 'Stop'
$Game = [IO.Path]::GetFullPath($Game); $UserDir = [IO.Path]::GetFullPath($UserDir)
. (Join-Path $PSScriptRoot 'offline_common.ps1')
Disable-SnowpeakQuickEdit
if (-not $LogDir) { $LogDir = Join-Path $PSScriptRoot ("logs\" + (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss')) }
$logDir = $LogDir
New-Item -ItemType Directory -Force $logDir, $UserDir | Out-Null
$log = Join-Path $logDir 'play.log'
$script:problem = $false
function Log($m) { $line = "$(Get-Date -Format 'HH:mm:ss') $m"; Write-Host $line; Add-Content $log $line; if ($m -match '^(ERROR|WARNING)') { $script:problem = $true } }
function Status($m) { if ($StatusFile) { try { Set-Content -LiteralPath $StatusFile -Value $m -Encoding UTF8 } catch {} } }

# ---- self-elevation: the hosts-file step needs admin. Relaunch this same file elevated, with absolute paths
#      (an elevated window starts in C:\Windows\System32); that window closes by itself after the cleanup and stays
#      open only after an error or a warning, or a dry run.
if (-not (Test-SnowpeakAdmin)) {
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass') + $(if ($Quiet) { @('-WindowStyle', 'Hidden') } else { @() }) +
               @('-File', "`"$PSCommandPath`"",
                 '-Game', "`"$Game`"", '-UserDir', "`"$UserDir`"", '-Port', $Port, '-ProxyPort', $ProxyPort,
                 '-LogDir', "`"$logDir`"", '-Elevated')
    if ($DryRun) { $argList += '-DryRun' }
    if ($Quiet) { $argList += '-Quiet'; if ($StatusFile) { $argList += @('-StatusFile', "`"$StatusFile`"") } }
    Log "asking Windows for administrator rights (needed for the hosts file)..."
    if ($ShowElevation) { Log ("elevation command: powershell " + ($argList -join ' ')); return }
    try {
        Start-Process powershell -Verb RunAs -ArgumentList $argList -WorkingDirectory $PSScriptRoot -WindowStyle $(if ($Quiet) { 'Hidden' } else { 'Normal' }) | Out-Null
        Log 'continuing in the administrator window'
    } catch {
        Log "administrator rights were not granted ($($_.Exception.Message)); nothing was started"
        Status 'Administrator rights are needed to start (for the hosts file). Nothing was started.'
    }
    return
}
Set-Location $PSScriptRoot

$procs = @()
$hostsAdded = $false
try {
    Log "Snowpeak offline ($(if ($DryRun) {'dry run'} else {'play'})), logs in $logDir"
    if (-not (Test-SnowpeakAdmin)) { throw 'needs administrator rights for the hosts file: start it with Snowpeak.bat' }
    $cleared = Clear-SnowpeakLeftovers
    if ($cleared) { Log "cleanup before start: $cleared leftover(s) from an earlier run stopped (old game copy, server, proxy or hosts lines)" }
    $exe = (Resolve-Path (Join-Path $Game 'Game\Binaries\Win64\Game.exe') -ErrorAction SilentlyContinue).Path
    if (-not $exe) { throw "Game.exe not found under $Game" }
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $py) { throw 'python not found on PATH' }
    $mitm = (Get-Command mitmdump -ErrorAction SilentlyContinue).Source
    if (-not $mitm) {
        # pip install --user puts it in <AppData>\Python\PythonXY\Scripts (any Python version)
        $cand = @(Get-ChildItem (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Python\Python*\Scripts\mitmdump.exe') -ErrorAction SilentlyContinue) +
                @(Get-ChildItem (Join-Path $env:USERPROFILE 'AppData\Roaming\Python\Python*\Scripts\mitmdump.exe') -ErrorAction SilentlyContinue) +
                @(Get-ChildItem (Join-Path (Split-Path $py) 'Scripts\mitmdump.exe') -ErrorAction SilentlyContinue)
        if ($cand) { $mitm = $cand[0].FullName } else { throw 'mitmdump not found (pip install --user mitmproxy)' }
    }
    # safety: the run copy must not be able to reach the official servers, and no other copy of the game (e.g. the
    # Steam one) may run alongside, because the hosts entries below would also affect it
    if (-not (Test-Path (Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Offline-Universal_89_P.pak'))) {
        throw 'the safety mod is missing from the run copy: run setup again (python server\tools\setup_game.py --force) or tools\build_offline_pak.py'
    }
    # second layer: Windows Firewall blocks the run copy's Game.exe from the internet (by path; local traffic to our
    # server is never filtered, the Steam copy is a different path). Refuse to play if the rules cannot be set.
    try { Set-SnowpeakFirewall $exe } catch { throw "could not add the Windows Firewall rule for the offline copy: $($_.Exception.Message)" }
    if (-not (Test-SnowpeakFirewall $exe)) { throw 'the Windows Firewall rule for the offline copy is missing' }
    if (Test-SnowpeakFirewallOn) { Log "firewall: $exe blocked from the internet (rules '$SnowpeakFirewallRule')" }
    else {
        Log 'WARNING firewall: Windows Firewall is switched off for some network type, so its rule for the offline copy has no effect there'
        if (-not $DryRun) {
            Add-Type -AssemblyName System.Windows.Forms
            [void][Windows.Forms.MessageBox]::Show("Windows Firewall is switched off for some network type, so Snowpeak's extra internet block for the offline game copy has no effect there.`n`nThe offline copy still cannot find the official servers (safety mod), so you can play; for the extra layer, switch Windows Firewall on.", 'Snowpeak')
        }
    }
    $other = Get-Process Game -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -ne $exe }
    if ($other) { throw "another copy of the game is running ($($other[0].Path)): close it first (Snowpeak never runs next to the official game)" }
    foreach ($p in @($Port, $ProxyPort) + $SnowpeakSdkPorts) {
        if (Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) { throw "port $p is already in use (run Stop-Offline.bat)" }
    }

    $settings = Join-Path $PSScriptRoot '..\research\gamedata\v36\Game\Content\Settings'
    $oldCopy = { param($names) $names | ForEach-Object { Join-Path (Split-Path $PSScriptRoot) $_ } |
                 Where-Object { Test-Path (Join-Path $_ 'Game\Content\Paks') } | Select-Object -First 1 }
    $v35 = & $oldCopy @('games\3.5', 'game_v35')
    $v14 = & $oldCopy @('games\1.4', 'game_v14')
    Log ("older copies: 3.5 " + $(if ($v35) { $v35 } else { 'not found' }) + ", 1.4 " + $(if ($v14) { $v14 } else { 'not found' }))
    # events 1-4 (their screens, stages and stories that 3.6 deleted), built once from your own 1.4 copy
    $legacy = Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Legacy-Universal_96_P.pak'
    $v36 = & $oldCopy @('games\3.6', 'game')
    if (-not $DryRun -and $v14 -and $v36 -and (Test-Path $settings) -and -not (Test-Path $legacy)) {
        Status 'Rebuilding events 1-4 from your 1.4 copy (first time only, a few minutes)...'
        $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_legacy_ui_pak.py') --v14 $v14 --v36 $v36 --settings $settings --game $Game }
        Log ("legacy pak: " + ($out | Select-Object -First 1) + " / " + ($out | Select-Object -Last 1))
    }

    Status 'Choose an event...'
    if (-not $DryRun) {     # event window: which past event is live (tools\pick_event.py; applies at login)
        $art = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_event_art.py') --game $Game }
        Log ("event pictures: " + ($art | Select-Object -Last 1))
        try { Log (& (Join-Path $PSScriptRoot 'event_picker.ps1') -Python $py) }
        catch { Log "event window failed ($($_.Exception.Message)); keeping the current event" }
        # art pak: a random login background each start + every loading picture (tools\build_art_pak.py)
        if (Test-Path $settings) {
            $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_art_pak.py') --settings $settings --game $Game }
            Log ("art: " + ($out | Select-Object -Last 1))
            # mall pak again after an update of its builder (the event pak reads the mall table)
            $mall = Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Mall-Universal_90_P.pak'
            $mallTool = Join-Path $PSScriptRoot 'tools\build_mall_pak.py'
            if ((Test-Path $mall) -and (Get-Item $mallTool).LastWriteTime -gt (Get-Item $mall).LastWriteTime) {
                $out = Invoke-SnowpeakNative { & $py $mallTool --settings $settings --game $Game }
                Log ("mall pak: " + ($out | Select-Object -Last 2 | Select-Object -First 1))
            }
            $gacha = Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Gacha-Universal_91_P.pak'
            $gachaTool = Join-Path $PSScriptRoot 'tools\build_gacha_pak.py'
            if ((Test-Path $gacha) -and (Get-Item $gachaTool).LastWriteTime -gt (Get-Item $gacha).LastWriteTime) {
                $out = Invoke-SnowpeakNative { & $py $gachaTool --settings $settings --game $Game }
                Log ("gacha pak: " + ($out | Select-Object -Last 1))
            }
            # event pak: the chosen event's content all open, on the real clock (tools\build_event_pak.py)
            Status 'Opening the chosen event...'
            $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_event_pak.py') --settings $settings --game $Game }
            foreach ($l in @($out)) { Log ("event pak: " + $l) }
            # dialogue restore pak (the lines 3.6 cut), built from your own 3.5 copy if there is one, again after an
            # update of its builder (games\3.5\ or game_v35\ = partial download with docs\v35_restore_filelist.txt, or a full 3.5 folder)
            $restore = Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Restore-Universal_95_P.pak'
            $restoreTool = Join-Path $PSScriptRoot 'tools\build_restore_pak.py'
            if ($v35 -and (-not (Test-Path $restore) -or (Get-Item $restoreTool).LastWriteTime -gt (Get-Item $restore).LastWriteTime)) {
                Status 'Restoring the cut story lines (first time only)...'
                $out = Invoke-SnowpeakNative { & $py $restoreTool --v35 $v35 --settings $settings --game $Game }
                Log ("restore pak: " + ($out | Select-Object -First 1) + " / " + ($out | Select-Object -Last 1))
            }
            # uncensor pak (outfits, pictures, scenes, dorm and gallery tables 3.6 edited), from your own 3.5 copy;
            # rebuilt only when missing or made by an older builder, removed when config.json uncensor is off
            if ($v35) {
                $uncPak = Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Uncensor-WindowsNoEditor_97_P.pak'
                $uncTool = Join-Path $PSScriptRoot 'tools\build_uncensor_pak.py'
                if (-not (Test-Path $uncPak)) { Status 'Restoring the uncensored game files (first time only, about a minute)...' }
                elseif ((Get-Item $uncTool).LastWriteTime -gt (Get-Item $uncPak).LastWriteTime) { Status 'Updating the uncensored game files (once after an update, about a minute)...' }
                $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_uncensor_pak.py') --v35 $v35 --game $Game --auto }
                Log ("uncensor pak: " + ($out | Select-Object -Last 1))
            }
            # wide art pak: the mall's older, narrower bundle pictures widened to the mall's frame (after the uncensor
            # pak, whose pictures it starts from when that is installed)
            $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_wide_art_pak.py') --game $Game --auto }
            Log ("wide art pak: " + ($out | Select-Object -Last 1))
            # AR pak (experimental): the outfits' AR mode on PC without a camera; config.json ar_on_pc
            $scripts = Join-Path (Split-Path $settings) 'Script'
            if (Test-Path $scripts) {
                $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_ar_pak.py') --scripts $scripts --game $Game --auto }
                Log ("AR pak: " + ($out | Select-Object -Last 1))
            }
            # voice pak: original / mixed / new voices (launcher window), from your own 1.4 copy if there is one
            if ($v14) {
                Status 'Setting up the voices...'
                $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'tools\build_voice_pak.py') --old $v14 --game $Game }
                foreach ($l in @($out)) { Log ("voice pak: " + $l) }
            } else {
                Log 'voice pak: no 1.4 copy (games\1.4), original voices not available'
            }
        }
    }

    Status 'Starting the local server...'
    Add-SnowpeakHosts; $hostsAdded = $true
    Log "hosts file: $($SnowpeakSdkHosts -join ', ') -> 127.0.0.1 (removed again at cleanup)"

    $env:SNOWPEAK_GS_PORT = "$Port"
    $gs = Start-Process $py -ArgumentList "`"$(Join-Path $PSScriptRoot 'gameserver.py')`"", '--host', '127.0.0.1', '--port', $Port `
          -WorkingDirectory $PSScriptRoot -RedirectStandardOutput (Join-Path $logDir 'gameserver.log') `
          -RedirectStandardError (Join-Path $logDir 'gameserver.err.log') -WindowStyle Hidden -PassThru
    $procs += $gs
    $modes = @('--mode', "socks5@$ProxyPort")
    foreach ($sp in $SnowpeakSdkPorts) {
        $h = if ($sp -eq 893) { $SnowpeakNames.sdk_data } else { $SnowpeakNames.sdk }
        $modes += @('--mode', "reverse:https://${h}:$sp@$sp")
    }
    $sdk = Start-Process $mitm -ArgumentList (@('--listen-host', '127.0.0.1') + $modes + @('--set', 'connection_strategy=lazy',
           '--set', 'ssl_insecure=true', '-s', "`"$(Join-Path $PSScriptRoot 'sdk_addon.py')`"")) `
           -RedirectStandardOutput (Join-Path $logDir 'responder.log') -RedirectStandardError (Join-Path $logDir 'responder.err.log') `
           -WindowStyle Hidden -PassThru
    $procs += $sdk
    "$($gs.Id) $($sdk.Id)" | Set-Content (Join-Path $PSScriptRoot 'data\offline.pids')

    $deadline = (Get-Date).AddSeconds(30)
    $need = @($Port, $ProxyPort) + $SnowpeakSdkPorts
    while ((Get-Date) -lt $deadline) {
        $up = @($need | Where-Object { Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $_ -State Listen -ErrorAction SilentlyContinue })
        if ($up.Count -eq $need.Count) { break }
        if ($gs.HasExited -or $sdk.HasExited) { throw 'a service exited during start-up (see gameserver.err.log / responder.err.log)' }
        Start-Sleep -Milliseconds 500
    }
    if ($up.Count -ne $need.Count) { throw "not listening after 30 s: $(($need | Where-Object { $_ -notin $up }) -join ', ')" }
    Log "game server 127.0.0.1:$Port (pid $($gs.Id)); responder pid $($sdk.Id): SOCKS 127.0.0.1:$ProxyPort, SDK ports $($SnowpeakSdkPorts -join '/')"

    Status 'Checking that everything works offline...'
    # ---- self-tests: the two ways the game reaches the network ----
    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    # the run copy's safety pak (tools\build_offline_pak.py) names this unreachable host as its server list
    $sl = & $curl -s -k --max-time 10 --socks5-hostname "127.0.0.1:$ProxyPort" 'https://snowpeak-serverlist.invalid/query?version=3.6.0&platform=PC'
    Log "self-test 1 (game HTTP via proxy) server list: $sl"
    if ($sl -notmatch '127\.0\.0\.1') { throw 'self-test 1 failed: server list not answered through the proxy' }
    $ip = [Net.Dns]::GetHostAddresses($SnowpeakNames.sdk) | Select-Object -First 1
    Log "self-test 2a (SDK name lookup) $($SnowpeakNames.sdk) -> $ip"
    if ("$ip" -ne '127.0.0.1') { throw "self-test 2a failed: $($SnowpeakNames.sdk) does not resolve to 127.0.0.1" }
    foreach ($t in @(@(18443, '/getGameConfig'), @(443, "/$($SnowpeakNames.channel)/config"))) {
        $r = & $curl -s -k --max-time 10 -X POST "https://$($SnowpeakNames.sdk):$($t[0])$($t[1])"
        Log "self-test 2b (SDK direct) https://$($SnowpeakNames.sdk):$($t[0])$($t[1]): $(if ($r) { 'answered locally (' + $r.Length + ' bytes)' } else { 'NO ANSWER' })"
        if (-not $r) { throw "self-test 2b failed on port $($t[0])" }
    }

    # mall mod pak (tools\build_mall_pak.py): the client pak and the server's copy of the table must go together
    $mallPak = Test-Path (Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Mall-Universal_90_P.pak')
    $mallOv = Test-Path (Join-Path $PSScriptRoot 'data\overrides\purchase\ibgoods_oversea.json')
    if ($mallPak -and $mallOv) { Log 'self-test 3 (mall): Snowpeak mall pak installed, all outfits listed for Premium' }
    elseif (-not $mallPak -and -not $mallOv) { Log 'self-test 3 (mall): mall pak not installed (outfits will not be listed in the mall)' }
    else { Log "WARNING self-test 3 (mall): pak $(if ($mallPak) {'present'} else {'missing'}) but server table $(if ($mallOv) {'present'} else {'missing'}): rebuild with tools\build_mall_pak.py or remove both" }
    # gacha mod pak (tools\build_gacha_pak.py): same pairing rule
    $gachaPak = Test-Path (Join-Path $Game 'Game\Content\Paks\mods\Patch_Snowpeak_Gacha-Universal_91_P.pak')
    $gachaOv = Test-Path (Join-Path $PSScriptRoot 'data\overrides\gacha\gacha.json')
    if ($gachaPak -and $gachaOv) { Log 'self-test 4 (gacha): pick-any-character banner installed' }
    elseif (-not $gachaPak -and -not $gachaOv) { Log 'self-test 4 (gacha): gacha pak not installed (no pick-any-character banner)' }
    else { Log "WARNING self-test 4 (gacha): pak $(if ($gachaPak) {'present'} else {'missing'}) but server table $(if ($gachaOv) {'present'} else {'missing'}): rebuild with tools\build_gacha_pak.py or remove both" }

    if ($DryRun) {
        Log 'dry run: everything works, not launching the game'
    } else {
        $env:ALL_PROXY = "socks5h://127.0.0.1:$ProxyPort"; $env:HTTPS_PROXY = $env:ALL_PROXY; $env:HTTP_PROXY = $env:ALL_PROXY
        $g = Start-Process $exe -ArgumentList '-FeatureLevelES31', "-channelid=$($SnowpeakNames.channel)", $(if ($UserDir -match '\s') { "-userdir=`"$UserDir`"" } else { "-userdir=$UserDir" }) -WorkingDirectory (Split-Path $exe) -PassThru
        Remove-Item Env:ALL_PROXY, Env:HTTPS_PROXY, Env:HTTP_PROXY
        $procs += $g
        Log "game started (pid $($g.Id)). Close the game window when done; everything else stops automatically."
        Status 'CLOSE'
        while (-not $g.HasExited) {           # stop at once if another copy of the game (e.g. Steam) appears
            Start-Sleep -Seconds 2
            $other = Get-Process Game -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -ne $exe }
            if ($other) {
                Log "another copy of the game started ($($other[0].Path)): stopping Snowpeak and its hosts entries now"
                Stop-Process -Id $g.Id -Force -ErrorAction SilentlyContinue
                Add-Type -AssemblyName System.Windows.Forms
                [void][Windows.Forms.MessageBox]::Show('Another copy of the game was started while Snowpeak was running. Snowpeak stopped and removed its changes so it cannot affect that game.', 'Snowpeak')
                break
            }
        }
        Start-Sleep -Seconds 2
        while ($more = Get-Process Game -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) { $more | ForEach-Object { $_.WaitForExit() }; Start-Sleep 2 }
        Log 'game closed'
        if ($Quiet -and $StatusFile) {         # show the splash again while cleaning up, so closing is visible
            Status 'Game closed. Cleaning up...'
            Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                "`"$(Join-Path $PSScriptRoot 'splash.ps1')`"", '-StatusFile', "`"$StatusFile`"") | Out-Null
            $script:cleanupSplash = $true
        }
    }
} catch {
    Log "ERROR: $($_.Exception.Message)"
    Status 'CLOSE'
    if ($Quiet) {
        Add-Type -AssemblyName System.Windows.Forms
        [void][Windows.Forms.MessageBox]::Show("Snowpeak could not start: $($_.Exception.Message)`n`nLog: $logDir", 'Snowpeak')
    }
} finally {
    foreach ($p in $procs) { try { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } } catch {} }
    Remove-Item (Join-Path $PSScriptRoot 'data\offline.pids') -ErrorAction SilentlyContinue
    if ($hostsAdded -or (Test-SnowpeakHostsPresent)) {
        try { Remove-SnowpeakHosts | Out-Null; Log 'hosts file restored' } catch { Log "WARNING: could not restore the hosts file: $($_.Exception.Message) (run Stop-Offline.bat)" }
    }
    $cleared = Clear-SnowpeakLeftovers
    if ($cleared) { Log "cleanup after the game: $cleared more leftover(s) stopped" }
    Start-Sleep -Seconds 1
    $left = @(Get-Process mitmdump -ErrorAction SilentlyContinue) + @(Get-NetTCPConnection -LocalPort (@($Port, $ProxyPort) + $SnowpeakSdkPorts) -State Listen -ErrorAction SilentlyContinue)
    if ($left.Count -or (Test-SnowpeakHostsPresent)) { Log 'WARNING: something is still active after cleanup, run Stop-Offline.bat' }
    else { Log 'cleanup done: nothing from Snowpeak is running, hosts file restored' }
    Log "logs: $logDir"
    if ($script:cleanupSplash) {
        if ($script:problem) { Status 'Cleanup warning: run Stop-Offline.bat to be safe.'; Start-Sleep -Seconds 8 }
        else { Status 'Everything is stopped and cleaned up.'; Start-Sleep -Seconds 4 }
        Status 'CLOSE'
    }
}
if ($Elevated -and -not $Quiet) {
    if ($script:problem -or $DryRun) { Read-Host 'Press Enter to close this window' }
    else { Write-Host 'Everything is stopped and cleaned up. This window closes in 5 seconds.'; Start-Sleep -Seconds 5 }
}
