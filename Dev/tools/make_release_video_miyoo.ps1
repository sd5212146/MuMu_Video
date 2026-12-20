# Release MuMuVideo for MIYOO: stage App/MuMuVideo + Readme -> single zip.
# Usage: .\make_release_video_miyoo.ps1
#
# Keep this file ASCII-only: PowerShell 5.1 mis-parses UTF-8-no-BOM scripts
# that contain Chinese inside double-quoted strings (bogus "< operator" error).
#
# Layout on the SD card (user unzips at the SD root):
#   App/MuMuVideo/  main.py core/ ui/ launch.sh config.json icon.png logo.png
#                   libmpv-rkmpp-miyoo.tar.gz   <- ~40MB bundled libmpv 0.35 + ffmpeg6 (rkmpp hw decode)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$src     = 'e:\Program\MuMuVideo-Open\miyoo'
$deps    = 'e:\Program\MuMuVideo-Open\Dev\deps'
$tools   = 'e:\Program\MuMuVideo-Open\Dev\tools'
$release = 'e:\Program\MuMuVideo-Open\Dev\release'
$docSrc  = "$tools\readme-miyoo.txt"
$updata  = "$tools\Updata.txt"
$bundle  = Join-Path $deps 'libmpv-rkmpp-miyoo.tar.gz'

$version = (Select-String -Path "$src\core\config.py" -Pattern '^VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
if ($version -match '4') { throw "version $version contains digit 4 (not allowed)" }
Write-Host "=== packaging MuMuVideo-MIYOO v$version ==="

$stage = Join-Path $release '_stage_video_miyoo'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
$app = Join-Path $stage 'App\MuMuVideo'
New-Item -ItemType Directory -Force -Path $app | Out-Null

Copy-Item "$src\core" $app -Recurse
Copy-Item "$src\ui" $app -Recurse
foreach ($f in @('main.py', 'logo.png', 'launch.sh', 'config.json', 'icon.png')) {
    if (-not (Test-Path "$src\$f")) { throw "missing $src\$f" }
    Copy-Item "$src\$f" $app
}
Get-ChildItem -Path $app -Recurse -Directory -Filter '__pycache__' |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

if (-not (Test-Path $bundle)) { throw "missing dependency bundle: $bundle" }
Copy-Item $bundle $app
Write-Host ("  bundle: {0:N1} MB" -f ((Get-Item $bundle).Length / 1MB))

# .sh / .py must be LF
Get-ChildItem -Path $stage -Recurse -Include *.sh, *.py | ForEach-Object {
    $t = [IO.File]::ReadAllText($_.FullName) -replace "`r`n", "`n"
    [IO.File]::WriteAllText($_.FullName, $t)
}

# Readme: sync the version token on line 1 into the staged copy
if (Test-Path $docSrc) {
    $lines = @(Get-Content $docSrc -Encoding UTF8)
    if ($lines.Count -gt 0 -and $lines[0] -match 'v\d+\.\d+\.\d+[A-Za-z]?') {
        $lines[0] = $lines[0] -replace 'v\d+\.\d+\.\d+[A-Za-z]?', "v$version"
    }
    [IO.File]::WriteAllLines((Join-Path $stage 'Readme.txt'), $lines,
        (New-Object Text.UTF8Encoding($false)))
    Write-Host "  Readme staged with v$version (source untouched)"
} else {
    Write-Warning "no Readme source at $docSrc - package will lack it"
}

# Updata.txt (changelog) staged at zip root, packaged alongside Readme
if (Test-Path $updata) {
    Copy-Item $updata (Join-Path $stage 'Updata.txt') -Force
    Write-Host '  Updata staged'
} else {
    Write-Warning "no Updata source at $updata - package will lack it"
}

$zipPath = Join-Path $release ("MuMuVideo-MIYOO v{0}.zip" -f $version)
Get-ChildItem $release -Filter 'MuMuVideo-MIYOO v*.zip' -File |
    Where-Object { $_.FullName -ne $zipPath } | ForEach-Object {
        Remove-Item $_.FullName -Force; Write-Host "  removed stale $($_.Name)" }
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

# Entries use forward slashes on purpose: Compress-Archive writes backslashes,
# which unzip on Linux turns into one file literally named "App\MuMuVideo\..."
$fs = [IO.File]::Open($zipPath, [IO.FileMode]::Create)
$arch = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
$n = 0
try {
    Get-ChildItem -Path $stage -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($stage.Length + 1).Replace('\', '/')
        $e = $arch.CreateEntry($rel, [IO.Compression.CompressionLevel]::Optimal)
        $es = $e.Open(); $in = [IO.File]::OpenRead($_.FullName)
        $in.CopyTo($es); $in.Close(); $es.Close()
        $script:n++
    }
} finally { $arch.Dispose(); $fs.Close() }

Remove-Item $stage -Recurse -Force
if ($n -lt 18) { throw "zip only got $n entries - staging looks incomplete" }
Write-Host ("  zip: {0}  ({1} entries, {2:N2} MB)" -f (Split-Path $zipPath -Leaf),
    $n, ((Get-Item $zipPath).Length / 1MB))
Get-ChildItem $release | Select-Object Name, @{n='MB';e={[math]::Round($_.Length/1MB,2)}}
