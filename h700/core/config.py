#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""集中配置:路径、屏幕、默认值、支持的格式、libmpv 依赖定位。

与 mu_music 的关键区别:播放器不再是 mpv 子进程 + JSON IPC,而是
**进程内 libmpv + 软件渲染**(见 core/vplayer.py),所以这里没有 MPV_SOCKET。
"""
import json
import os
import re

# 包根目录(mu_video/),本文件在 core/ 下多一层
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

APP_NAME = "MuMuVideo"
# 全局版本号(唯一来源,启动页/关于页/日志/发布脚本均引用此处)
# 约定:版本号各位不得出现数字 4(用户要求),make_release_video.ps1 会拦住。
VERSION = "0.3.3c"
APP_VERSION = VERSION
LOGO_FILE = os.path.join(APP_DIR, "logo.png")

# 运行时可写目录(内置存储,避开 SD 卡 vfat 无执行位与同步问题)
RUNTIME_DIR = "/userdata/mu_video"
CACHE_DIR = os.path.join(RUNTIME_DIR, "cache")
THUMB_DIR = os.path.join(CACHE_DIR, "thumbs")
SETTINGS_FILE = os.path.join(RUNTIME_DIR, "settings.json")
STATE_FILE = os.path.join(RUNTIME_DIR, "state.json")
FAV_FILE = os.path.join(RUNTIME_DIR, "favorites.json")
DB_FILE = os.path.join(RUNTIME_DIR, "library.json")
LOG_DIR = os.path.join(RUNTIME_DIR, "log")
LOG_FILE = os.path.join(LOG_DIR, "mu_video.log")
# 随包 libmpv 的解压目标(目标机器没装 libmpv 时的兜底)
LIBDIR = os.path.join(RUNTIME_DIR, "libs")
LIBMPV_BUNDLE = os.path.join(APP_DIR, "libmpv.tar.gz")
DUMP_FILE = "/tmp/mv_frame.png"
BOOT_LOG = "/tmp/mv_boot.log"

for d in (RUNTIME_DIR, CACHE_DIR, THUMB_DIR, LOG_DIR, LIBDIR):
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass

# 扫描根:两块 TF 卡 + 内置存储 + U 盘。未插入的目录为空,扫描自动跳过。
STORAGE_LABELS = [
    ("/mnt/mmc", "内置存储"),
    ("/mnt/sdcard", "TF卡1"),
    ("/mnt/udisk", "TF卡2/U盘"),
]
# 优先扫这些常见视频目录;都没有时回落到整卡扫描(排除系统目录)
VIDEO_ROOTS = ["/mnt/mmc/Video", "/mnt/mmc/Movies",
               "/mnt/sdcard/Video", "/mnt/sdcard/Movies",
               "/mnt/udisk/Video", "/mnt/udisk/Movies"]
STORAGE_ROOTS = ["/mnt/mmc", "/mnt/sdcard", "/mnt/udisk"]
SKIP_DIR_NAMES = {"roms", "save", "bezels", "bios", "saves", "states", "thumbnails",
                  ".config", "system volume information", "anbernic", "emulators",
                  "ports", "retroarch", "ruffle", "steam", "wine", "tmp", "cache",
                  "android", "lost+found", "mnt", "proc", "sys", "dev",
                  "mu_music", "mu_video", "imgs", "themes", "music",
                  "r36s-menu", "screenshot", "screenshots", "download_tmp"}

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

# ---- 屏幕基准(与 mu_music 一致,布局全按 SCREEN_W/H 相对计算) ----
RESOLUTIONS = [
    ("auto",      "自动识别(按板型)"),
    ("720x480",   "3:2  720×480  RG34xx / RG34xxSP"),
    ("720x720",   "1:1  720×720  RGcubexx / RG30xx / RG40xx"),
    ("640x480",   "4:3  640×480  RG35xx 系列"),
    ("854x480",   "16:9 854×480  RG556 / RG503"),
    ("800x480",   "5:3  800×480  宽屏机型"),
    ("960x540",   "16:9  960×540  横屏宽屏"),
    ("1280x720",  "16:9  1280×720  RG Slide / 高分屏"),
    ("480x270",   "16:9  480×270  低分辨率宽屏"),
]
BOARD_RES = {
    "RG34xxSP": "720x480", "RG34xx": "720x480", "RGSP": "720x480",
    "RGcubexx": "720x720", "RG30xx": "720x720", "RG40xxH": "720x720",
    "RG40xxV": "720x720",
    "RG35xxH": "640x480", "RG35xxPRO": "640x480", "RG35xx+_P": "640x480",
    "RG28xx": "640x480",
    "RG503H": "854x480", "RG556": "854x480", "RG557": "1280x720",
}
BOARD_FILE = "/mnt/vendor/oem/board.ini"

SCREEN_W = 720
SCREEN_H = 480
MAX_ELEM = 9   # 列表每页行数(视频行带缩略图,比音乐行高)

# ---- libmpv 与那个必须绕开的 ABI 坑 ----
# 本机 apt 装的 libmpv 依赖 libpangoft2,而系统 soname 链
# /lib/aarch64-linux-gnu/libfontconfig.so.1 指向旧的 1.10.1,缺
# FcWeightFromOpenTypeDouble(2.13.92+ 才有)→ dlopen 直接失败。
# 新版 1.12.0 常常就在同一个目录里,所以启动时按全路径预加载它即可,
# 不碰系统目录、不用改软链、不用 apt。
# 两个候选列表都把随包目录放最后:**系统版本优先**,随包只兜底 ——
# 已装 libmpv 的机器行为完全不变。
LIBMPV_CANDIDATES = [
    "libmpv.so.2", "libmpv.so.1", "libmpv.so",
    "/lib/aarch64-linux-gnu/libmpv.so.1",
    "/usr/lib/aarch64-linux-gnu/libmpv.so.1",
    os.path.join(LIBDIR, "libmpv.so.1"),
]
FONTCONFIG_CANDIDATES = [
    "/usr/lib/aarch64-linux-gnu/libfontconfig.so.1.12.0",
    "/lib/aarch64-linux-gnu/libfontconfig.so.1.12.0",
    os.path.join(LIBDIR, "libfontconfig.so.1.12.0"),
    "/usr/lib/aarch64-linux-gnu/libfontconfig.so.1.10.1",
]
# 送给声卡的固定采样率:避开切文件时 codec PLL 重锁导致的刺啦(mu_music 实测)
OUTPUT_RATE = 48000

# 解码方式设置(与 MIYOO 版 UI 一致)。H700 版: auto/hw → 硬解(TPlayer 后端);
# no → 软解(libmpv 后端)。后端由 app._backend_for 决定;HWDEC_MAP 用于 mpv 的 hwdec 映射。
HWDEC_MODES = [("auto", "自动"), ("hw", "硬解"), ("no", "软解")]
HWDEC_MAP = {"auto": "auto", "hw": "auto", "no": "no"}


def board_name():
    try:
        with open(BOARD_FILE, "r", encoding="utf-8", errors="ignore") as f:
            return f.readline().strip()
    except Exception:
        return ""


def _fb_resolution():
    """从 fb 读实际面板分辨率(移植未知板型时的兜底)。读不到返回 None。"""
    # modes 是面板可见时序(形如 "U:720x480p-0")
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


def read_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def detect_resolution():
    name = board_name()
    if name in BOARD_RES:
        return BOARD_RES[name]
    # 未知板型:按 fb 实际分辨率自适应(移植新设备时 board.ini 名字多半不在表里,
    # 再硬回 720x480 会让画布≠窗口→UI 被拉伸、H700 硬解视频层与透明洞错位)
    fb = _fb_resolution()
    if fb:
        return fb
    return "720x480"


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


# 字体:优先系统默认(含中文),否则 App 内自带
SYS_FONT = "/mnt/vendor/bin/default.ttf"
LOCAL_FONT = os.path.join(APP_DIR, "font", "font.ttf")
FONT_FILE = LOCAL_FONT if os.path.exists(LOCAL_FONT) else SYS_FONT

# 离屏渲染(供无头验证/调试)
OFFSCREEN = os.environ.get("MU_OFFSCREEN") == "1"

# ---- 音量刻度 ----
# 界面与 settings.json 里存的一律是用户刻度 0-100(百分比)。播放器内部另有刻度:
# libmpv 是 0-130(volume-max 留 30% 增益兜底弱音源),TPlayer 是 0-40。
# 换算只在后端里做,UI 侧不要再出现 130/40 这些数(用户不需要知道)。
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
    "volume": 70,
    "brightness": True,       # 合盖关背光省电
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
    "hwdec": "auto",        # 解码方式:见 HWDEC_MODES(auto/hw/no); auto/hw=硬解(TPlayer), no=软解(libmpv)
    "speed_idx": 2,           # 1.0x
    "trig_double": True,      # 扳机双击才切集
    "scan_idx": 0,           # 0=只扫常见目录 1=扫整张卡(见 app.SCAN_SCOPES)
    "view_idx": 1,           # 视频库视图:0=列表 1=宫格(视频靠图认)
    "thumb": True,            # 列表显示缩略图
    "hide_progress": False,   # 隐藏全屏播放的底部进度条(默认关)
    "last_pos": {},
}
