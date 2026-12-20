#!/bin/sh
# MuMuVideo for MIYOO Flip 355
# Deployed at /mnt/sdcard/App/MuMuVideo/launch.sh
#
# 与音乐版的差别只在 LD_LIBRARY_PATH:视频播放器是**进程内 libmpv**,而
# MIYOO 系统里一个 libmpv 都没有 —— 依赖由 deps.install_libmpv() 在启动时
# 解压到 /mnt/sdcard/Saves/mu_video/libs(vfat 不能放软链,包已解引用去重)。
# 这里先把那个目录放进搜索路径,dlopen 时才找得到 libass/ffmpeg 那些依赖。
BIN_PATH=$(dirname "$0")
cd "$BIN_PATH"

# 防休眠:keymon 检测到这个文件就跳过合盖待机(退出时必须删)
touch /tmp/stay_awake

PYUI=/mnt/sdcard/pyui
export PATH="$PYUI/bin:$PATH"
export PYSDL2_DLL_PATH=/usr/lib
# 随包依赖目录**必须排在 /usr/lib 前面**:排后面时系统的旧库会抢着被加载
# (实测 libopenmpt 拿到系统版 → undefined symbol: mpg123_param2 → 段错误)。
# 随包那 208 个库是同一套 Debian 依赖,内部自洽;glibc/SDL 仍由系统提供。
#
# ⚠ 随包里有 Mesa libEGL/libgbm/libdrm,会遮蔽系统 Rockchip/Mali EGL 导致
# SDL_CreateWindow 报 "EGL not initialized"。解法:LD_PRELOAD 强制先加载
# 系统图形栈,后续 dlopen 命中已加载实例而不走随包路径。
export LD_PRELOAD="/lib/libEGL.so.1 /lib/libgbm.so.1 /lib/libdrm.so.2"
export LD_LIBRARY_PATH="/mnt/sdcard/Saves/mu_video/libs:/usr/lib:$LD_LIBRARY_PATH"

"$PYUI/bin/python3" "$BIN_PATH/main.py" "$@"

rm -f /tmp/stay_awake
