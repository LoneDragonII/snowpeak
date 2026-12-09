# Shared helpers for play_offline.ps1 / stop_offline.ps1.

# The game's host names are not written here: setup reads them from your own game files into data\names.json
# (snowpeak\names.py; only their hashes are in the code). Update-SnowpeakNames reloads them.
function Update-SnowpeakNames {
    $script:SnowpeakNames = $null
    try { $script:SnowpeakNames = Get-Content (Join-Path $PSScriptRoot 'data\names.json') -Raw -ErrorAction Stop | ConvertFrom-Json } catch {}
    $n = $script:SnowpeakNames
    # The login SDK has its own network code: it ignores proxy settings and looks host names up itself. With the
    # network off that lookup fails, so while offline play runs these names point at this PC via tagged lines in the
    # hosts file. They are removed again by every cleanup path.
    $script:SnowpeakSdkHosts = if ($n) { @($n.sdk, $n.sdk_data, $n.sdk_data2, $n.sdk_activity, $n.sdk_account) } else { @() }
    # Save My Account: only the official server-list hosts (all four regions, from the game's server-list table)
    # point at this PC, so the account export can relay the game connection.
    $script:SnowpeakServerListHosts = if ($n) { @($n.serverlist_na, $n.serverlist_ea, $n.serverlist_eu, $n.serverlist_sea) } else { @() }
}
Update-SnowpeakNames
# ports those hosts are used on (taken from the captured traffic): local TLS listeners answer them
$SnowpeakSdkPorts = @(443, 18443, 31443, 13443, 893)
$SnowpeakHostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$SnowpeakBegin = '# >>> snowpeak offline (added by Play-Offline.bat, removed automatically)'
$SnowpeakEnd = '# <<< snowpeak offline'

function Invoke-SnowpeakNative([scriptblock]$Cmd) {
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Cmd 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $eap }
}
function Test-SnowpeakAdmin {
    ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Remove-SnowpeakHosts {
    if (-not (Test-Path $SnowpeakHostsFile)) { return $false }
    $lines = [IO.File]::ReadAllLines($SnowpeakHostsFile)
    $out = New-Object System.Collections.Generic.List[string]
    $skip = $false; $removed = $false
    foreach ($l in $lines) {
        if ($l -eq $SnowpeakBegin) { $skip = $true; $removed = $true; continue }
        if ($skip -and $l -eq $SnowpeakEnd) { $skip = $false; continue }
        if (-not $skip) { $out.Add($l) }
    }
    if ($removed) {
        [IO.File]::WriteAllLines($SnowpeakHostsFile, $out)
        ipconfig /flushdns | Out-Null
    }
    return $removed
}

function Add-SnowpeakHosts([string[]]$Names = $SnowpeakSdkHosts) {
    Remove-SnowpeakHosts | Out-Null      # never add twice
    $block = @('', $SnowpeakBegin) + ($Names | ForEach-Object { "127.0.0.1 $_" }) + @($SnowpeakEnd)
    [IO.File]::AppendAllLines($SnowpeakHostsFile, [string[]]$block)
    ipconfig /flushdns | Out-Null
}

# Windows Firewall rules that block the offline game copy (work\v36_run\...\Game.exe, by path) from the internet in
# both directions. Traffic inside this PC (our local server on 127.0.0.1) is never filtered by Windows Firewall, so
# Snowpeak keeps working; any other copy of the game (your Steam install) has a different path and is not affected.
# The rules stay in place (also covering a copy started without Snowpeak); remove them with
#   Get-NetFirewallRule -DisplayName 'Snowpeak*' | Remove-NetFirewallRule   (as administrator)
$SnowpeakFirewallRule = 'Snowpeak - offline game copy, no internet'

function Test-SnowpeakFirewall([string]$Exe) {
    $want = [IO.Path]::GetFullPath($Exe)
    foreach ($dir in 'Outbound', 'Inbound') {
        $r = Get-NetFirewallRule -DisplayName "$SnowpeakFirewallRule ($dir)" -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $r -or $r.Enabled -ne 'True' -or $r.Action -ne 'Block') { return $false }
        $app = ($r | Get-NetFirewallApplicationFilter).Program
        if (-not $app -or [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables($app)) -ne $want) { return $false }
    }
    return $true
}

function Set-SnowpeakFirewall([string]$Exe) {
    if (Test-SnowpeakFirewall $Exe) { return }
    Get-NetFirewallRule -DisplayName "$SnowpeakFirewallRule*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    foreach ($dir in 'Outbound', 'Inbound') {
        New-NetFirewallRule -DisplayName "$SnowpeakFirewallRule ($dir)" -Direction $dir -Program ([IO.Path]::GetFullPath($Exe)) `
            -Action Block -Profile Any -Description 'Added by Snowpeak: the offline copy of the game must never reach the internet.' | Out-Null
    }
}

# $true when Windows Firewall is switched on for every network type (otherwise its rules do nothing)
function Test-SnowpeakFirewallOn {
    -not @(Get-NetFirewallProfile -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -ne 'True' }).Count
}

function Test-SnowpeakHostsPresent {
    (Test-Path $SnowpeakHostsFile) -and ([IO.File]::ReadAllText($SnowpeakHostsFile).Contains($SnowpeakBegin))
}

# Python 3.11+ and Snowpeak's two Python packages. Tells the user what will be downloaded before installing.
# Returns the python.exe path, or $null when the user said no or something is missing (they were told why).
function Clear-SnowpeakLeftovers([string]$Root = (Split-Path $PSScriptRoot)) {
    $n = 0
    $work = Join-Path $Root 'work'
    foreach ($g in @(Get-Process Game -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path -like "$work\*" })) {
        Stop-Process -Id $g.Id -Force -ErrorAction SilentlyContinue; $n++
    }
    foreach ($m in @(Get-CimInstance Win32_Process -Filter "Name='mitmdump.exe'" -ErrorAction SilentlyContinue |
                     Where-Object { $_.CommandLine -match 'sdk_addon\.py|export_addon\.py' })) {
        Stop-Process -Id $m.ProcessId -Force -ErrorAction SilentlyContinue; $n++
    }
    foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
                     Where-Object { $_.CommandLine -match 'gameserver\.py|sdk_addon\.py|export_addon\.py' })) {
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; $n++
    }
    Remove-Item (Join-Path $PSScriptRoot 'data\offline.pids') -ErrorAction SilentlyContinue
    if ((Test-SnowpeakHostsPresent) -and (Test-SnowpeakAdmin)) { Remove-SnowpeakHosts | Out-Null; $n++ }
    if ($n) { Start-Sleep -Seconds 1 }
    return $n
}

function Show-SnowpeakMessage([string]$Text, [string]$Title = 'Snowpeak', [string]$Buttons = 'OK', [string]$Icon = 'None') {
    Add-Type -AssemblyName System.Windows.Forms
    $owner = New-Object Windows.Forms.Form
    $owner.TopMost = $true; $owner.ShowInTaskbar = $false; $owner.StartPosition = 'CenterScreen'
    $owner.Size = New-Object Drawing.Size(1, 1); $owner.Opacity = 0
    $owner.Show(); $owner.Activate()
    try { return [Windows.Forms.MessageBox]::Show($owner, $Text, $Title, $Buttons, $Icon) } finally { $owner.Close(); $owner.Dispose() }
}

# a click in a console window with QuickEdit on starts a text selection, and the window then pauses the script at its
# next output until Enter is pressed (the cleanup after the game waited for that); turn QuickEdit off for this window
function Disable-SnowpeakQuickEdit {
    try {
        if (-not ('SnowpeakConsole' -as [type])) {
            Add-Type -Name SnowpeakConsole -Namespace '' -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);
'@
        }
        $h = [SnowpeakConsole]::GetStdHandle(-10); $m = 0
        if ([SnowpeakConsole]::GetConsoleMode($h, [ref]$m)) { [void][SnowpeakConsole]::SetConsoleMode($h, (($m -band (-bnot 0x40)) -bor 0x80)) }
    } catch {}
}

function Show-SnowpeakNotice([string]$Text, [string]$Title = 'Snowpeak') {
    $common = Join-Path $PSScriptRoot 'offline_common.ps1'
    $q = { param($s) "'" + $s.Replace("'", "''") + "'" }
    $cmd = ". $(& $q $common); [void](Show-SnowpeakMessage $(& $q $Text) $(& $q $Title))"
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    return Start-Process powershell -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-EncodedCommand', $enc) -WindowStyle Hidden -PassThru
}

function Get-SnowpeakPython([string]$Title = 'Snowpeak') {
    Add-Type -AssemblyName System.Windows.Forms
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $py -or $py -like '*WindowsApps*') {
        [void][Windows.Forms.MessageBox]::Show("Python 3.11 or newer is needed.`n`nInstall it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then start this again.", $Title)
        return $null
    }
    if ((& $py -c "import sys; print(sys.version_info >= (3, 11))").Trim() -ne 'True') {
        [void][Windows.Forms.MessageBox]::Show('Python 3.11 or newer is needed (an older one is installed). Install a newer Python from https://www.python.org/downloads/.', $Title)
        return $null
    }
    Invoke-SnowpeakNative { & $py -c "import cryptography, mitmproxy" } | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $msg = "Snowpeak needs two Python packages, downloaded once from the Python Package Index (pypi.org) with pip:`n`n" +
               " - cryptography: to read the game's files on this PC`n - mitmproxy: the local web responder that answers the game on this PC`n`n" +
               "They are installed for your Windows user only (pip install --user). Download and install them now?"
        if ([Windows.Forms.MessageBox]::Show($msg, $Title, 'YesNo', 'Question') -ne 'Yes') { return $null }
        $out = Invoke-SnowpeakNative { & $py -m pip install --user --quiet cryptography mitmproxy }
        if ($LASTEXITCODE -ne 0) {
            [void][Windows.Forms.MessageBox]::Show("Installing the Python packages failed:`n`n$(($out | Select-Object -Last 8) -join "`n")", $Title)
            return $null
        }
    }
    return $py
}
