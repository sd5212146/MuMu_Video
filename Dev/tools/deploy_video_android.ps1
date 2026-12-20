<#
.SYNOPSIS
  装并启动安卓版 MuMuVideo,顺带拉 logcat。
.DESCRIPTION
  adb 优先用 PATH 里的,找不到再回落到 SDK 的 platform-tools。
  装完自动起 Activity;-Log 会把最近的应用日志打出来(排崩溃就靠这个)。
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video_android.ps1
  powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video_android.ps1 -Log
  powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video_android.ps1 -Serial 1234ABCD
#>
param(
    [string]$Serial = '',
    [ValidateSet("debug", "release")]
    [string]$Type = 'release',
    [switch]$Log,
    [switch]$NoStart
)

$ErrorActionPreference = 'Stop'
$dev = Split-Path -Parent $PSScriptRoot   # Dev\
$root = Split-Path -Parent $dev           # 仓库根

# adb 优先用 SDK 里的 platform-tools:本机 System32 那个是老版(server 32),
# 和 SDK 的 client 41 不同代会互相杀 daemon,报 "adb server version doesn't match"。
$adb = $null
$cand = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
if (Test-Path $cand) { $adb = $cand }
if (-not $adb) { $adb = (Get-Command adb -ErrorAction SilentlyContinue).Source }
if (-not $adb) { throw '找不到 adb,请装 Android SDK platform-tools 或把它加进 PATH' }
Write-Host "adb: $adb"

function Adb([string[]]$args2) {
    $a = @()
    if ($Serial) { $a += @('-s', $Serial) }
    $a += $args2
    & $adb @a
}

$devs = (Adb @('devices')) | Select-Object -Skip 1 | Where-Object { $_ -match '\sdevice$' }
if (-not $devs) { Write-Host '没有已授权的 adb 设备(手机要开 USB 调试并允许连接)'; exit 1 }
Write-Host ("设备: " + ($devs -join ' | '))

$cfg = Get-Content (Join-Path $root 'android\app\src\main\kotlin\com\mumu\video\core\Cfg.kt') -Raw
$ver = [regex]::Match($cfg, 'const val VERSION = "([^"]+)"').Groups[1].Value
$apk = Join-Path $dev "release\MuMuVideo-Android v$ver-$Type.apk"
if (-not (Test-Path $apk)) {
    Write-Host "找不到 $apk,先跑 Dev\tools\build_android.ps1 -Type $Type"
    exit 1
}

Write-Host "== install =="
Adb @('install', '-r', '-t', '-g', $apk) | Out-Host

if (-not $NoStart) {
    Write-Host "== start =="
    Adb @('shell', 'am', 'force-stop', 'com.mumu.video') | Out-Null
    Adb @('shell', 'am', 'start', '-n', 'com.mumu.video/.MainActivity') | Out-Host
}

if ($Log) {
    Write-Host "== logcat (MuMuVideo) =="
    Adb @('logcat', '-d', '-s', 'MuMuVideo:V', 'AndroidRuntime:E', '*:S') |
        Select-Object -Last 80 | Out-Host
}
