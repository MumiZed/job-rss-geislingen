$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$serverScript = Join-Path $projectRoot 'server.py'
$outputFile = Join-Path $projectRoot 'output\jobs.xml'

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $serverScript --once $outputFile
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $serverScript --once $outputFile
} else {
    Write-Error 'Python 3 wurde nicht gefunden. Bitte Python 3 installieren und erneut starten.'
}

