$ErrorActionPreference = 'Stop'
# 发布 MuMuVideo:在 release\_stage 里拼树 → 压成单个 zip → 删暂存
# 约定(与 mu_music 一致):
#   · release\ 目录跑完只剩一个压缩包,不留散文件
#   · 版本号唯一来源 core\config.py:VERSION,任何一位不得出现数字 4
#   · 条目名必须用正斜杠 —— PS 5.1 的 Compress-Archive 写的是反斜杠,
#     Linux/macOS 解出来会变成名为 "Roms\APPS\..." 的单个文件
$src     = 'e:\Program\MuMuVideo-Open\h700'
$tools   = 'e:\Program\MuMuVideo-Open\Dev\tools'
$deps    = 'e:\Program\MuMuVideo-Open\Dev\deps'
$release = 'e:\Program\MuMuVideo-Open\Dev\release'
$stage   = "$release\_stage"
$readme  = "$tools\readme-h700.txt"
$updata  = "$tools\Updata.txt"
$icon    = "$tools\imgs\MuMuVideo.png"

$version = (Select-String -Path "$src\core\config.py" -Pattern '^VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
if ($version -match '4') { throw "版本号 $version 含数字 4,按约定不允许" }
Write-Host "打包 MuMuVideo v$version"

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
$appdir  = "$stage\Roms\APPS\mu_video"
$imgdir  = "$stage\Roms\APPS\Imgs"
New-Item -ItemType Directory -Force -Path $appdir, $imgdir | Out-Null

# 程序本体
Copy-Item "$src\core" $appdir -Recurse
Copy-Item "$src\ui" $appdir -Recurse
Copy-Item "$src\main.py" $appdir
Copy-Item "$src\logo.png" $appdir
if (Test-Path "$src\native") { Copy-Item "$src\native" $appdir -Recurse }
Get-ChildItem -Path $appdir -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
# 随包自举依赖(与 mu_music 共用同一份源文件)。
# libmpv.tar.gz = libmpv.so.1 + libfontconfig.so.1.12.0,让没装媒体库的
# 机器不用联网不用 apt(目标机器有系统版时不会动它)。
foreach ($z in @('sdl2.zip', 'pillow.tar.gz', 'libmpv.tar.gz')) {
    $p = Join-Path $src $z
    $alt = Join-Path $deps $z
    if (-not (Test-Path $p) -and (Test-Path $alt)) { $p = $alt }
    if (Test-Path $p) { Copy-Item $p $appdir } else { Write-Warning "缺随包依赖 $z" }
}
# 启动入口 + 图标
Copy-Item "$src\MuMuVideo.sh" "$stage\Roms\APPS\MuMuVideo.sh"
if (Test-Path $icon) { Copy-Item $icon "$imgdir\MuMuVideo.png" }

# 换行符:Linux 侧 .sh 必须是 LF
Get-ChildItem -Path $stage -Recurse -Include *.sh, *.py | ForEach-Object {
    $t = [IO.File]::ReadAllText($_.FullName) -replace "`r`n", "`n"
    [IO.File]::WriteAllText($_.FullName, $t)
}

# Readme:首行版本同步成 v$VERSION(源文件本身不改)
if (Test-Path $readme) {
    $lines = Get-Content $readme -Encoding UTF8
    # 首行形如「MuMu 视频播放器 · 使用说明 (v0.1.0)」—— 版本在括号里不在行首,
    # 所以按 vX.Y.Z 模式替,不要写成 '^\s*v\d';后缀字母一起吃掉,否则 0.3.3a 会变成 0.3.3aa
    if ($lines.Count -gt 0 -and $lines[0] -match 'v\d+\.\d+\.\d+[A-Za-z]?') {
        $lines[0] = $lines[0] -replace 'v\d+\.\d+\.\d+[A-Za-z]?', "v$version"
    }
    [IO.File]::WriteAllLines("$stage\Readme.txt", $lines, (New-Object Text.UTF8Encoding($false)))
} else {
    Write-Warning "没有 $readme,发布包将不含说明文档"
}

# Updata(更新日志):同样放 zip 根
if (Test-Path $updata) {
    Copy-Item $updata "$stage\Updata.txt" -Force
} else {
    Write-Warning "没有 $updata,发布包将不含更新日志"
}

# 压 zip:逐条 CreateEntry 手写正斜杠
Add-Type -AssemblyName System.IO.Compression.FileSystem
Add-Type -AssemblyName System.IO.Compression
Get-ChildItem "$release\MuMuVideo-H700 v*.zip" -ErrorAction SilentlyContinue | Remove-Item -Force
$zip = "$release\MuMuVideo-H700 v$version.zip"
$fs = [IO.File]::Open($zip, [IO.FileMode]::Create)
$arch = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem -Path $stage -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($stage.Length + 1).Replace('\', '/')
        $e = $arch.CreateEntry($rel, [IO.Compression.CompressionLevel]::Optimal)
        $es = $e.Open(); $in = [IO.File]::OpenRead($_.FullName)
        $in.CopyTo($es); $in.Close(); $es.Close()
    }
} finally {
    $arch.Dispose(); $fs.Close()
}
$entries = ([IO.Compression.ZipFile]::OpenRead($zip)).Entries.Count
Remove-Item $stage -Recurse -Force
# 清掉旧布局残留(全部可重建)
foreach ($old in @("$release\MuMuVideo", "$release\Roms", "$release\Readme.txt")) {
    if (Test-Path $old) { Remove-Item $old -Recurse -Force }
}
if ($entries -lt 13) { throw "条目数 $entries 过少,可能拼了一半" }
Write-Host ("完成: MuMuVideo v{0}.zip  {1} 条目  {2:N2} MB" -f $version, $entries, ((Get-Item $zip).Length / 1MB))
Get-ChildItem $release | Select-Object Name, @{n='KB';e={[math]::Round($_.Length/1KB)}}
