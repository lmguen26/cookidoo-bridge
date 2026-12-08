param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'CookidooBridge\application'),
    [string]$Database = (Join-Path $env:LOCALAPPDATA 'CookidooBridge\family.sqlite3'),
    [switch]$NoLaunch
)
$ErrorActionPreference = 'Stop'
$branch = 'fix/bridge-v0811-weekly-recovery'
$repo = 'https://github.com/lmguen26/cookidoo-bridge.git'
if (-not (Test-Path -LiteralPath $InstallDir)) {
    git clone --branch $branch --single-branch $repo $InstallDir
    if ($LASTEXITCODE -ne 0) { throw 'Echec du telechargement Git.' }
} else {
    $actual = git -C $InstallDir remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $actual -ne $repo) { throw 'Le dossier ne correspond pas au depot attendu.' }
    $dirty = git -C $InstallDir status --porcelain
    if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Le dossier de travail contient des modifications locales.' }
    $current = git -C $InstallDir branch --show-current
    if ($LASTEXITCODE -ne 0) { throw 'Impossible de lire la branche active.' }
    if ($current -in @('feat/bridge-v080', 'feat/bridge-v081-ux-redesign')) {
        git -C $InstallDir fetch origin "${branch}:refs/remotes/origin/$branch"
        if ($LASTEXITCODE -ne 0) { throw 'Echec du telechargement de la nouvelle branche.' }
        git -C $InstallDir merge-base --is-ancestor HEAD "origin/$branch"
        if ($LASTEXITCODE -ne 0) { throw 'Le checkout precedent contient des commits absents de la nouvelle branche.' }
        git -C $InstallDir show-ref --verify --quiet "refs/heads/$branch"
        if ($LASTEXITCODE -eq 0) { git -C $InstallDir switch $branch }
        else { git -C $InstallDir switch -c $branch "origin/$branch" }
        if ($LASTEXITCODE -ne 0) { throw 'Echec de la selection de la nouvelle branche.' }
    } elseif ($current -ne $branch) { throw "Le dossier doit etre sur $branch." }
    git -C $InstallDir pull --ff-only origin $branch
    if ($LASTEXITCODE -ne 0) { throw 'Echec de la mise a jour Git.' }
}
$venv = Join-Path $InstallDir '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    py -3.13 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 est requis.' }
}
& $python -m pip install -r (Join-Path $InstallDir 'local\requirements-mcp.txt')
if ($LASTEXITCODE -ne 0) { throw 'Echec de l installation des dependances.' }
$binaryDir = Join-Path $InstallDir '.bridge-tools'
& (Join-Path $InstallDir 'tools\Install-CookCLI.ps1') -Destination $binaryDir
$env:COOKCLI = Join-Path $binaryDir 'cook.exe'
& $python (Join-Path $InstallDir 'local\unified_bridge.py') --db $Database --prepare-only
if ($LASTEXITCODE -ne 0) { throw 'Sauvegarde ou migration SQLite en echec.' }
if (-not $NoLaunch) { & (Join-Path $InstallDir 'tools\Start-CookidooBridge.ps1') -Database $Database }
