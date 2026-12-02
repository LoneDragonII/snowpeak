# Start a capture session: dumpcap on Ethernet (Valve ranges excluded) + Game.exe connection logger.
# Usage: powershell -ExecutionPolicy Bypass -File start_capture.ps1 -Name session2
param([Parameter(Mandatory)][string]$Name, [string]$Adapter = 'Ethernet')
$d = Join-Path $PSScriptRoot '..\captures'
New-Item -ItemType Directory -Force $d | Out-Null
$iface = '\Device\NPF_' + (Get-NetAdapter -Name $Adapter).InterfaceGuid
$valve = 'net 103.10.124.0/23 or net 155.133.224.0/19 or net 162.254.192.0/21 or net 185.25.180.0/22 or net 146.66.152.0/21 or net 208.64.200.0/21 or net 205.196.6.0/24 or net 190.217.32.0/22 or net 45.121.184.0/22'
$filter = "not ($valve)"
$cap = Start-Process 'C:\Program Files\Wireshark\dumpcap.exe' -ArgumentList '-i', $iface, '-f', "`"$filter`"", '-w', "$d\$Name.pcapng" -RedirectStandardError "$d\${Name}_dumpcap.txt" -WindowStyle Hidden -PassThru
$log = Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'connlog.ps1'), '-Out', "$d\${Name}_connections.csv" -WindowStyle Hidden -PassThru
"$($cap.Id) $($log.Id)" | Set-Content "$d\$Name.pids"
"capture pid $($cap.Id), logger pid $($log.Id)"
