# Deploy MuMuVideo-Miyoo to /mnt/sdcard/App/MuMuVideo/
# Usage: .\deploy_video_miyoo.ps1 [-Device serial]
# Note: the bundled libmpv dependency pack is 82MB; skipped when the device
# already has a file of the same size (saves ~20s on every deploy).
#
# IMPORTANT: keep this file ASCII-only. Observed while porting: a UTF-8-no-BOM
# .ps1 with Chinese *inside double-quoted strings* made PowerShell 5.1 fail to
# parse, reporting a bogus "< operator" error on a later line (the Chinese in
# plain comments is fine - the other tools/*.ps1 files have those). Rather than
# chase the encoding, keep strings ASCII.
param(
    [string]$Device = "7ba545be793bd641",
    [string]$Src = "e:\Program\MuMuVideo-Open\miyoo",
    [string]$Dst = "/mnt/sdcard/App/MuMuVideo"
)
$ErrorActionPreference = "Stop"
$version = (Select-String -Path "$Src\core\config.py" -Pattern '^VERSION = "([^"]+)"').Matches[0].Groups[1].Value
if ($version -match '4') { throw "version $version contains digit 4 (not allowed)" }
Write-Host "=== deploy MIYOO video v$version -> ${Dst} ==="

# Push top-level items one by one. Pitfall: `adb push <local dir> <remote>/`
# pushes the CONTENTS (flattening core/*.py into the app root), so directories
# must target $Dst/<name>. MuMuVideo.sh is the H700 launcher - not pushed.
Get-ChildItem $Src | Where-Object { $_.Name -notin @("__pycache__", "MuMuVideo.sh", "libmpv-miyoo.tar.gz", "libmpv-rkmpp-miyoo.tar.gz") } | ForEach-Object {
    $target = if ($_.PSIsContainer) { "$Dst/$($_.Name)" } else { "$Dst/" }
    adb -s $Device push $_.FullName $target | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "push failed: $($_.Name)" }
    Write-Host "  pushed $($_.Name) -> $target"
}

# Bundled libmpv dependency pack (rkmpp ~40MB): skip when already on the device
$root   = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$bundle = Join-Path $root 'Dev\deps\libmpv-rkmpp-miyoo.tar.gz'
if (-not (Test-Path $bundle)) { throw "missing bundle: $bundle" }
$size = (Get-Item $bundle).Length
$remote = (adb -s $Device shell "stat -c %s $Dst/libmpv-rkmpp-miyoo.tar.gz 2>/dev/null") -join ''
if ($remote.Trim() -eq "$size") {
    Write-Host "  bundle already on device ($size bytes), skipped"
} else {
    Write-Host "  uploading libmpv bundle $([math]::Round($size/1MB,1)) MB ..."
    adb -s $Device push $bundle "$Dst/" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "push bundle failed" }
}

# Drop pyc / CRLF leftovers; launch.sh must be LF and executable
adb -s $Device shell "find $Dst -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null; find $Dst -name '*.pyc' -delete 2>/dev/null; tr -d '\r' < $Dst/launch.sh > /tmp/l.sh; mv /tmp/l.sh $Dst/launch.sh; chmod +x $Dst/launch.sh; ls $Dst"
$dev = (adb -s $Device shell "grep '^VERSION' $Dst/core/config.py") -join ''
Write-Host "  device config.py: $dev"
if (-not $dev.Contains($version)) { throw "device version is not $version" }
Write-Host "=== deploy done ==="
