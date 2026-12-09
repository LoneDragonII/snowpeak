# Snowpeak one-click entry (Snowpeak.bat). No console: progress shows on the splash window (art\ image).
#  0. updates: installs a newer Snowpeak release by itself (server\update.ps1; config update_check auto/ask/never)
#  1. Python check (3.11+), and the two Python packages (cryptography, mitmproxy) installed for this user if missing
#  2. first run: setup from your own game files in .\game (tools\setup_game.py: keys, run copy, tables, mod paks)
#  3. player data: an account saved by Save-My-Account.bat, or (after asking) a new one
#  4. play_offline.ps1 -Quiet: event window, local server, game (asks once for administrator rights: hosts file)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$root = Split-Path $PSScriptRoot

# 0. updates (server\update.ps1): restarts after an update
try {
    if (& (Join-Path $PSScriptRoot 'update.ps1') -Root $root) {
        Start-Process (Join-Path $root 'Snowpeak.bat'); exit 0
    }
} catch {}

$status = Join-Path $env:TEMP "snowpeak_status_$PID.txt"
function Status($m) { Set-Content -LiteralPath $status -Value $m -Encoding UTF8 }
function Fail($m) {
    Status 'CLOSE'
    [void][Windows.Forms.MessageBox]::Show($m, 'Snowpeak')
    exit 1
}

Status 'Starting...'
Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
    "`"$(Join-Path $PSScriptRoot 'splash.ps1')`"", '-StatusFile', "`"$status`"") | Out-Null

try {
    # 1. Python and packages (the user is told what is downloaded and asked first)
    Status 'Checking Python...'
    . (Join-Path $PSScriptRoot 'offline_common.ps1')
    $py = Get-SnowpeakPython -Title 'Snowpeak'
    if (-not $py) { Status 'CLOSE'; exit 1 }

    # 2. first-run setup from the game in .\games\3.6 (or the older .\game)
    $setup = Join-Path $root 'server\data\setup.json'
    if (-not (Test-Path $setup)) {
        $gameExe = @('games\3.6', 'game') | ForEach-Object { Join-Path $root "$_\Game\Binaries\Win64\Game.exe" } | Where-Object { Test-Path $_ }
        $runExe = Join-Path $root 'work\v36_run\Game\Binaries\Win64\Game.exe'
        if (-not $gameExe -and -not (Test-Path $runExe)) {
            Fail "Put your own game folder (final 3.6 version) here first:`n`n$(Join-Path $root 'games\3.6')`n`n(the folder that contains Game and Engine, from your own Steam download; older versions go next to it in games\3.5 and games\1.4). Then run Snowpeak.bat again."
        }
        Status 'First run: setting up from your game files (about a minute)...'
        $setupLog = Join-Path $root 'server\logs\setup.log'
        New-Item -ItemType Directory -Force (Split-Path $setupLog) | Out-Null
        $lines = Invoke-SnowpeakNative { & $py (Join-Path $root 'server\tools\setup_game.py') } | ForEach-Object {
            $_
            if ($_ -like 'STEP *') { Status ('Setup ' + $_.Substring(5)) }
        }
        Set-Content -LiteralPath $setupLog -Value $lines -Encoding UTF8
        $err = @($lines | Where-Object { $_ -like 'ERROR*' }) | Select-Object -Last 1
        if ($err) { Fail ("Setup failed: " + $err.Substring(6)) }
        if (-not (Test-Path $setup)) { Fail ("Setup did not finish:`n`n" + (($lines | Select-Object -Last 4) -join "`n") + "`n`nFull details: $setupLog") }
    }

    # 3. player data: an account saved with Save-My-Account.bat (or already played), or a new account
    $accounts = @(Get-ChildItem (Join-Path $root 'server\data\accounts') -Filter '*.json' -ErrorAction SilentlyContinue)
    if (-not $accounts) {
        $msg = "No player data found.`n`nTo play your own account, close this, run Save-My-Account.bat first (while the official servers are up), then start Snowpeak again.`n`nStart a new account instead?"
        if ([Windows.Forms.MessageBox]::Show($msg, 'Snowpeak', 'YesNo', 'Question') -ne 'Yes') { Status 'CLOSE'; exit 0 }
        Status 'New account: log in as guest (or with an e-mail) on the login screen.'
        Start-Sleep -Seconds 2
    }

    # 4. the offline launcher (elevates once, hidden; writes its progress to the same splash)
    Status 'Asking Windows for administrator rights...'
    & (Join-Path $PSScriptRoot 'play_offline.ps1') -Quiet -StatusFile $status
} catch {
    Fail "Snowpeak stopped: $($_.Exception.Message)`n`nDetails are in the newest folder under $(Join-Path $root 'server\logs')."
}
