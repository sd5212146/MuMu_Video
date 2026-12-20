# 把本地 .sh 推到 MIYOO(adb)并执行。用法: .\adbsh.ps1 -Script ..\_tmp\x.sh [-Timeout 60] [-Device]
param(
    [Parameter(Mandatory = $true)][string]$Script,
    [int]$Timeout = 120,
    [string]$Device = "7ba545be793bd641"
)
$ErrorActionPreference = "Stop"
# 设备侧输出是 UTF-8,PS 5.1 控制台默认 GBK 会把中文打成乱码
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
if (-not (Test-Path $Script)) { throw "no such script: $Script" }
$name = "mu_" + [IO.Path]::GetFileNameWithoutExtension($Script) + ".sh"
adb -s $Device push $Script "/tmp/$name" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "adb push failed" }
$out = & adb -s $Device shell "tr -d '\r' < /tmp/$name > /tmp/$name.run; sh /tmp/$name.run 2>&1"
Write-Output $out
