# Snowpeak updates: called by snowpeak.ps1 before anything else starts.
# Asks whether to look online for a newer Snowpeak release (github.com/LoneDragonII/snowpeak, the latest release),
# and if there is one, shows its notes and installs it on request: only Snowpeak's own files from the release are
# copied over; your game, your saves and everything Snowpeak built from your game files are never touched
# (game*, work, research, server\data, server\logs, DepotDownloader, tools). Nothing is sent anywhere: it only reads
# the public release information and downloads the release zip from GitHub.
# Never asks again when server\config.json has "update_check": "never". A git checkout is left to git.
# Returns $true when an update was installed (the caller restarts Snowpeak).
param([string]$Root = (Split-Path $PSScriptRoot), [string]$TestZip = '', [string]$TestTag = '')
# -TestZip/-TestTag (tests only): install that zip as release <tag> without asking and without going online
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$Repo = 'LoneDragonII/snowpeak'
$Title = 'Snowpeak - updates'
$Keep = @('games', 'game', 'game_v14', 'game_v35', 'work', 'research', 'DepotDownloader', 'tools', 'reference', '.git',
          'server\data', 'server\logs', 'server\config.json')

function Ask($text, $icon = 'Question') {
    if ($TestZip) { return $true }
    [Windows.Forms.MessageBox]::Show($text, $Title, 'YesNo', $icon) -eq 'Yes'
}
function Say($text) { if (-not $TestZip) { [void][Windows.Forms.MessageBox]::Show($text, $Title) } else { Write-Output $text } }

try {
    $cfg = Join-Path $Root 'server\config.json'
    if ((Test-Path $cfg) -and ((Get-Content $cfg -Raw | ConvertFrom-Json).update_check -eq 'never')) { return $false }
} catch {}
if ((Test-Path (Join-Path $Root '.git')) -and -not $TestZip) { return $false }   # a developer checkout: update with git

$current = '0.0.0'
try { $current = (Get-Content (Join-Path $Root 'VERSION') -Raw).Trim() } catch {}

if (-not (Ask "Check online for a Snowpeak update?`n`nThis only reads the latest Snowpeak release on GitHub (you are on $current). Your game, your saves and your settings are never sent or changed.`n`n(To stop this question, set `"update_check`": `"never`" in server\config.json.)")) {
    return $false
}

try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if ($TestZip) { $rel = [pscustomobject]@{ tag_name = $TestTag; body = 'test'; zipball_url = '' } } else {
    $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest" -Headers @{ 'User-Agent' = 'Snowpeak' } -TimeoutSec 15 }
} catch {
    Say ("Could not reach GitHub (no internet, or no release published yet).`n`nSnowpeak starts as it is.")
    return $false
}

$latest = ($rel.tag_name -replace '^v', '').Trim()
$newer = $false
try { $newer = [version]$latest -gt [version]$current } catch { $newer = $latest -ne $current }
if (-not $newer) {
    Say "Snowpeak is up to date ($current)." 
    return $false
}

$notes = [string]$rel.body
if ($notes.Length -gt 1200) { $notes = $notes.Substring(0, 1200) + "`n..." }
if (-not (Ask "Snowpeak $latest is available (you have $current).`n`n$notes`n`nDownload and install it now?" 'Information')) {
    return $false
}

$tmp = Join-Path $env:TEMP ("snowpeak_update_" + [guid]::NewGuid().ToString('N'))
try {
    New-Item -ItemType Directory $tmp | Out-Null
    $zip = Join-Path $tmp 'release.zip'
    if ($TestZip) { Copy-Item $TestZip $zip } else {
    Invoke-WebRequest -Uri $rel.zipball_url -OutFile $zip -Headers @{ 'User-Agent' = 'Snowpeak' } -UseBasicParsing -TimeoutSec 300 }
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'x')
    $src = Get-ChildItem (Join-Path $tmp 'x') -Directory | Select-Object -First 1
    if (-not $src -or -not (Test-Path (Join-Path $src.FullName 'server\snowpeak.ps1'))) { throw 'the download is not a Snowpeak release' }
    $n = 0
    foreach ($f in Get-ChildItem $src.FullName -Recurse -File) {
        $relp = $f.FullName.Substring($src.FullName.Length + 1)
        if ($Keep | Where-Object { $relp -eq $_ -or $relp.StartsWith($_ + '\') }) { continue }
        $dst = Join-Path $Root $relp
        New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
        Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
        $n++
    }
    Say "Snowpeak updated to $latest ($n files). It will start again now." 
    return $true
} catch {
    Say "The update did not finish: $($_.Exception.Message)`n`nSnowpeak starts as it is." 
    return $false
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
