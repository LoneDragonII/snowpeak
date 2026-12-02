# Splash window shown while Snowpeak sets up and starts: a random image from art\ (or, without any, an event banner
# made from your own game files) plus a status line.
# The status comes from a text file the launcher writes; the window closes when the file says CLOSE or disappears.
param([Parameter(Mandatory)][string]$StatusFile)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

# png/jpg/bmp/gif (animated) directly; webp through Windows' own image codecs (built into Windows 11); mp4 plays muted
# and looped. A file that cannot be shown is skipped for another one.
$arts = @(Get-ChildItem (Join-Path $PSScriptRoot '..\art') -File -ErrorAction SilentlyContinue |
          Where-Object { $_.Extension -match '^\.(png|jpe?g|bmp|gif|webp|mp4)$' } | Get-Random -Count 1000 -ErrorAction SilentlyContinue)
# no pictures of your own in art\: the event banners setup made from your game files (data\event_art)
if (-not $arts.Count) {
    $arts = @(Get-ChildItem (Join-Path $PSScriptRoot 'data\event_art') -File -Filter *.png -ErrorAction SilentlyContinue | Get-Random -Count 1000 -ErrorAction SilentlyContinue)
}

function Load-Picture($f) {
    if ($f.Extension -ne '.webp') { return [Drawing.Image]::FromFile($f.FullName) }
    Add-Type -AssemblyName PresentationCore
    $in = [IO.File]::OpenRead($f.FullName)
    try {
        $frame = [Windows.Media.Imaging.BitmapDecoder]::Create($in, 'None', 'OnLoad').Frames[0]
        $enc = New-Object Windows.Media.Imaging.PngBitmapEncoder
        $enc.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($frame))
        $ms = New-Object IO.MemoryStream; $enc.Save($ms); $ms.Position = 0
        return [Drawing.Image]::FromStream($ms)
    } finally { $in.Close() }
}

function New-Video($f, $w, $h) {
    Add-Type -AssemblyName PresentationCore, PresentationFramework, WindowsFormsIntegration
    $me = New-Object Windows.Controls.MediaElement
    $me.Source = New-Object Uri($f.FullName); $me.IsMuted = $true; $me.Stretch = 'Uniform'
    $me.LoadedBehavior = 'Manual'; $me.UnloadedBehavior = 'Manual'
    $me.Add_MediaEnded({ $this.Position = [TimeSpan]::Zero; $this.Play() })
    $host_ = New-Object Windows.Forms.Integration.ElementHost
    $host_.Location = New-Object Drawing.Point(0, 0); $host_.Size = New-Object Drawing.Size($w, $h)
    $host_.BackColor = [Drawing.Color]::FromArgb(24, 26, 34); $host_.Child = $me
    $me.Play()
    return $host_
}

$form = New-Object Windows.Forms.Form
$form.FormBorderStyle = 'None'; $form.StartPosition = 'CenterScreen'; $form.TopMost = $true
$form.ShowInTaskbar = $true; $form.Text = 'Snowpeak'
$form.BackColor = [Drawing.Color]::FromArgb(24, 26, 34)
$size = 360
$form.ClientSize = New-Object Drawing.Size($size, ($size + 70))

foreach ($art in $arts) {
    try {
        if ($art.Extension -eq '.mp4') { $form.Controls.Add((New-Video $art $size $size)); break }
        $pic = New-Object Windows.Forms.PictureBox
        $pic.SizeMode = 'Zoom'; $pic.Location = New-Object Drawing.Point(0, 0); $pic.Size = New-Object Drawing.Size($size, $size)
        $pic.Image = Load-Picture $art
        $form.Controls.Add($pic); break
    } catch { continue }
}
$title = New-Object Windows.Forms.Label
$title.Text = 'Snowpeak'; $title.ForeColor = [Drawing.Color]::White
$title.Font = New-Object Drawing.Font('Segoe UI', 13, [Drawing.FontStyle]::Bold)
$title.Location = New-Object Drawing.Point(12, ($size + 6)); $title.AutoSize = $true
$form.Controls.Add($title)
$status = New-Object Windows.Forms.Label
$status.ForeColor = [Drawing.Color]::FromArgb(190, 196, 210); $status.Font = New-Object Drawing.Font('Segoe UI', 9)
$status.Location = New-Object Drawing.Point(12, ($size + 38)); $status.Size = New-Object Drawing.Size(($size - 24), 22)
$status.Text = 'Starting...'
$form.Controls.Add($status)

$timer = New-Object Windows.Forms.Timer
$timer.Interval = 250
$timer.Add_Tick({
    if (-not (Test-Path $StatusFile)) { $form.Close(); return }
    try { $line = (Get-Content $StatusFile -Raw -ErrorAction Stop).Trim() } catch { return }
    if ($line -eq 'CLOSE') { $form.Close(); return }
    if ($line -and $status.Text -ne $line) { $status.Text = $line }
})
$timer.Start()
[void]$form.ShowDialog()
