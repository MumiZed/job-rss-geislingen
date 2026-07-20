$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$cloudflaredPath = Join-Path $projectRoot 'tools\cloudflared.exe'
$serverScript = Join-Path $projectRoot 'server.py'
$publicPort = 8788
$stopped = 0

$tunnels = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq 'cloudflared.exe' -and
    $_.ExecutablePath -eq $cloudflaredPath -and
    $_.CommandLine -match "127\.0\.0\.1:$publicPort"
}
foreach ($tunnel in $tunnels) {
    Stop-Process -Id $tunnel.ProcessId -Force
    $stopped++
}

$listener = Get-NetTCPConnection -State Listen -LocalPort $publicPort -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    $serverProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    if ($serverProcess.CommandLine -match [regex]::Escape($serverScript)) {
        $parentProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$($serverProcess.ParentProcessId)" -ErrorAction SilentlyContinue
        Stop-Process -Id $serverProcess.ProcessId -Force
        $stopped++
        if ($parentProcess -and $parentProcess.CommandLine -match [regex]::Escape($serverScript)) {
            Stop-Process -Id $parentProcess.ProcessId -Force
            $stopped++
        }
    }
}

Write-Host "$stopped oeffentliche Job-RSS-Prozesse beendet."

