# Snowpeak updates: called by snowpeak.ps1 before anything else starts. Returns $true when an update was installed
# (the caller then starts Snowpeak again).
#
# Looks up the latest release of github.com/LoneDragonII/snowpeak (public release information only; nothing about you
# or your game is sent) and, when it is newer than the VERSION file, installs it:
#  - a copy downloaded as a zip: the release's files are copied over Snowpeak's own files; files the previous update
#    installed that the new release no longer has are removed (list in server\data\update_files.txt); if anything
#    fails, every file is put back as it was;
#  - a git clone of the public repository: git pull --ff-only (a clone with local changes is left alone and told so).
# Never touched: your games, the run copy and everything built from your game files, saves, logs and settings
# ($Keep). A developer checkout (any other git remote) is never updated.
# server\config.json "update_check": "auto" (default: install new releases by themselves, then show what changed),
# "ask" (ask first) or "never". It looks at every start (a few seconds at most when offline).
param([string]$Root = (Split-Path $PSScriptRoot), [string]$TestZip = '', [string]$TestTag = '', [string]$TestNotes = '')
# -TestZip/-TestTag (tests only): install that zip as release <tag> without asking and without going online
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Windows.Forms
$Repo = 'LoneDragonII/snowpeak'
$Title = 'Snowpeak - updates'
$Keep = @('games', 'game', 'game_v14', 'game_v35', 'work', 'research', 'DepotDownloader', 'tools', 'reference', '.git',
          'server\data', 'server\logs', 'server\config.json')
$Data = Join-Path $Root 'server\data'
$Manifest = Join-Path $Data 'update_files.txt'

function Ask($text, $icon = 'Question') {
    if ($TestZip) { return $true }
    [Windows.Forms.MessageBox]::Show($text, $Title, 'YesNo', $icon) -eq 'Yes'
}
$StatusFile = ''
function Status($m) { if ($StatusFile) { try { Set-Content -LiteralPath $StatusFile -Value $m -Encoding UTF8 } catch {} } }
function Say($text) { Status 'CLOSE'; if (-not $TestZip) { [void][Windows.Forms.MessageBox]::Show($text, $Title) } else { Write-Output $text } }
function Test-Kept($relp) { [bool]($Keep | Where-Object { $relp -eq $_ -or $relp.StartsWith($_ + '\') }) }

$mode = 'auto'
try {
    $cfg = Join-Path $Root 'server\config.json'
    if (Test-Path $cfg) { $m = (Get-Content $cfg -Raw | ConvertFrom-Json).update_check; if ($m) { $mode = [string]$m } }
} catch {}
if ($mode -eq 'never') { return $false }

$git = $null
if (Test-Path (Join-Path $Root '.git')) {
    $git = (Get-Command git -ErrorAction SilentlyContinue).Source
    $origin = ''
    $ErrorActionPreference = 'Continue'
    if ($git) { $origin = (& $git -C $Root remote get-url origin 2>$null | Out-String).Trim() }
    $ErrorActionPreference = 'Stop'
    if (-not $TestZip -and ($origin -notmatch "github\.com[/:]$([regex]::Escape($Repo))(\.git)?/?$")) { return $false }
}

$current = '0.0.0'
try { $current = (Get-Content (Join-Path $Root 'VERSION') -Raw).Trim() } catch {}

try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if ($TestZip) { $rel = [pscustomobject]@{ tag_name = $TestTag; body = $TestNotes; zipball_url = '' } } else {
    $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest" -Headers @{ 'User-Agent' = 'Snowpeak' } -TimeoutSec 5 }
} catch {
    return $false
}

$latest = ($rel.tag_name -replace '^v', '').Trim()
$newer = $false
try { $newer = [version]$latest -gt [version]$current } catch { $newer = $latest -and $latest -ne $current }
if (-not $newer) {
    return $false
}

$notes = [string]$rel.body
if ($notes.Length -gt 1200) { $notes = $notes.Substring(0, 1200) + "`n..." }
if ($mode -eq 'ask' -and -not (Ask "Snowpeak $latest is available (you have $current).`n`n$notes`n`nInstall it now?" 'Information')) {
    return $false
}

if ($git -and -not $TestZip) {
    $ErrorActionPreference = 'Continue'
    $out = (& $git -C $Root pull --ff-only -q 2>&1 | ForEach-Object { "$_" } | Out-String).Trim()
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -ne 0) {
        Say "Snowpeak $latest is available, but your copy has changes of its own, so git could not update it:`n`n$out`n`nSnowpeak starts as it is."
        return $false
    }
    Say "Snowpeak updated to $latest.`n`n$notes`n`nIt will start again now."
    return $true
}

$tmp = Join-Path $env:TEMP ("snowpeak_update_" + [guid]::NewGuid().ToString('N'))
$backup = Join-Path $tmp 'backup'
$written = New-Object System.Collections.Generic.List[string]
$removed = New-Object System.Collections.Generic.List[string]
if (-not $TestZip -and (Test-Path (Join-Path $PSScriptRoot 'splash.ps1'))) {
    $StatusFile = Join-Path $env:TEMP "snowpeak_update_status_$PID.txt"
    Status "Downloading Snowpeak $latest..."
    Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        "`"$(Join-Path $PSScriptRoot 'splash.ps1')`"", '-StatusFile', "`"$StatusFile`"") | Out-Null
}
try {
    New-Item -ItemType Directory -Force $backup | Out-Null
    $zip = Join-Path $tmp 'release.zip'
    if ($TestZip) { Copy-Item $TestZip $zip } else {
    Invoke-WebRequest -Uri $rel.zipball_url -OutFile $zip -Headers @{ 'User-Agent' = 'Snowpeak' } -UseBasicParsing -TimeoutSec 300 }
    Status "Installing Snowpeak $latest..."
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'x')
    $src = Get-ChildItem (Join-Path $tmp 'x') -Directory | Select-Object -First 1
    if (-not $src -or -not (Test-Path (Join-Path $src.FullName 'server\snowpeak.ps1')) -or -not (Test-Path (Join-Path $src.FullName 'VERSION'))) {
        throw 'the download is not a Snowpeak release'
    }
    $files = @(Get-ChildItem $src.FullName -Recurse -File | ForEach-Object { $_.FullName.Substring($src.FullName.Length + 1) } |
               Where-Object { -not (Test-Kept $_) })
    $old = @()
    if (Test-Path $Manifest) { $old = @(Get-Content $Manifest | Where-Object { $_ -and -not (Test-Kept $_) -and $_ -notmatch '(^|\\)\.\.(\\|$)' -and -not [IO.Path]::IsPathRooted($_) }) }
    $gone = @($old | Where-Object { $files -notcontains $_ })

    foreach ($relp in $files) {
        $dst = Join-Path $Root $relp
        if (Test-Path -LiteralPath $dst) {
            $bk = Join-Path $backup $relp
            New-Item -ItemType Directory -Force (Split-Path $bk) | Out-Null
            Copy-Item -LiteralPath $dst -Destination $bk -Force
        }
        New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
        $written.Add($relp)
        Copy-Item -LiteralPath (Join-Path $src.FullName $relp) -Destination $dst -Force
    }
    foreach ($relp in $gone) {
        $dst = Join-Path $Root $relp
        if (Test-Path -LiteralPath $dst -PathType Leaf) {
            $bk = Join-Path $backup $relp
            New-Item -ItemType Directory -Force (Split-Path $bk) | Out-Null
            Copy-Item -LiteralPath $dst -Destination $bk -Force
            $removed.Add($relp)
            Remove-Item -LiteralPath $dst -Force
        }
    }
    New-Item -ItemType Directory -Force $Data | Out-Null
    Set-Content -LiteralPath $Manifest -Value $files -Encoding UTF8
    Say "Snowpeak updated to $latest ($($files.Count) files$(if ($removed.Count) { ", $($removed.Count) old ones removed" })).`n`n$notes`n`nIt will start again now."
    return $true
} catch {
    $msg = $_.Exception.Message
    foreach ($relp in @($written) + @($removed)) {
        $bk = Join-Path $backup $relp
        $dst = Join-Path $Root $relp
        try {
            if (Test-Path -LiteralPath $bk) { Copy-Item -LiteralPath $bk -Destination $dst -Force }
            elseif (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Force }
        } catch {}
    }
    Say "The update to $latest did not finish ($msg). Everything was put back as it was.`n`nSnowpeak starts as it is."
    return $false
} finally {
    Status 'CLOSE'
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
