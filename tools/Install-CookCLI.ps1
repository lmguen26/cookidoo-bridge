param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$version = '0.42.0'
$architecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
if ($architecture -eq 'X64') { $arch = 'x86_64' }
elseif ($architecture -eq 'Arm64') { $arch = 'aarch64' }
else { throw "Architecture Windows non prise en charge : $architecture" }
$file = "cook-$version-windows-$arch.zip"
$base = "https://github.com/cooklang/cookcli/releases/download/v$version"
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('cookcli-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temporary | Out-Null
try {
    $archive = Join-Path $temporary $file
    Invoke-WebRequest -UseBasicParsing "$base/$file" -OutFile $archive
    Invoke-WebRequest -UseBasicParsing "$base/$file.sha256" -OutFile "$archive.sha256"
    $expected = ((Get-Content "$archive.sha256" -Raw).Trim() -split '\s+')[0]
    if ($expected -notmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash $archive -Algorithm SHA256).Hash -ne $expected) {
        throw 'Somme SHA-256 officielle incorrecte.'
    }
    $extracted = Join-Path $temporary 'extracted'
    Expand-Archive -LiteralPath $archive -DestinationPath $extracted
    $exe = Get-ChildItem -Path $extracted -Recurse -File -Filter cook.exe | Select-Object -First 1
    if (-not $exe) { throw 'cook.exe introuvable dans la distribution.' }
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    Copy-Item -LiteralPath $exe.FullName -Destination (Join-Path $Destination 'cook.exe') -Force
} finally {
    Remove-Item -LiteralPath $temporary -Recurse -Force
}
