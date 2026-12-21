# Package MuMuVideo for Android: MuMuVideo-Android v<ver>.apk + Readme.txt + Updata.txt -> single zip.
# Usage: .\make_release_android.ps1   (run build_android.ps1 -Type release first)
#
# Keep this file ASCII-only: PowerShell 5.1 mis-parses UTF-8-no-BOM scripts
# that contain Chinese inside double-quoted strings (bogus "< operator" error).
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$root    = 'e:\Program\MuMuVideo-Open'
$tools   = Join-Path $root 'Dev\tools'
$release = Join-Path $root 'Dev\release'
$cfg     = Join-Path $root 'android\app\src\main\kotlin\com\mumu\video\core\Cfg.kt'
$apkOut  = Join-Path $root 'android\app\build\outputs\apk\release\app-release.apk'
$docSrc  = Join-Path $tools 'readme-android.txt'
$updata  = Join-Path $tools 'Updata.txt'

$version = [regex]::Match((Get-Content $cfg -Raw), 'const val VERSION = "([^"]+)"').Groups[1].Value
if (-not $version) { throw "cannot read VERSION from $cfg" }
if ($version -match '4') { throw "version $version contains digit 4 (not allowed)" }
Write-Host "=== packaging MuMuVideo-Android v$version ==="

$apk = Join-Path $release ("MuMuVideo-Android v{0}-release.apk" -f $version)
if (-not (Test-Path $apk)) {
    if (Test-Path $apkOut) { $apk = $apkOut } else {
        throw "missing release apk: run Dev\tools\build_android.ps1 -Type release first"
    }
}

$stage = Join-Path $release '_stage_video_android'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
# APK keeps the release-style name inside the zip (user request since v0.3.3a),
# so what people see after unzipping matches the file on the Releases page.
$apkInZip = "MuMuVideo-Android v{0}.apk" -f $version
Copy-Item $apk (Join-Path $stage $apkInZip) -Force

# Readme: sync the version token on line 1 into the staged copy
if (-not (Test-Path $docSrc)) { throw "missing Readme source: $docSrc" }
$lines = @(Get-Content $docSrc -Encoding UTF8)
if ($lines.Count -gt 0 -and $lines[0] -match 'v\d+\.\d+\.\d+[A-Za-z]?') {
    $lines[0] = $lines[0] -replace 'v\d+\.\d+\.\d+[A-Za-z]?', "v$version"
}
[IO.File]::WriteAllLines((Join-Path $stage 'Readme.txt'), $lines,
    (New-Object Text.UTF8Encoding($false)))

# Updata.txt (changelog) staged at zip root, packaged alongside Readme
if (Test-Path $updata) {
    Copy-Item $updata (Join-Path $stage 'Updata.txt') -Force
    Write-Host '  Updata staged'
} else {
    Write-Warning "no Updata source at $updata - package will lack it"
}

$zipPath = Join-Path $release ("MuMuVideo-Android v{0}.zip" -f $version)
Get-ChildItem $release -Filter 'MuMuVideo-Android v*.zip' -File |
    Where-Object { $_.FullName -ne $zipPath } | ForEach-Object {
        Remove-Item $_.FullName -Force; Write-Host "  removed stale $($_.Name)" }
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

# Entries use forward slashes on purpose: Compress-Archive writes backslashes,
# which unzip on Linux turns into one file literally named "MuMuVideo-Android...\..." etc.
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
# release\ holds only the zip: drop loose APKs of the same line
Get-ChildItem $release -Filter 'MuMuVideo-Android v*.apk' -File | ForEach-Object {
    Remove-Item $_.FullName -Force; Write-Host "  removed loose $($_.Name)" }
if ($n -lt 3) { throw "zip only got $n entries - staging looks incomplete" }
Write-Host ("  zip: {0}  ({1} entries, {2:N2} MB)" -f (Split-Path $zipPath -Leaf),
    $n, ((Get-Item $zipPath).Length / 1MB))
Get-ChildItem $release | Select-Object Name, @{n='MB';e={[math]::Round($_.Length/1MB,2)}}
