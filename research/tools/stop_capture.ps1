param([Parameter(Mandatory)][string]$Name)
$d = Join-Path $PSScriptRoot '..\captures'
$pids = (Get-Content "$d\$Name.pids") -split ' '
foreach ($p in $pids) { Stop-Process -Id ([int]$p) -ErrorAction SilentlyContinue }
Remove-Item "$d\$Name.pids" -ErrorAction SilentlyContinue
"stopped; $((Get-Item "$d\$Name.pcapng").Length) bytes"
