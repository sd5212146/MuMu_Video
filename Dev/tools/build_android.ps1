<#
.SYNOPSIS
  打安卓版 MuMuVideo 的 APK(debug / release),并拷进 release\ 目录。
.DESCRIPTION
  本机系统 JAVA_HOME 还挂在 JDK 8 上,Gradle 起不来,所以脚本内部把
  JAVA_HOME 指到 Android Studio 自带的 JDK 21。日志写 Dev\_scratch\logs\,
  出错时用 Dev\tools\read_build_err.py 看被截断的错误行。
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File Dev\tools\build_android.ps1
  powershell -ExecutionPolicy Bypass -File Dev\tools\build_android.ps1 -Type release
#>
param(
    [ValidateSet("debug", "release")]
    [string]$Type = "debug",
    [string]$Jdk = 'C:\Program Files\Android\Android Studio\jbr'
)

$ErrorActionPreference = 'Stop'
$dev = Split-Path -Parent $PSScriptRoot   # Dev\
$root = Split-Path -Parent $dev           # 仓库根(android / h700 / miyoo 所在)
$proj = Join-Path $root 'android'
$log = Join-Path $dev '_scratch\logs\build_android.txt'
New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null

if (-not (Test-Path (Join-Path $Jdk 'bin\java.exe'))) {
    throw "找不到 JDK:$Jdk(改 -Jdk 指到 Android Studio 的 jbr 或任意 JDK 17+)"
}
$env:JAVA_HOME = $Jdk
$env:Path = "$Jdk\bin;$env:Path"

$task = 'assemble' + $Type.Substring(0, 1).ToUpper() + $Type.Substring(1)
Set-Location $proj
Write-Host "== gradlew $task =="
& .\gradlew.bat --console=plain $task 2>&1 |
    Out-File -FilePath $log -Encoding utf8 -Width 4000
Get-Content $log | Select-Object -Last 25

$apk = Join-Path $proj "app\build\outputs\apk\$Type\MuMuVideo-$Type.apk"
$raw = Join-Path $proj "app\build\outputs\apk\$Type\app-$Type.apk"
if (-not (Test-Path $raw)) {
    Write-Host "打包失败,看 $log"
    exit 1
}

# 版本号从 config 里取,和界面显示保持同源
$cfg = Get-Content (Join-Path $proj 'app\src\main\kotlin\com\mumu\video\core\Cfg.kt') -Raw
$ver = [regex]::Match($cfg, 'const val VERSION = "([^"]+)"').Groups[1].Value
if ($ver -match '4') { throw "版本号 $ver 含数字 4(项目约定:版本号各位不得出现 4)" }

$outDir = Join-Path $dev 'release'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
Copy-Item $raw $apk -Force
$named = Join-Path $outDir ("MuMuVideo-Android v$ver-$Type.apk")
Copy-Item $raw $named -Force
$mb = [math]::Round((Get-Item $named).Length / 1MB, 1)
Write-Host "APK: $named  ($mb MB)"
