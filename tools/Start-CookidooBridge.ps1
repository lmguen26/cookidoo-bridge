param(
    [string]$Database = (Join-Path $env:LOCALAPPDATA 'CookidooBridge\family.sqlite3'),
    [int]$Port = 8766,
    [string]$Listen = '127.0.0.1',
    [string]$HttpsHost,
    [string]$Certificate,
    [string]$PrivateKey,
    [switch]$NoBrowser,
    [switch]$EnableCookidooSync
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$cook = Join-Path $root '.bridge-tools\cook.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Executer Install-CookidooBridge.ps1 avant le lancement rapide.' }
if (Test-Path -LiteralPath $cook) { $env:COOKCLI = $cook }
$buildJson = & $python (Join-Path $root 'local\bridge_build.py')
if ($LASTEXITCODE -ne 0) { throw 'Impossible de verifier la version.' }
$build = $buildJson | ConvertFrom-Json
if (-not $build.commit -or $build.dirty -ne $false) {
    throw 'Version Git non verifiable ou fichiers modifies. Corriger avant lancement.'
}
Write-Host ("Cookidoo Bridge V{0} | commit {1}" -f $build.version, $build.commit) -ForegroundColor Green
Write-Host "Code : $root"
Write-Host "SQLite : $Database"
if ($Port -gt 0 -and (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)) {
    throw "Port $Port deja occupe. Fermer l ancienne instance avant de relancer."
}
$arguments = @((Join-Path $root 'local\unified_bridge.py'), '--db', $Database, '--port', $Port, '--listen', $Listen)
if ($HttpsHost -or $Certificate -or $PrivateKey -or $Listen -ne '127.0.0.1') {
    if (-not ($HttpsHost -and $Certificate -and $PrivateKey)) { throw 'Hote HTTPS, certificat et cle requis.' }
    $arguments += @('--https-host', $HttpsHost, '--cert', $Certificate, '--key', $PrivateKey)
}
if ($NoBrowser) { $arguments += '--no-browser' }
if ($EnableCookidooSync) { $arguments += '--enable-cookidoo-sync' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw "Cookidoo Bridge a quitte avec le code $LASTEXITCODE." }
