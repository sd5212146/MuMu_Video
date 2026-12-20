param(
  [string]$Src = 'e:\Program\MuMuVideo-Open\h700',
  [string]$Ip = '192.168.0.116'
)
# 部署 h700 版本到掌机(与 deploy_video.ps1 同流程,但:
#   ① 源码路径指向本仓库的 h700,不是已失效的 H700-MUMU 旧路径;
#   ② 只打包上设备真正需要的 core/ ui/ main.py MuMuVideo.sh logo.png)
$ErrorActionPreference = 'Stop'
$tools   = Split-Path -Parent $MyInvocation.MyCommand.Path
$scratch = Join-Path (Split-Path -Parent $tools) '_scratch\build'
$tar     = Join-Path $scratch 'build_video.tar.gz'
New-Item -ItemType Directory -Force -Path $scratch | Out-Null
if (Test-Path $tar) { Remove-Item $tar -Force }

$ver = (Select-String -Path "$Src\core\config.py" -Pattern '^VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
if ($ver -match '4') { throw "版本号 $ver 含数字 4,按约定不允许" }
Write-Host "部署 h700 v$ver -> mu_video/"

Get-ChildItem -Path $Src -Recurse -Directory -Filter '__pycache__' |
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
tar czf $tar -C $Src core ui native main.py MuMuVideo.sh logo.png
if ($LASTEXITCODE -ne 0) { throw 'tar failed' }
Write-Host ("包大小 {0:N0} KB" -f ((Get-Item $tar).Length / 1KB))

& powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $tar "/tmp" -Ip $Ip
$icon = "$tools\imgs\MuMuVideo.png"
if (Test-Path $icon) { & powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $icon "/tmp" -Ip $Ip }
& powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" "$tools\deploy_video.sh" "/tmp" -Ip $Ip
& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "sed -i 's/\r$//' /tmp/deploy_video.sh; bash /tmp/deploy_video.sh" 180 -Ip $Ip
