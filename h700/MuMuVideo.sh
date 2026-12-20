#!/bin/bash
# MuMuVideo 启动器入口(放在 Roms/APPS/ 下,与程序目录同级)
progdir="$(cd "$(dirname "$0")" || exit; pwd)"/mu_video
export PYSDL2_DLL_PATH="/usr/lib"
# ALSA 纯转发层(修 TPlayer 采样率被顶成 192000 → 4x 快放;见 Dev/notes/video-h700.md):
# 首次运行从程序目录自举到 /userdata/mu_video/lib/,之后直接挂载。
SHIM=/userdata/mu_video/lib/alsa_pass.so
if [ ! -f "$SHIM" ] && [ -f "$progdir/native/alsa_pass.so" ]; then
    mkdir -p /userdata/mu_video/lib 2>/dev/null
    cp -a "$progdir/native/alsa_pass.so" "$SHIM" 2>/dev/null
fi
[ -f "$SHIM" ] && export LD_PRELOAD="$SHIM"
# 硬件解码(TPlayer)依赖的 cedar 库目录(libtplayer→libxplayer 等需在此路径可解析)
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}/userdata/mu_video/cedar/lib"
# 解码后端由 App 内「设置 → 解码方式」决定:硬解/自动 → TPlayer; 软解 → libmpv。
# (调试可用环境变量强制:MU_TPLAYER=1 → TPlayer, MU_TPLAYER=0 → libmpv)
program="python3 ${progdir}/main.py"
log_file="/tmp/mu_video.log"
$program > "$log_file" 2>&1
