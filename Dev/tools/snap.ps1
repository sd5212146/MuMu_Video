param([string]$Local = "snap")
# 抓设备真机屏幕到 Dev\_scratch\shot\<Local>\<Local>.png
# 注意:本设备画面走 Mali/disp,/dev/fb0 是黑的,fb 截图仅在前端异常时兜底
$ErrorActionPreference = 'Stop'
$tools   = $PSScriptRoot
$dev     = Split-Path -Parent $tools
$scratch = Join-Path $dev '_scratch'
& powershell -ExecutionPolicy Bypass -File "$tools\runsh.ps1" -Script "$tools\snap.sh" -Args2 "/tmp/mu_snap.png" -Timeout 60 | Out-Null
& powershell -ExecutionPolicy Bypass -File "$tools\get.ps1" "/tmp/mu_snap.png" "$scratch\shot\$Local"
$dst = "$scratch\shot\$Local\$Local.png"
Move-Item -Force "$scratch\shot\$Local\mu_snap.png" $dst -ErrorAction SilentlyContinue
if (Test-Path $dst) { Write-Host "SCREEN -> $dst  $((Get-Item $dst).Length) bytes" } else { Write-Host "SNAPSHOT FAILED" }
