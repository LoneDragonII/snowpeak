# Launcher window shown by play_offline.ps1 before the game starts: choose the account (or make a new one), the
# live event (or "No event") and the voices, then press Play. The selected event's banner shows on the right
# (server\data\event_art\<id>.png, made from your own game files by tools\build_event_art.py; "No event" shows a
# random picture from art\).
# Account: tools\profiles.py (server\data\profile.json); event: tools\pick_event.py (server\data\event.json).
# All apply at login. Closing the window keeps the current choices.
param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$tool = Join-Path $PSScriptRoot 'tools\pick_event.py'
$ptool = Join-Path $PSScriptRoot 'tools\profiles.py'
$artDir = Join-Path $PSScriptRoot 'data\event_art'
$splashDir = Join-Path (Split-Path $PSScriptRoot) 'art'
$prev = [Console]::OutputEncoding
[Console]::OutputEncoding = [Text.Encoding]::UTF8
try {
    $data = (& $Python -I $tool --json) -join "`n" | ConvertFrom-Json
    $pdata = (& $Python -I $ptool --json) -join "`n" | ConvertFrom-Json
} finally { [Console]::OutputEncoding = $prev }

$bg = [Drawing.Color]::FromArgb(18, 21, 28)
$panel = [Drawing.Color]::FromArgb(28, 32, 42)
$line = [Drawing.Color]::FromArgb(48, 55, 70)
$text = [Drawing.Color]::FromArgb(228, 233, 242)
$dim = [Drawing.Color]::FromArgb(140, 150, 168)
$accent = [Drawing.Color]::FromArgb(110, 190, 255)
$warn = [Drawing.Color]::FromArgb(255, 190, 110)
$font = New-Object Drawing.Font('Segoe UI', 10)
$small = New-Object Drawing.Font('Segoe UI', 9)
$bold = New-Object Drawing.Font('Segoe UI Semibold', 10.5)
function New-Label([string]$Text, [int]$X, [int]$Y, [int]$W, [int]$H, $Font = $font, $Color = $text) {
    $l = New-Object Windows.Forms.Label
    $l.Text = $Text; $l.Location = New-Object Drawing.Point($X, $Y); $l.Size = New-Object Drawing.Size($W, $H)
    $l.Font = $Font; $l.ForeColor = $Color; $l.BackColor = [Drawing.Color]::Transparent
    return $l
}
function Set-Flat($b, $Back, $Fore) {
    $b.FlatStyle = 'Flat'; $b.FlatAppearance.BorderColor = $line; $b.BackColor = $Back; $b.ForeColor = $Fore
    $b.Cursor = [Windows.Forms.Cursors]::Hand
}

$form = New-Object Windows.Forms.Form
$form.Text = 'Snowpeak'
$form.ClientSize = New-Object Drawing.Size(940, 740)
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.FormBorderStyle = 'FixedSingle'; $form.MaximizeBox = $false
$form.BackColor = $bg; $form.ForeColor = $text; $form.Font = $font

$form.Controls.Add((New-Label 'SNOWPEAK' 20 14 300 36 (New-Object Drawing.Font('Segoe UI Light', 20)) $accent))
$form.Controls.Add((New-Label 'offline play' 22 50 300 20 $small $dim))

# ---- account
$form.Controls.Add((New-Label 'Account' 20 84 120 20 $small $dim))
$accts = New-Object Windows.Forms.ComboBox
$accts.DropDownStyle = 'DropDownList'; $accts.FlatStyle = 'Flat'; $accts.BackColor = $panel; $accts.ForeColor = $text
$accts.Location = New-Object Drawing.Point(20, 104); $accts.Size = New-Object Drawing.Size(250, 26)
$pids = @()
foreach ($p in $pdata.profiles) {
    [void]$accts.Items.Add(('{0}  (level {1}, {2})' -f $p.name, $p.level, $p.kind_text)); $pids += [long]$p.pid
}
$curPid = if ($pdata.current) { [long]$pdata.current } elseif ($pids.Count) { $pids[0] } else { 0 }
if ($pids.Count) { $accts.SelectedIndex = [Math]::Max(0, [array]::IndexOf($pids, $curPid)) }
$form.Controls.Add($accts)
$newBtn = New-Object Windows.Forms.Button
$newBtn.Text = 'New...'; $newBtn.Location = New-Object Drawing.Point(278, 103); $newBtn.Size = New-Object Drawing.Size(82, 28)
Set-Flat $newBtn $panel $text
$form.Controls.Add($newBtn)
# the new account's name, typed right here (shown while "New account" is selected in the list)
$nameLabel = New-Label 'Name' 20 138 50 22 $small $dim
$nameBox = New-Object Windows.Forms.TextBox
$nameBox.MaxLength = 20; $nameBox.Text = 'Adjutant'; $nameBox.BorderStyle = 'FixedSingle'
$nameBox.BackColor = $panel; $nameBox.ForeColor = $text
$nameBox.Location = New-Object Drawing.Point(70, 136); $nameBox.Size = New-Object Drawing.Size(200, 26)
$nameHint = New-Label 'starts from the beginning' 278 140 150 20 $small $dim
$form.Controls.AddRange(@($nameLabel, $nameBox, $nameHint))
$showName = { $on = ($accts.SelectedIndex -ge 0 -and $pids[$accts.SelectedIndex] -eq -1); $nameLabel.Visible = $on; $nameBox.Visible = $on; $nameHint.Visible = $on }
$accts.Add_SelectedIndexChanged($showName)
$addNew = {
    if ($script:pids -notcontains -1) {
        [void]$accts.Items.Add('New account'); $script:pids += -1
    }
    $accts.SelectedIndex = [array]::IndexOf($script:pids, -1)
    & $showName
    [void]$nameBox.Focus(); $nameBox.SelectAll()
}
$newBtn.Add_Click($addNew)

# ---- event list (name, and the dates it first ran)
$form.Controls.Add((New-Label 'Event' 20 172 120 20 $small $dim))
$list = New-Object Windows.Forms.ListBox
$list.Location = New-Object Drawing.Point(20, 194); $list.Size = New-Object Drawing.Size(340, 360)
$list.BorderStyle = 'None'; $list.BackColor = $panel; $list.ForeColor = $text
$list.DrawMode = 'OwnerDrawFixed'; $list.ItemHeight = 42; $list.IntegralHeight = $false
$current = if ($data.current) { [int]$data.current } else { 0 }
$ids = @(0); $names = @('No event'); $dates = @("today's date, no event open"); $notes = @(''); $playable = @($true)
[void]$list.Items.Add('No event')
foreach ($e in $data.events) {
    [void]$list.Items.Add([string]$e.name)
    $ids += [int]$e.id; $names += [string]$e.name; $notes += [string]$e.note; $playable += [bool]$e.playable
    $dates += if ([int]$e.id -eq $current) { 'open now' } else { 'first ran {0} to {1}' -f $e.start, $e.end }
}
$list.Add_DrawItem({
    param($s, $ev)
    if ($ev.Index -lt 0) { return }
    $sel = ($ev.State -band [Windows.Forms.DrawItemState]::Selected) -ne 0
    $g = $ev.Graphics
    $b = New-Object Drawing.SolidBrush($(if ($sel) { [Drawing.Color]::FromArgb(40, 70, 105) } else { $panel }))
    $g.FillRectangle($b, $ev.Bounds); $b.Dispose()
    if ($sel) { $a = New-Object Drawing.SolidBrush($accent); $g.FillRectangle($a, $ev.Bounds.X, $ev.Bounds.Y, 4, $ev.Bounds.Height); $a.Dispose() }
    $i = $ev.Index
    $nb = New-Object Drawing.SolidBrush($(if ($playable[$i]) { $text } else { $dim }))
    $g.DrawString($names[$i], $bold, $nb, $ev.Bounds.X + 12, $ev.Bounds.Y + 3); $nb.Dispose()
    $db = New-Object Drawing.SolidBrush($(if ($notes[$i]) { $warn } elseif ($ids[$i] -eq $current) { $accent } else { $dim }))
    $sub = $dates[$i]; if ($notes[$i]) { $sub += '  -  see note' }
    $g.DrawString($sub, $small, $db, $ev.Bounds.X + 12, $ev.Bounds.Y + 22); $db.Dispose()
})
$form.Controls.Add($list)

# ---- the selected event's picture and details
$frame = New-Object Windows.Forms.Panel
$frame.Location = New-Object Drawing.Point(384, 20); $frame.Size = New-Object Drawing.Size(536, 372); $frame.BackColor = $panel
$pic = New-Object Windows.Forms.PictureBox
$pic.Dock = 'Fill'; $pic.SizeMode = 'Zoom'; $pic.BackColor = $panel
$frame.Controls.Add($pic)
$noPic = New-Label '' 0 160 536 40 (New-Object Drawing.Font('Segoe UI Light', 16)) $dim
$noPic.TextAlign = 'MiddleCenter'; $noPic.BackColor = $panel
$frame.Controls.Add($noPic); $noPic.BringToFront()
$form.Controls.Add($frame)
$title = New-Label '' 384 404 536 34 (New-Object Drawing.Font('Segoe UI Semibold', 16)) $text
$when = New-Label '' 386 440 534 20 $small $dim
$about = New-Label '' 386 466 534 60 $small $dim
$noteLbl = New-Label '' 386 526 534 36 $small $warn
$form.Controls.AddRange(@($title, $when, $about, $noteLbl))
$splash = @(Get-ChildItem $splashDir -File -Include *.png, *.jpg, *.jpeg -Recurse -ErrorAction SilentlyContinue)
function Get-Picture([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $null }
    try {
        $ms = New-Object IO.MemoryStream(, [IO.File]::ReadAllBytes($Path))
        return [Drawing.Image]::FromStream($ms)
    } catch { return $null }
}
if (-not $splash.Count) { $splash = @(Get-ChildItem $artDir -File -Filter *.png -ErrorAction SilentlyContinue) }
$noEventPic = if ($splash.Count) { Get-Picture ($splash | Get-Random).FullName } else { $null }
$showEvent = {
    $i = $list.SelectedIndex
    if ($i -lt 0) { return }
    $old = $pic.Image
    if ($ids[$i] -eq 0) { $img = $noEventPic }
    else { $img = Get-Picture (Join-Path $artDir ("{0}.png" -f $ids[$i])) }
    $pic.Image = $img
    if ($old -and $old -ne $noEventPic -and $old -ne $img) { $old.Dispose() }
    $noPic.Visible = -not $img
    $noPic.Text = if ($img) { '' } else { $names[$i] }
    $title.Text = $names[$i]
    $when.Text = if ($ids[$i] -eq 0) { "Plays on today's date without an event." } else { "Event $($ids[$i])  -  " + $dates[$i] }
    $about.Text = if ($ids[$i] -eq 0) { 'Daily resets, the weekly boss and the challenge tower keep rotating as usual.' }
                  else { 'Everything of it opens at once (story, stages, shop, missions, its battle pass) and stays open; days pass normally for daily resets.' }
    $noteLbl.Text = if ($notes[$i]) { 'Note: ' + $notes[$i] + '.' } else { '' }
}
$list.Add_SelectedIndexChanged($showEvent)

# ---- voices (tools\build_voice_pak.py; data\voice.json): new = as in 3.6, original = the first voice actors where
# their recordings exist (from your own 1.4 copy), mixed = a random pick per line each start
$voiceFile = Join-Path $PSScriptRoot 'data\voice.json'
$voiceModes = @('new', 'original', 'mixed')
$curVoice = 'new'
try { $curVoice = (Get-Content $voiceFile -Raw -ErrorAction Stop | ConvertFrom-Json).mode } catch {}
$form.Controls.Add((New-Label 'Voices' 20 566 120 18 $small $dim))
$voices = New-Object Windows.Forms.ComboBox
$voices.DropDownStyle = 'DropDownList'; $voices.FlatStyle = 'Flat'; $voices.BackColor = $panel; $voices.ForeColor = $text
$voices.Font = $small; $voices.Location = New-Object Drawing.Point(20, 584); $voices.Size = New-Object Drawing.Size(340, 24)
[void]$voices.Items.AddRange(@('New voices (as in 3.6)', 'Original voice actors (where they recorded)', 'Mixed (random each start)'))
$voices.SelectedIndex = [Math]::Max(0, [array]::IndexOf($voiceModes, [string]$curVoice))
$form.Controls.Add($voices)

$play = New-Object Windows.Forms.Button
$play.Text = 'PLAY'; $play.Font = New-Object Drawing.Font('Segoe UI Semibold', 13)
$play.Location = New-Object Drawing.Point(760, 566); $play.Size = New-Object Drawing.Size(160, 42)
Set-Flat $play $accent $bg
$play.FlatAppearance.BorderSize = 0
$form.AcceptButton = $play; $form.Controls.Add($play)

# ---- which game versions were found (games\<version>\), what is missing without them, and the risk notice
$sep = New-Object Windows.Forms.Panel
$sep.Location = New-Object Drawing.Point(20, 624); $sep.Size = New-Object Drawing.Size(900, 1); $sep.BackColor = $line
$form.Controls.Add($sep)
$root = Split-Path $PSScriptRoot
$found = { param($names) @($names | Where-Object { Test-Path (Join-Path (Join-Path $root $_) 'Game\Content\Paks') }).Count -gt 0 }
$mods = Join-Path $root 'work\v36_run\Game\Content\Paks\mods'
$versions = @(
    @('3.6', $true, 'found (the game itself)', ''),
    @('3.5', (& $found @('games\3.5', 'game_v35')), 'found: the story lines 3.6 cut are restored',
     'not found: the story lines 3.6 cut stay cut. Put a 3.5 copy in games\3.5 to add them'),
    @('1.4', (& $found @('games\1.4', 'game_v14')), 'found: events 1-4 and the original voices',
     'not found: events 1-4 and the original voices are not available. Put a 1.4 copy in games\1.4 to add them')
)
$y = 632
foreach ($v in $versions) {
    $ok = [bool]$v[1]
    $form.Controls.Add((New-Label ($(if ($ok) { [char]0x2714 } else { [char]0x2716 }) + '  ' + $v[0]) 20 $y 60 18 $small $(if ($ok) { $accent } else { $warn })))
    $form.Controls.Add((New-Label $(if ($ok) { $v[2] } else { $v[3] }) 80 $y 840 18 $small $(if ($ok) { $dim } else { $warn })))
    $y += 19
}
$form.Controls.Add((New-Label ([string][char]0x26A0 + '  Unofficial fan project: use it at your own risk. No game files come with Snowpeak; everything is built on this PC from your own copies of the game (a missing version is built the next time you start after adding it).') 20 ($y + 8) 900 40 $small $text))

# events whose screen no longer exists: explain instead of starting
$explain = {
    $i = $list.SelectedIndex
    if ($i -lt 0 -or -not $notes[$i]) { return $true }
    [void][Windows.Forms.MessageBox]::Show($form, $names[$i] + ': ' + $notes[$i] + '.', 'Snowpeak')
    return [bool]$playable[$i]
}
$finish = { if (& $explain) { $form.DialogResult = [Windows.Forms.DialogResult]::OK; $form.Close() } }
$play.Add_Click($finish)
$list.Add_DoubleClick($finish)

$list.SelectedIndex = [Math]::Max(0, [array]::IndexOf($ids, $current))
& $showEvent
if (-not $pids.Count) { & $addNew } else { & $showName }     # no account yet: start with a new one
$form.Add_Shown({ $form.Activate(); [void]$list.Focus() })

if ($form.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { Write-Output "account and event: unchanged ($current)"; return }
# account: a new one is made (created at its first login), or the chosen one is remembered
if ($accts.SelectedIndex -ge 0) {
    $pick = $pids[$accts.SelectedIndex]
    if ($pick -eq -1) { Write-Output ('account: ' + (& $Python -I $ptool --new $(if ($nameBox.Text.Trim()) { $nameBox.Text.Trim() } else { 'Adjutant' }))) }
    elseif ($pick -ne $curPid -or -not $pdata.current) { Write-Output ('account: ' + (& $Python -I $ptool $pick)) }
    else { Write-Output "account: unchanged ($curPid)" }
} else {
    Write-Output ('account: ' + (& $Python -I $ptool --new 'Adjutant'))    # no account yet: a new one
}
$vmode = $voiceModes[$voices.SelectedIndex]
if ($vmode -ne $curVoice) {
    Set-Content -LiteralPath $voiceFile -Value (@{ mode = $vmode; share = 0.5 } | ConvertTo-Json -Compress) -Encoding ASCII
}
Write-Output "voices: $vmode"
$chosen = $ids[$list.SelectedIndex]
if ($chosen -eq $current) { Write-Output "event: unchanged ($current)"; return }
$arg = if ($chosen -eq 0) { 'off' } else { "$chosen" }
& $Python -I $tool $arg | Out-Null
Write-Output ("event: " + $names[$list.SelectedIndex])
