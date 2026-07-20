$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$serverScript = Join-Path $projectRoot 'server.py'

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $serverScript
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $serverScript
} else {
    Write-Error 'Python 3 wurde nicht gefunden. Bitte Python 3 installieren und erneut starten.'
}

