$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$cloudflared = Join-Path $projectRoot 'tools\cloudflared.exe'
$serverScript = Join-Path $projectRoot 'server.py'
$publicPort = 8788

if (-not (Test-Path -LiteralPath $cloudflared)) {
    Write-Error 'cloudflared.exe fehlt im Ordner tools. Bitte zuerst die Einrichtung aus README.md ausführen.'
}

try {
    $null = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$publicPort/health" -TimeoutSec 2
} catch {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        Start-Process -FilePath 'py' -ArgumentList @('-3', $serverScript, '--port', $publicPort) -WorkingDirectory $projectRoot -WindowStyle Hidden | Out-Null
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        Start-Process -FilePath 'python' -ArgumentList @($serverScript, '--port', $publicPort) -WorkingDirectory $projectRoot -WindowStyle Hidden | Out-Null
    } else {
        Write-Error 'Python 3 wurde nicht gefunden.'
    }
    Start-Sleep -Seconds 2
}

Write-Host ''
Write-Host 'Cloudflare erzeugt jetzt eine temporaere oeffentliche Adresse.' -ForegroundColor Cyan
Write-Host 'Die Feed-Adresse endet auf /jobs.xml und gilt, solange dieses Fenster offen bleibt.' -ForegroundColor Cyan
Write-Host ''
& $cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$publicPort"
