#!/bin/bash
# 设备端解包:把 /tmp/build_video.tar.gz 铺成启动器认识的结构
#   /mnt/mmc/Roms/APPS/mu_video/     程序本体
#   /mnt/mmc/Roms/APPS/MuMuVideo.sh  启动入口(与程序目录同级)
set -e
APPS=/mnt/mmc/Roms/APPS
TMP=/tmp/build_video
rm -rf "$TMP"; mkdir -p "$TMP"
tar xzf /tmp/build_video.tar.gz -C "$TMP"
# 换行符:Windows 侧写出来的 .py/.sh 可能带 CRLF,会让 bash 报语法错
find "$TMP" -type f \( -name '*.py' -o -name '*.sh' \) -exec sed -i 's/\r$//' {} +
# 字节码不该上设备(版本不一致时会误导导入)
find "$TMP" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true

mkdir -p "$APPS/mu_video"
# 只覆盖程序目录内容,不整目录删除 —— 免得把用户数据/自举包一起干掉
cp -a "$TMP/core" "$TMP/ui" "$TMP/main.py" "$APPS/mu_video/" 2>/dev/null || true
[ -f "$TMP/logo.png" ] && cp -a "$TMP/logo.png" "$APPS/mu_video/"
# ALSA 转发层(修 TPlayer 4x): 进程序目录 + 装到 /userdata/mu_video/lib/ (MuMuVideo.sh 也会自举)
if [ -d "$TMP/native" ]; then
    cp -a "$TMP/native" "$APPS/mu_video/"
    mkdir -p /userdata/mu_video/lib
    [ -f "$TMP/native/alsa_pass.so" ] && cp -a "$TMP/native/alsa_pass.so" /userdata/mu_video/lib/
    echo "alsa_pass: $(ls -l /userdata/mu_video/lib/alsa_pass.so 2>/dev/null | awk '{print $5" bytes"}')"
fi
for z in sdl2.zip pillow.tar.gz libmpv.tar.gz; do
    # 随包自举依赖:优先用 /tmp 里已有的,避免每次部署重传
    [ -f "/tmp/$z" ] && cp -a "/tmp/$z" "$APPS/mu_video/$z"
done
cp -a "$TMP/MuMuVideo.sh" "$APPS/MuMuVideo.sh"
# 启动器图标必须与入口脚本同名(Imgs/MuMuVideo.png),否则应列表里没图
if [ -f /tmp/MuMuVideo.png ]; then
    mkdir -p "$APPS/Imgs"
    cp -a /tmp/MuMuVideo.png "$APPS/Imgs/MuMuVideo.png"
    echo "图标已更新: $(ls -l "$APPS/Imgs/MuMuVideo.png" | awk '{print $5" bytes"}')"
else
    echo "!! /tmp/MuMuVideo.png 不存在,应用列表将没有图标"
fi
find "$APPS/mu_video" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
chmod +x "$APPS/MuMuVideo.sh" "$APPS/mu_video"/*.py 2>/dev/null || true
rm -rf "$TMP"

echo "---- 部署结果 ----"
ls "$APPS/mu_video"
echo "VERSION = $(grep -m1 '^VERSION' "$APPS/mu_video/core/config.py")"
echo "launcher:"
head -3 "$APPS/MuMuVideo.sh"
mkdir -p /userdata/mu_video
