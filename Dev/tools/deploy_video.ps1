$ErrorActionPreference = 'Stop'
# 部署 MuMuVideo 到掌机 APPS 目录(供启动器菜单启动 —— 本设备上唯一能让 SDL 拿到屏幕的方式)
$src     = 'e:\Program\MuMuVideo-Open\h700'
$tools   = 'e:\Program\MuMuVideo-Open\Dev\tools'
$deps    = 'e:\Program\MuMuVideo-Open\Dev\deps'
$scratch = 'e:\Program\MuMuVideo-Open\Dev\_scratch\build'
$tar     = "$scratch\build_video.tar.gz"
$pillow  = "$deps\pillow.tar.gz"
$libmpv  = "$deps\libmpv.tar.gz"
if (-not (Test-Path $scratch)) { New-Item -ItemType Directory -Force -Path $scratch | Out-Null }
if (Test-Path $tar) { Remove-Item $tar -Force }

# 版本号先自检:带 4 直接拦下(与 mu_music 同规则)
$ver = (Select-String -Path "$src\core\config.py" -Pattern '^VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
if ($ver -match '4') { throw "版本号 $ver 含数字 4,按约定不允许" }
Write-Host "部署 MuMuVideo v$ver"

# __pycache__ 不该进包
Get-ChildItem -Path $src -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
tar czf $tar -C $src .
if ($LASTEXITCODE -ne 0) { throw 'tar failed' }
Write-Host ("包大小 {0:N0} KB" -f ((Get-Item $tar).Length / 1KB))

& powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $tar "/tmp"
# 启动器图标(与 MuMuVideo.sh 同名才能被应用列表读到)
$icon = "$tools\imgs\MuMuVideo.png"
if (Test-Path $icon) {
    & powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $icon "/tmp"
} else {
    Write-Warning "缺 $icon,设备应用列表将没有图标"
}
& powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" "$tools\deploy_video.sh" "/tmp"

# 随包自举依赖:设备上 mu_music 已有一份,直接复用,不重传
$hasp = (& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "test -f /tmp/pillow.tar.gz && echo YES || echo NO" 30) -join ''
if ($hasp -notmatch 'YES' -and (Test-Path $pillow)) {
    & powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $pillow "/tmp"
}
$hass = (& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "test -f /tmp/sdl2.zip || cp /mnt/mmc/Roms/APPS/mu_music/sdl2.zip /tmp/sdl2.zip 2>/dev/null; test -f /tmp/sdl2.zip && echo YES || echo NO" 30) -join ''
if ($hass -notmatch 'YES') { Write-Host "提示: 设备上没找到 sdl2.zip,将依赖系统已装的 PySDL2" }

# 随包媒体库(1.1MB):设备上已有就跳过,免得每次部署白传
$hasl = (& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "test -f /tmp/libmpv.tar.gz && echo YES || echo NO" 30) -join ''
if ($hasl -notmatch 'YES') {
    if (Test-Path $libmpv) {
        Write-Host "上传随包 libmpv.tar.gz …"
        & powershell -ExecutionPolicy Bypass -File "$tools\put.ps1" $libmpv "/tmp"
    } else {
        Write-Warning "缺 $libmpv,发布包将不含随包媒体库"
    }
}

& powershell -ExecutionPolicy Bypass -File "$tools\rc.ps1" "sed -i 's/\r$//' /tmp/deploy_video.sh; bash /tmp/deploy_video.sh" 180
