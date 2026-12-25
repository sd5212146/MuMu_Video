# MuMuVideo-Switch release packer (Nintendo Switch / libnx homebrew)
# Usage:
#   .\make_release_switch.ps1                     # clean release build (DEBUG_CMD=0) + zip
#   .\make_release_switch.ps1 -Version 0.3.3a     # explicit version (no digit 4)
#   .\make_release_switch.ps1 -KeepDebug          # leave the release build afterwards
# Paths derive from this script's own folder (Dev\tools):
#   devRoot = Dev\, projRoot = repo root\, Switch source = switch\.
# Output: Dev\release\MuMuVideo-Switch v<ver>.zip  (SD layout: switch\ + docs + LICENSE)
param(
    [string]$Version = "",
    [switch]$KeepDebug
)

$ErrorActionPreference = "Stop"
$Tools = $PSScriptRoot                  # Dev\tools
$Dev   = Split-Path $Tools -Parent      # Dev
$Proj  = Split-Path $Dev -Parent        # repo root
$Up    = Join-Path $Proj "switch"
$Rel   = Join-Path $Dev "release"
$Stage = Join-Path $Dev "_scratch\switch_stage"   # SD layout staging (throwaway)

# 1. resolve version from settings.h if not given
if (-not $Version) {
    $m = Select-String -Path (Join-Path $Up "source\settings.h") -Pattern '#define MUMU_VERSION "([^"]+)"' | Select-Object -First 1
    if (-not $m) { throw "switch/source/settings.h: MUMU_VERSION not found" }
    $Version = $m.Matches[0].Groups[1].Value
}
if ($Version -match "4") { throw "version must not contain digit 4 (user rule): $Version" }
$Name = "MuMuVideo-Switch v$Version"

# 2. clean release build inside WSL (DEBUG_CMD=0 -> no TCP 28500 debug channel)
function To-WslPath([string]$p) { '/mnt/' + $p[0].ToString().ToLower() + $p.Substring(2).Replace('\', '/') }
$WslSh = To-WslPath (Join-Path $Tools "build_switch.sh")
Write-Host ">> clean release build (DEBUG_CMD=0) via WSL ..."
$BashCmd = "sed -i 's/\r`$//' '$WslSh'; MAKE_EXTRA='DEBUG_CMD=0' bash '$WslSh' clean"
wsl -d kali-linux -u root bash -lc $BashCmd
if ($LASTEXITCODE -ne 0) { throw "build failed" }
$Nro = Join-Path $Up "MuMuVideo.nro"
if (-not (Test-Path $Nro)) { throw "no NRO produced: $Nro" }

# 3. stage the SD layout + docs
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $Stage "switch\MuMuVideo") | Out-Null
Copy-Item $Nro (Join-Path $Stage "switch\MuMuVideo.nro")
Copy-Item (Join-Path $Tools "readme-switch.txt") (Join-Path $Stage "switch\MuMuVideo\Readme.txt")
Copy-Item (Join-Path $Tools "readme-switch.txt") (Join-Path $Stage "Readme.txt")
Copy-Item (Join-Path $Tools "updata-switch.txt") (Join-Path $Stage "Updata.txt")
Copy-Item (Join-Path $Proj "LICENSE") (Join-Path $Stage "LICENSE")

# 4. zip with forward-slash entries (PS 5.1 Compress-Archive writes backslashes)
$ZipPath = Join-Path $Rel "$Name.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.IO.Compression
$zarc = [System.IO.Compression.ZipFile]::Open($ZipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $n = 0
    Get-ChildItem $Stage -Recurse -File |
        ForEach-Object {
            $entry = $_.FullName.Substring($Stage.Length + 1).Replace('\', '/')
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zarc, $_.FullName, $entry) | Out-Null
            $n++
        }
} finally { $zarc.Dispose() }
if ($n -lt 5) { throw "zip only got $n entries - staging looks incomplete" }
Write-Host ("  zip: {0}  ({1} entries, {2:N2} MB)" -f (Split-Path $ZipPath -Leaf), $n, ((Get-Item $ZipPath).Length / 1MB))

# 5. drop staging; release\ keeps exactly one Switch zip
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
Get-ChildItem $Rel -Filter 'MuMuVideo-Switch v*.zip' -File |
    Where-Object { $_.FullName -ne $ZipPath } |
    ForEach-Object { Remove-Item $_.FullName -Force; Write-Host "removed stale $($_.Name)" }

# 6. rebuild the debug (netloader) build afterwards unless -KeepDebug asked to keep release
if (-not $KeepDebug) {
    Write-Host ">> restoring debug build (DEBUG_CMD=1) for device testing ..."
    wsl -d kali-linux -u root bash -lc "bash '$WslSh'"
    if ($LASTEXITCODE -ne 0) { Write-Warning "debug rebuild failed; release zip is still built" }
}

Write-Host ""
Write-Host "== done =="
Get-ChildItem $Rel -File | Where-Object { $_.Name -like 'MuMuVideo-Switch*' } |
    ForEach-Object { "{0,9}  {1}" -f $_.Length, $_.Name }
