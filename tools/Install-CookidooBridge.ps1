param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'CookidooBridge\application'),
    [string]$Database = (Join-Path $env:LOCALAPPDATA 'CookidooBridge\family.sqlite3'),
    [switch]$NoLaunch
)
$ErrorActionPreference = 'Stop'
$branch = 'feat/bridge-v0833-sqlite-explorer'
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
    if ($current -in @('feat/bridge-v080', 'feat/bridge-v081-ux-redesign', 'fix/bridge-v0811-weekly-recovery', 'fix/bridge-v0812-scenario-regeneration', 'feat/bridge-v082-cookidough', 'fix/bridge-v0821-release-diagnostics', 'fix/bridge-v083-stabilization', 'fix/bridge-v0831-sync-visibility', 'fix/bridge-v0832-batch-publish', 'main')) {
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
$upstream = Join-Path $binaryDir 'cookidough'
$pin = 'd1fc3b27cd428d8c694bcb60e918423dc7134012'
if (-not (Test-Path (Join-Path $upstream '.git'))) {
    git clone https://github.com/Poket-Jony/cookidough-mcp.git $upstream
    if ($LASTEXITCODE -ne 0) { throw 'Echec du telechargement Cookidough.' }
}
git -C $upstream checkout --detach $pin
if ($LASTEXITCODE -ne 0) { throw 'Echec du checkout Cookidough.' }
& $python -m pip install 'pydantic>=2.7' 'pydantic-settings>=2.4' 'recipe-scrapers>=15'
if ($LASTEXITCODE -ne 0) { throw 'Echec des dependances Cookidough.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependances incompatibles.' }
& $python (Join-Path $InstallDir 'local\unified_bridge.py') --db $Database --prepare-only
if ($LASTEXITCODE -ne 0) { throw 'Sauvegarde ou migration SQLite en echec.' }
git -C $InstallDir fetch origin "${branch}:refs/remotes/origin/$branch"
if ($LASTEXITCODE -ne 0) { throw 'Echec de la verification Git.' }
$installed = git -C $InstallDir rev-parse HEAD
$expected = git -C $InstallDir rev-parse "origin/$branch"
if ($LASTEXITCODE -ne 0 -or $installed -ne $expected) { throw 'Le commit installe ne correspond pas a la version distante.' }
$buildJson = & $python (Join-Path $InstallDir 'local\bridge_build.py')
if ($LASTEXITCODE -ne 0) { throw 'Identite de version indisponible.' }
$build = $buildJson | ConvertFrom-Json
if ($build.version -ne '0.8.3.3' -or $build.commit -ne $installed -or $build.dirty -ne $false) { throw 'Version installee incorrecte.' }
Write-Host ("Cookidoo Bridge V{0} | commit {1}" -f $build.version, $build.commit) -ForegroundColor Green
Write-Host "Code : $InstallDir"
Write-Host "SQLite : $Database"
git -C $InstallDir rev-parse --short HEAD
if (-not $NoLaunch) { & (Join-Path $InstallDir 'tools\Start-CookidooBridge.ps1') -Database $Database }
