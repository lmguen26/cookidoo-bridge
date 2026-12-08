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
$arguments = @((Join-Path $root 'local\unified_bridge.py'), '--db', $Database, '--port', $Port, '--listen', $Listen)
if ($HttpsHost -or $Certificate -or $PrivateKey -or $Listen -ne '127.0.0.1') {
    if (-not ($HttpsHost -and $Certificate -and $PrivateKey)) { throw 'Hote HTTPS, certificat et cle requis.' }
    $arguments += @('--https-host', $HttpsHost, '--cert', $Certificate, '--key', $PrivateKey)
}
if ($NoBrowser) { $arguments += '--no-browser' }
if ($EnableCookidooSync) { $arguments += '--enable-cookidoo-sync' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw "Cookidoo Bridge a quitte avec le code $LASTEXITCODE." }
