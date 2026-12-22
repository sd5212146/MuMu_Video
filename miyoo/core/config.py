#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""集中配置:路径、屏幕、默认值、支持的格式、libmpv 依赖定位。

与 mu_music 的关键区别:播放器不再是 mpv 子进程 + JSON IPC,而是
**进程内 libmpv + 软件渲染**(见 core/vplayer.py),所以这里没有 MPV_SOCKET。
MIYOO Flip 355 (RK3566, 640×480, glibc 2.36, vfat SD 卡) 移植版。
"""
import json
import os
import re

# 包根目录(mu_video/),本文件在 core/ 下多一层
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

APP_NAME = "MuMuVideo"
# 全局版本号(唯一来源,启动页/关于页/日志/发布脚本均引用此处)
# 约定:版本号各位不得出现数字 4（用户要求）;通常 H700 / MIYOO 两端统一同一版本号
# 0.3.3 起三端统一;0.3.3a 是三端换新版 LOGO;0.3.3c 是 H700 / MIYOO 的音量刻度与 MIYOO 0 档电流声修复(安卓仍 0.3.3a)
VERSION = "0.3.3c"
APP_VERSION = VERSION
LOGO_FILE = os.path.join(APP_DIR, "logo.png")

# ============================================================
# MIYOO Flip 355 路径布局:根文件系统 squashfs 只读,应用与数据都在 SD 卡
# ============================================================
SDCARD = "/mnt/sdcard"
# 运行时可写目录(Saves 下,与音乐版同一套路)
RUNTIME_DIR = os.path.join(SDCARD, "Saves", "mu_video")
CACHE_DIR = os.path.join(RUNTIME_DIR, "cache")
THUMB_DIR = os.path.join(CACHE_DIR, "thumbs")
SETTINGS_FILE = os.path.join(RUNTIME_DIR, "settings.json")
STATE_FILE = os.path.join(RUNTIME_DIR, "state.json")
FAV_FILE = os.path.join(RUNTIME_DIR, "favorites.json")
DB_FILE = os.path.join(RUNTIME_DIR, "library.json")
LOG_DIR = os.path.join(RUNTIME_DIR, "log")
LOG_FILE = os.path.join(LOG_DIR, "mu_video.log")
# 随包 libmpv 依赖包的解压目标(MIYOO 系统里没有任何 libmpv)
LIBDIR = os.path.join(RUNTIME_DIR, "libs")
# rkmpp 硬解版:整包换成 WiliWili 的 mpv 0.35 + ffmpeg6 依赖树(自带 rkmpp)。
# 比原 0.34.1 包还小(40MB vs 82MB),且同时支持软解(hwdec=no)与硬解(rkmpp-copy)。
LIBMPV_BUNDLE = os.path.join(APP_DIR, "libmpv-rkmpp-miyoo.tar.gz")
DUMP_FILE = "/tmp/mv_frame.png"
BOOT_LOG = "/tmp/mv_boot.log"

for d in (RUNTIME_DIR, CACHE_DIR, THUMB_DIR, LOG_DIR, LIBDIR):
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass

# 扫描根:MIYOO 只有 SD 卡一张主存储(实测 /mnt/sdcard/video 下 4 个中文目录、265 个 mp4)
STORAGE_LABELS = [
    ("/mnt/sdcard", "SD卡"),
]
# 优先扫这些常见视频目录;都没有时回落到整卡扫描(排除系统目录)
VIDEO_ROOTS = ["/mnt/sdcard/video", "/mnt/sdcard/Video",
               "/mnt/sdcard/Movies", "/mnt/sdcard/movies"]
STORAGE_ROOTS = ["/mnt/sdcard"]
SKIP_DIR_NAMES = {"roms", "save", "bezels", "bios", "saves", "states", "thumbnails",
                  ".config", "system volume information", "emulationstation",
                  "emulators", "ports", "retroarch", "ruffle", "steam", "wine",
                  "tmp", "cache", "android", "lost+found", "mnt", "proc", "sys",
                  "dev", "app", "pyui", "miyoo355", "themes", "imgs", "bios",
                  "persistent", "rapp", "bootretroarch", "bootretroarch64",
                  "portmaster", "gmu_chs", "wiliwili", "music", "mu_music",
                  "mu_video", "emu", "screenshot", "screenshots", "download_tmp"}

# ---- 主流视频格式(mp4/mkv/avi/mov/flv/wmv/ts/webm/rm/mpg/m2ts/3gp/vob...) ----
VIDEO_EXTS = (
    ".mp4", ".mkv", ".avi", ".mov", ".flv", ".f4v", ".wmv", ".asf",
    ".ts", ".mts", ".m2ts", ".vob", ".mpg", ".mpeg", ".m4v", ".mpe",
    ".webm", ".rm", ".rmvb", ".3gp", ".3g2", ".ogv", ".ogg", ".divx",
    ".xvid", ".mp2", ".mpv", ".qt", ".nsv", ".sty", ".mxf",
)
# 外挂字幕格式
SUB_EXTS = (".srt", ".ass", ".ssa", ".sub", ".smi", ".smi",
            ".idx", ".vtt", ".psb", ".ssb", ".usf")
# 常见字幕存放目录名(sub-file-paths 用)
SUB_DIR_NAMES = ["subs", "Subs", "SUBS", "subtitles", "Subtitles",
                 "SUBTITLES", "sub", "Sub", "caption", "Caption"]

# ---- 屏幕基准。MIYOO Flip 固定 640×480(4:3),KMSDRM 驱动 ----
RESOLUTIONS = [
    ("auto",      "自动识别"),
    ("640x480",   "4:3  640×480  MIYOO Flip"),
    ("720x480",   "3:2  720×480"),
    ("720x720",   "1:1  720×720"),
]
SCREEN_W = 640
SCREEN_H = 480
MAX_ELEM = 9   # 列表每页行数(视频行带缩略图,比音乐行高)

# ---- libmpv:MIYOO 系统里一个都没有,全靠随包自举 ----
# 随包换成 WiliWili 的 mpv 0.35 + ffmpeg6 依赖树(自带 rkmpp 硬解)。
# 实测:0.35 的 render 枚举值与 0.34.1 一致(SW_SIZE=17 等),我们的备用表直接兼容;
# 硬解必须用 rkmpp-copy(非 copy 输出 DRM prime,SW render 读到黑帧)。
# ⚠ 候选顺序:先找用户自装的,再用随包解出来的 libmpv.so.2。
LIBMPV_CANDIDATES = [
    "libmpv.so.2", "libmpv.so.1", "libmpv.so",
    "/usr/lib/libmpv.so.1", "/usr/lib/aarch64-linux-gnu/libmpv.so.1",
    os.path.join(LIBDIR, "libmpv.so.2"),
    os.path.join(LIBDIR, "libmpv.so.1"),
]
# 解码方式设置(自动/硬解/软解)。用户选的是友好值,映射到 mpv 的 hwdec 字符串。
# 硬解在 MIYOO(Rockchip MPP)= rkmpp-copy。实测 mpv 的 auto 会先试 rkmpp(非 copy,
# SW 渲染读不到帧)而退回软解 → “自动”直接也用 rkmpp-copy(自动=硬解,更快)。
HWDEC_MODES = [("auto", "自动"), ("hw", "硬解"), ("no", "软解")]
HWDEC_MAP = {"auto": "rkmpp-copy", "hw": "rkmpp-copy", "no": "no"}
FONTCONFIG_CANDIDATES = [
    os.path.join(LIBDIR, "libfontconfig.so.1.12.0"),
    os.path.join(LIBDIR, "libfontconfig.so.1"),
    "/usr/lib/libfontconfig.so.1",
    "/usr/lib/aarch64-linux-gnu/libfontconfig.so.1.12.0",
]
# 送给声卡的固定采样率:避开切文件时 codec PLL 重锁导致的刺啦(mu_music 实测)
OUTPUT_RATE = 48000


def board_name():
    """MIYOO Flip 通过 device-tree compatible 识别(与音乐版一致)"""
    try:
        with open("/proc/device-tree/compatible", "r", encoding="utf-8",
                  errors="ignore") as f:
            if "miyoo" in f.read().lower():
                return "MIYOO-Flip-355"
    except Exception:
        pass
    return "MIYOO-Flip-355"


def read_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _fb_resolution():
    """从 fb 读实际面板分辨率(移植别的机型时的兜底)。读不到返回 None。"""
    # modes 是面板可见时序(形如 "U:640x480p-0")
    try:
        with open("/sys/class/graphics/fb0/modes") as f:
            m = re.search(r"(\d+)x(\d+)", f.read())
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            if 240 <= w <= 4096 and 240 <= h <= 4096:
                return "%dx%d" % (w, h)
    except Exception:
        pass
    # virtual_size 兜底;双缓冲的机子可能把 y 报成两倍,比例离谱就丢掉
    try:
        with open("/sys/class/graphics/fb0/virtual_size") as f:
            w, h = (int(v) for v in f.read().strip().split(","))
        if 240 <= w <= 4096 and 240 <= h <= 4096 and 0.6 <= w / float(h) <= 3.2:
            return "%dx%d" % (w, h)
    except Exception:
        pass
    return None


def detect_resolution():
    """MIYOO Flip 固定 640×480,也可从 fb 确认"""
    return _fb_resolution() or "640x480"


def apply_resolution(choice=None, settings=None):
    """确定并写入屏幕尺寸。返回 (实际分辨率, 来源说明)。"""
    global SCREEN_W, SCREEN_H
    if choice is None:
        if settings is None:
            settings = read_settings()
        choice = settings.get("res", "auto")
    source = "设置"
    if choice == "auto" or choice not in [r[0] for r in RESOLUTIONS[1:]]:
        choice = detect_resolution()
        source = "自动识别(%s)" % (board_name() or "未知板型")
    w, h = (int(v) for v in choice.split("x"))
    SCREEN_W, SCREEN_H = w, h
    return choice, source


# 字体:MIYOO 系统自带的中文字体(与音乐版同一份)
SYS_FONT = "/mnt/sdcard/miyoo355/app/wqy-microhei.ttc"
LOCAL_FONT = os.path.join(APP_DIR, "font", "font.ttf")
FONT_FILE = LOCAL_FONT if os.path.exists(LOCAL_FONT) else SYS_FONT

# 离屏渲染(供无头验证/调试)
OFFSCREEN = os.environ.get("MU_OFFSCREEN") == "1"

# ---- 音量刻度 ----
# 界面与 settings.json 里存的一律是用户刻度 0-100(百分比)。播放器内部另有刻度:
# libmpv 是 0-130(volume-max 留 30% 增益兜底弱音源)。
# 换算只在后端里做,UI 侧不要再出现 130 这个数(用户不需要知道)。
VOL_MAX = 100          # 用户可见上限
VOL_ENGINE_MAX = 130   # libmpv 的 volume-max


def vol_to_engine(v):
    """用户音量(0-100)→ libmpv volume(0-130,线性映射)。"""
    v = max(0, min(VOL_MAX, int(v)))
    return int(round(v * VOL_ENGINE_MAX / float(VOL_MAX)))


DEFAULT_SETTINGS = {
    "theme_idx": 0,
    "lang_idx": 0,
    "res": "auto",
    "hints": False,           # 顶部按键提示(关掉即自动显示状态栏)
    "show_fps": False,        # 显示帧率(必须列进默认,否则与 toggle 默认不一致)
    "volume": 70,
    "lid_blanking": True,     # 合盖关背光省电(旧键名 brightness 是孤儿,
                              # 代码与设置菜单都用 lid_blanking,必须对齐,
                              # 否则“显示关、行为开”)
    "keep_screen_on": True,   # 播放时不休眠
    "auto_resume": True,      # 记住上次播放位置
    "auto_next": True,        # 播完自动下一集
    "aspect": "keep",         # keep / fill / stretch / 4:3 / 16:9
    "panscan": 0.0,
    "sub_visible": True,
    "sub_size": 2,            # 索引,见 app.SUB_SIZES
    "sub_delay_idx": 3,       # 索引,见 app.SUB_DELAYS(3 = 0.0 秒)
    "sub_charset_idx": 0,     # 索引,见 app.CHARSETS
    "sub_pos": 100,           # 垂直位置(%)
    "sub_forced": True,       # 只显示强制字幕
    "hwdec": "auto",        # 解码方式:见 HWDEC_MODES(auto/hw/no),默认自动
    "speed_idx": 2,           # 1.0x
    "trig_double": True,      # 扳机双击才切集
    "scan_idx": 0,           # 0=只扫常见目录 1=扫整张卡(见 app.SCAN_SCOPES)
    "view_idx": 1,           # 视频库视图:0=列表 1=宫格(MIYOO 开启缩略图后默认进宫格)
    "thumb": True,            # MIYOO 无 ffmpeg,但 vlibrary 已实现进程内 libmpv
                              # 常驻抽帧线程作后备 → 可以开了
    "hide_progress": False,   # 隐藏全屏播放的底部进度条(默认关)
    "last_pos": {},
}
