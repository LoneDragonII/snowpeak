# Save-My-Account.bat: save your own game account (while the official servers are still up) for offline play.
#
# How to use: run Save-My-Account.bat, say Yes to the explanation, allow the administrator prompt, then start the game from Steam as usual and log in.
# When the login reply arrives it is saved to server\data\accounts\<id>.json (and the raw copy in server\data\export\).
# Keep playing or close the game; everything is undone when the game closes (or after 20 minutes without a login).
#
# What it changes, only while it runs: tagged hosts-file lines that point the four official server-list host names at
# this PC (offline_common.ps1 $SnowpeakServerListHosts). A local responder (mitmproxy + export_addon.py) fetches the real
# server list and swaps only the game-server address for a local relay, which passes everything to the official server
# unchanged and keeps a copy of your login reply. Your publisher login and everything else go out exactly as normal.
param([switch]$Elevated, [string]$StatusFile = '', [string]$LogDir = '')
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'offline_common.ps1')
Add-Type -AssemblyName System.Windows.Forms
$root = Split-Path $PSScriptRoot
if (-not $LogDir) { $LogDir = Join-Path $PSScriptRoot ("logs\export_" + (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss')) }
New-Item -ItemType Directory -Force $LogDir | Out-Null
$log = Join-Path $LogDir 'export.log'
function Log($m) { Add-Content $log "$(Get-Date -Format 'HH:mm:ss') $m" }
function Status($m) { Log "status: $m"; if ($StatusFile) { try { Set-Content -LiteralPath $StatusFile -Value $m -Encoding UTF8 } catch {} } }
function Say($m) { [void](Show-SnowpeakMessage $m 'Snowpeak - Save My Account') }

# ---- first stage (normal user): explain and ask, Python packages, splash, administrator rights
if (-not $Elevated) {
    $explain = @"
Save My Account copies YOUR OWN game account from the official servers, so Snowpeak can use it offline.

What it does, only until you close the game:
 - asks Windows for administrator rights, to add 4 temporary lines to your hosts file. They point only the official
   server-list addresses at this PC;
 - runs a small local program that fetches the real server list and passes your game connection through to the
   official server unchanged. When your login reply goes by, it keeps a copy: that is your account (characters,
   weapons, outfits, progress), saved in Snowpeak's folder on this PC.
After that you start the game from Steam as usual and log in.

What it does NOT do: it does not change the game, your game files or anything on the server, it does not see or store
your password (your publisher/Steam login goes out exactly as normal), and it sends nothing anywhere else.
When the game closes, the hosts lines are removed and everything stops.

Risk: the official game only sees a normal login, but this is an unofficial tool and you use it at your own risk.

Continue?
"@
    $ans = Show-SnowpeakMessage $explain 'Snowpeak - Save My Account' 'YesNo' 'Information'
    if ($ans -ne 'Yes') { return }
    $py = Get-SnowpeakPython -Title 'Snowpeak - Save My Account'
    if (-not $py) { return }
    if (-not $SnowpeakServerListHosts.Count) {
        Show-SnowpeakMessage "Snowpeak reads the game's server-list names from your own game files once.`n`nChoose your game folder (the one with Game\ and Engine\ inside) in the next window." 'Snowpeak - Save My Account' | Out-Null
        Add-Type -AssemblyName System.Windows.Forms
        $pick = New-Object Windows.Forms.FolderBrowserDialog
        $pick.Description = 'Your game folder (the one with Game\ and Engine\ inside)'
        if ($pick.ShowDialog() -ne 'OK') { return }
        $out = Invoke-SnowpeakNative { & $py (Join-Path $PSScriptRoot 'snowpeak\names.py') --game $pick.SelectedPath }
        Update-SnowpeakNames
        if (-not $SnowpeakServerListHosts.Count) { Say "That folder doesn't look like the game: $(($out | Select-Object -Last 1))"; return }
    }
    $StatusFile = Join-Path $env:TEMP "snowpeak_export_$PID.txt"
    Status 'Asking Windows for administrator rights (for the hosts file)...'
    Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        "`"$(Join-Path $PSScriptRoot 'splash.ps1')`"", '-StatusFile', "`"$StatusFile`"") | Out-Null
    try {
        Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-WindowStyle', 'Hidden', '-File', "`"$PSCommandPath`"", '-Elevated', '-StatusFile', "`"$StatusFile`"",
            '-LogDir', "`"$LogDir`"") | Out-Null
    } catch {
        Status 'CLOSE'
        Say 'Administrator rights are needed (for a temporary hosts-file entry). Nothing was changed.'
    }
    return
}

$procs = @(); $hostsAdded = $false; $saved = $null
try {
    if (-not (Test-SnowpeakAdmin)) { throw 'needs administrator rights' }
    foreach ($p in @(443, 5200)) {
        if (Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) { throw "port $p is in use (close Snowpeak / other programs using it, or run Stop-Offline.bat)" }
    }
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $py) { throw 'Python is not installed (see README)' }
    $mitm = (Get-Command mitmdump -ErrorAction SilentlyContinue).Source
    if (-not $mitm) {
        $cand = @(Get-ChildItem (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Python\Python*\Scripts\mitmdump.exe') -ErrorAction SilentlyContinue) +
                @(Get-ChildItem (Join-Path (Split-Path $py) 'Scripts\mitmdump.exe') -ErrorAction SilentlyContinue)
        if ($cand) { $mitm = $cand[0].FullName } else { throw 'mitmproxy is not installed: run Snowpeak.bat once first' }
    }

    # real addresses first (before the hosts change)
    Status 'Looking up the official server list...'
    Remove-SnowpeakHosts | Out-Null
    $ips = @{}
    foreach ($h in $SnowpeakServerListHosts) {
        try { $ips[$h] = ([Net.Dns]::GetHostAddresses($h) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1).IPAddressToString } catch {}
    }
    if (-not $ips.Count) { throw 'the official server list could not be found (no internet, or the servers are gone)' }
    Log "real addresses: $($ips | ConvertTo-Json -Compress)"

    Add-SnowpeakHosts $SnowpeakServerListHosts; $hostsAdded = $true
    $env:SNOWPEAK_REAL_IPS = ($ips | ConvertTo-Json -Compress)
    $env:SNOWPEAK_EXPORT_STATUS = Join-Path $LogDir 'addon_status.txt'
    $env:EXPORT_RELAY_PORT = '5200'
    $m = Start-Process $mitm -ArgumentList @('--listen-host', '127.0.0.1', '--mode', 'reverse:https://127.0.0.1:9@443',
          '--set', 'connection_strategy=lazy', '--set', 'keep_host_header=true', '-s', "`"$(Join-Path $PSScriptRoot 'export_addon.py')`"") `
          -RedirectStandardOutput (Join-Path $LogDir 'responder.log') -RedirectStandardError (Join-Path $LogDir 'responder.err.log') `
          -WindowStyle Hidden -PassThru
    $procs += $m

    $deadline = (Get-Date).AddMinutes(20); $gameSeen = $false; $last = ''
    Log 'status: ready, the splash closes so it cannot cover the game'
    Status 'CLOSE'
    $readyNote = Show-SnowpeakNotice "Ready.`n`nNow start the game from Steam as usual and log in until you reach the lobby.`n`nA message will tell you when your account is saved (you don't need to close this one first)." 'Snowpeak - Save My Account'
    while ($true) {
        Start-Sleep -Milliseconds 500
        if ($m.HasExited) { throw 'the local responder stopped (see responder.err.log)' }
        $line = ''
        if (Test-Path $env:SNOWPEAK_EXPORT_STATUS) { $line = (Get-Content $env:SNOWPEAK_EXPORT_STATUS -Raw -ErrorAction SilentlyContinue) }
        if ($line -and $line -ne $last) {
            $last = $line; Log "addon: $line"
            if ($line -like 'SAVED*') {
                $saved = $line.Substring(6)
                Status 'Account saved! Keep playing or close the game when you like.'
                if ($readyNote -and -not $readyNote.HasExited) { try { $readyNote.Kill() } catch {} }
                $null = Show-SnowpeakNotice "Your account was saved:`n`n$saved`n`nNext:`n 1. Close the game (Snowpeak cleans up when it closes).`n 2. If you haven't yet: copy the game folder from your Steam library into Snowpeak's games\3.6 folder.`n 3. Run Snowpeak.bat and log in as guest: your own account is there (it is kept in Snowpeak's server\data folder)." 'Snowpeak - Save My Account'
            } elseif ($line -like 'ERROR*') { Status $line }
            elseif (-not $saved) { Status $line }
        }
        $game = Get-Process Game -ErrorAction SilentlyContinue
        if ($game) { $gameSeen = $true }
        elseif ($gameSeen) { break }                         # the game was closed
        if (-not $gameSeen -and (Get-Date) -gt $deadline) { throw 'no game started within 20 minutes' }
    }
    if (-not $saved) { Status 'CLOSE'; Say "The game closed before a login was seen, so nothing was saved.`n`nRun Save-My-Account.bat again and log in fully (until the lobby)." }
} catch {
    Log "ERROR: $($_.Exception.Message)"
    Status 'CLOSE'
    Say "Export stopped: $($_.Exception.Message)`n`nLog: $LogDir"
} finally {
    foreach ($p in $procs) { try { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force } } catch {} }
    if ($hostsAdded -or (Test-SnowpeakHostsPresent)) { try { Remove-SnowpeakHosts | Out-Null; Log 'hosts file restored' } catch { Log "WARNING hosts: $_" } }
    Status 'CLOSE'
}
