#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MuMu Video 主程序。

页面:视频库(分组/列表) · 播放 · 设置,底部三图标导航,风格与 mu_music 一致。
播放页的画面来自 core.vplayer 的 libmpv 软件渲染帧,UI 叠在上面。

⚠ 与 mu_music 共用的约定(别改坏):
  · 启动落点 = 播放页,focus="list"(见 NOTES 第 4 节"启动落点")。
  · 所有界面文案走 tr();惰渲染页面要单独进英文审计页名表。
  · 图形绘制包 try/except,单帧异常不能退掉整个 app(NOTES 第 9 条)。
  · 同一个字段有多个写入点时,判据要抽成一个函数(NOTES 第 21 条)。
"""
import json
import os
import time

from core import config
from core import logger
from core import i18n
from core.i18n import tr, I18n
from core.vlibrary import VideoLibrary, Video, _fmt_time
from core import vlibrary as vl
from ui.graphic import get_ui
from ui import theme
from ui.input import InputManager

PAGE_LIBRARY = 0
PAGE_PLAYER = 1
PAGE_SETTINGS = 2
PAGE_ICONS = ["film", "play", "sliders"]
PAGE_LABELS = ["视频库", "播放", "设置"]

LEVEL_ROOT = 0        # 分组列表
LEVEL_FOLDER = 1      # 目录内视频

# 顶栏/导航/行高(与 mu_music 同尺寸体系,视频行更高以放缩略图)
TOPBAR_H = 44
NAV_H = 52
HINT_H = 28
GROUP_ROW_H = 50
VIDEO_ROW_H = 62
FOLDER_ROW_H = 56
SET_ROW_H = 58
SET_HEAD_H = 34
SET_GAP = 6
OPT_ROW_H = 52
THUMB_W = 84
THUMB_H = 47
# 缓存统一按这个尺寸生成一份,列表和宫格都从它缩放 ——
# 否则切个视图就要把整批视频重新抽一遍帧
THUMB_GEN_W = 320
THUMB_GEN_H = 180

# 播放页
CTRL_HIDE_AFTER = 3.5     # 兼容旧字段(现由全屏/预览两个模式控制显隐)
SEEK_STEP = 10            # ←→ 秒
SEEK_BIG = 60             # 预留
# 长按方向键连续快进/快退:按住超过 FF_DELAY 后开始自动重复,
# 步进随按住时长增长(越按越快),重复间隔逐渐缩短。
FF_DELAY = 0.5            # 首次按下后多久开始自动连续 seek
FF_MAX_STEP = 120         # 单次最大步进(秒),防止加速过猛
FF_RATE = 1.3             # 步进增长斜率(秒/秒按住)
FF_INTERVAL_MIN = 0.12    # 重复 seek 的最小间隔(秒)
FF_INTERVAL0 = 0.35       # 刚开始自动重复时的间隔
VOL_STEP = 5
BRIGHT_STEP = 10          # 亮度百分比步进
BRIGHT_MIN = 5            # 不低于 5%,否则黑屏看不出是关了还是没亮
DISP_GET_MAX = 200        # /dev/disp 0x103 读回的是 0~200 标度
KICK_DELAY = 2.0          # 起播后延迟探测轨道,避开首帧解码抢 CPU

SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
SPEED_NAMES = ["%.2gx" % s for s in SPEEDS]
# 启动一律从这个倍速起 —— 不去读配置里可能残留的旧值
SPEED_DEFAULT_IDX = 2
# 播放/暂停防抖:两次之间至少隔这么久。快速连按会让 mpv 的
# pause 属性读写互相打架(设备实测会卡成“按了不动”)。
TOGGLE_DEBOUNCE = 0.35
# 画面停滞多久开始自愈。必须短于用户的耐心(曾经 6 秒,体感就是“卡住”)。
STALL_LIMIT = 1.2
# seek / 装载之后给 mpv 的宽限窗。本机软解 852×480,跳到新位置要重新
# 找关键帧 + 灌缓冲,实测位置会停 0.3~1.5s,这不是故障。没这个窗口时
# `_watch_stall` 会把正常寻址当成停滞再补发一次 seek,自己把卡顿放大成
# 第二次(设备日志里 14 次“播放停滞”全部紧贴 seek / 装载 / 唤醒续播)。
# 取 2.0s:再短盖不住实测停顿,再长又会让“真卡住”时恢复得太慢。
# 本来想用 mpv 的缓冲字段做更精的判据,实测不可行 —— 见 NOTES 第 52 条。
SEEK_GRACE = 2.0
ASPECTS = ["keep", "fill", "stretch", "16:9", "4:3"]
ASPECT_NAMES = ["保持原比例", "铺满裁边", "拉伸填满", "16:9", "4:3"]
SCAN_SCOPES = ["只扫常见目录", "扫整张卡"]
# 全屏暂停后的控件焦点序列(←→ 移动,↑ 跳到进度条)
# “sub”开字幕面板(列当前片子内嵌字幕轨可直接选/关闭),
# “audio”开音轨面板(列多音轨可直接选)——各司其职。
FS_CTRL = ["prev", "play", "next", "sub", "audio", "fav", "window"]
FS_ICONS = {"prev": "prev", "play": "play", "next": "next",
            "sub": "subtitle", "audio": "audio", "fav": "heart",
            "window": "fullscreen"}
FS_LABELS = ["上一集", "播放/暂停", "下一集", "字幕", "音轨", "收藏", "回小窗"]
# 小窗里方向键能选中的元素
WIN_AREAS = ["video", "queue", "meta"]
# 视频是“看”的,缩略图才是主信息 —— 默认走宫格,不是音乐播放器那种文字列表
VIEW_NAMES = ["列表", "宫格"]
SUB_SIZES = [60, 80, 100, 130, 170]
SUB_SIZE_NAMES = ["小", "默认", "大", "特大", "超大"]
SUB_DELAYS = [-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0]
SUB_DELAY_NAMES = ["%+.1f 秒" % o if o else "不同步" for o in SUB_DELAYS]
CHARSETS = ["auto", "gbk", "big5", "utf-8", "shift_jis", "iso-8859-1"]
CHARSET_NAMES = ["自动", "GBK 简体", "Big5 繁体", "UTF-8", "日文", "西欧"]

# 电源 / 盒盖 —— MIYOO Flip 355 版(Buildroot,keymon 管待机)
# 防休眠:keymon 每几秒检测 /tmp/stay_awake 存在则跳过合盖待机(与音乐版一致)
PWR_LOCK = "/tmp/stay_awake"
# 盒盖霍尔:不走 input 层(evtest 抓不到),读 sysfs;开盖=1、合盖=0
HALL_NODE = "/sys/devices/platform/hall-mh248/hallvalue"
# 本机没有厂商待机脚本,留空 = _request_standby 早退,待机交给 keymon(LID_STANDBY 同思路)
PWR_SCRIPT = ""
LID_HOLD = 1.5
TRIG_DBL_WINDOW = 1.0
BL_SAVED = "/tmp/.mv_brightness"
# H700 才有 /dev/disp 的 0x102/0x103;MIYOO 走 BL_KIND="file" 的 sysfs 节点
DISP_IOC_SET_LEVEL, DISP_IOC_GET_LEVEL = 0x102, 0x103
DISP_LEVEL_MAX, DISP_TOLERANCE = 255, 2
# 电池:rk817 PMIC,节点名与 ANBERNIC 的 axp2202 不同
BAT_PATH = "/sys/class/power_supply/battery/capacity"
BAT_STATUS = "/sys/class/power_supply/battery/status"
# ⚠ 插拔检测优先用 ac/online 与 usb/online:rk817 的 battery/status
#   在插拔瞬间更新滞后(用户反馈“插拔不变化”),而 online 是即插即变的
#   真实插拔信号(1=插电)。两个都查,任一为 1 就算在充电。
AC_ONLINE = "/sys/class/power_supply/ac/online"
USB_ONLINE = "/sys/class/power_supply/usb/online"
NET_ROUTE_TABLE = "/proc/net/route"
_BAT_TTL = 20.0
# 充电状态不能跟着容量一起 20s 缓存 —— 插拔充电器要在肉眼可接受的
# 时间内把闪电图标切过去(用户反馈“充电的状态切换得比较慢”)。
# 设备实测读一次 status 只花 ~1ms,2s 轮询的代价可以忽略。
_BATST_TTL = 2.0
_NET_TTL = 10.0


def _find_backlight():
    for pat in ("/sys/class/backlight/*/brightness",):
        import glob
        for p in glob.glob(pat):
            try:
                if os.access(p, os.R_OK | os.W_OK):
                    return p
            except Exception:
                continue
    return ""


def _find_disp_dev():
    return "/dev/disp" if os.path.exists("/dev/disp") else ""


BL_NODE = _find_backlight()
DISP_DEV = "" if BL_NODE else _find_disp_dev()
BL_KIND = "file" if BL_NODE else ("disp" if DISP_DEV else "")

# ---- 0 档耳机电流声对策(2026-12-22 音乐版真机定案,详见
# Dev/notes/tips-miyoo-0档耳机电流声.md)----
# 机身音量按到 0 时 keymon 不是把增益压到 0,而是 `amixer cset numid=2 0`
# 把 Playback Path 整个切成 OFF;通道一断耳机那根线就浮空 → 吱吱响。
# 我们只在「插着耳机 + 通路 OFF」时接管(先静音再把通路写回 HP),外放不动。
HP_DET_PINS = "/sys/firmware/devicetree/base/pinctrl/headphone/hp-det/rockchip,pins"


def _find_hp_det_node():
    """找耳机检测脚的 sysfs 读数节点(本机 = /sys/class/gpio/gpio150/value),找不到 None。
    这台机器的插入上报**不走内核 jack/extcon**(实测插拔时 extcon 恒 0、input 层
    一个事件也没有),厂商程序是自己轮询这根 GPIO 再改混音器的。
    `rockchip,pins` 是大端 u32 数组:[0]=bank、[1]=pin(本机实测 4/22 → 4*32+22=150)。
    ⚠ 第二项是**裸的 pin 号**,不是 `(pin<<8)|func`;也别用 `od -tu4` 看(小端会误读)。
    只读已经 export 好的节点(开机就导出了),不自己 export —— 免得给系统留副作用。"""
    try:
        with open(HP_DET_PINS, "rb") as f:
            raw = f.read()
        if len(raw) < 8:
            return None
        base = int.from_bytes(raw[0:4], "big") * 32      # bank
        second = int.from_bytes(raw[4:8], "big")         # pin(本机=22)
        for cand in (second, second >> 8):
            node = "/sys/class/gpio/gpio%d/value" % (base + cand)
            if cand and os.path.exists(node):
                return node
    except OSError:
        pass
    return None


def _hp_det_in(node):
    """读检测脚判耳机在不在:True=插着 False=没插 None=读不到。
    ⚠ 极性(设备实测):电平 0 才代表插着。"""
    try:
        with open(node) as f:
            v = f.read().strip()
    except OSError:
        return None
    if v == "0":
        return True
    if v == "1":
        return False
    return None


def _amixer_value(out):
    """取 `amixer cget` 输出里的 `: values=N`(整数控制)。拿不到 None。
    cget 只印一个控制,`: values=` 就是最后一行,不用管 `amixer contents`
    里那个坑(ENUM 的值要跨过一串 `; Item #n` 才找得到)。"""
    for ln in out.splitlines():
        s = ln.strip()
        if s.startswith(": values="):
            try:
                return int(s[len(": values="):].split(",")[0])
            except ValueError:
                return None
    return None


class Playlist:
    """当前队列:同一目录的视频按名字排序,支持循环/单集重播。"""
    NORMAL = 0
    REPEAT_ONE = 1
    REPEAT_ALL = 2
    SHUFFLE = 0.5

    def __init__(self):
        self.items = []
        self.index = -1
        self.mode = self.NORMAL

    def set_list(self, items, index=0):
        self.items = list(items)
        self.index = index if 0 <= index < len(self.items) else (0 if self.items else -1)

    def current(self):
        if 0 <= self.index < len(self.items):
            return self.items[self.index]
        return None

    def next(self, wrap=True):
        if not self.items:
            return None
        if self.mode == self.REPEAT_ONE:
            return self.current()
        if self.index + 1 < len(self.items):
            self.index += 1
        elif self.mode == self.REPEAT_ALL or wrap:
            self.index = 0
        else:
            return None
        return self.current()

    def prev(self):
        if not self.items:
            return None
        if self.index - 1 >= 0:
            self.index -= 1
        else:
            self.index = len(self.items) - 1
        return self.current()

    def count(self):
        return len(self.items)


class App:
    def __init__(self, use_player=True):
        self.ui = get_ui()
        self.use_player = use_player
        self.settings = dict(config.DEFAULT_SETTINGS)
        self._load_settings()
        I18n.set_lang(self.settings.get("lang_idx", 0))
        theme.apply(self.ui, int(self.settings.get("theme_idx", 0)))

        self.library = VideoLibrary(logger=logger)
        # 启动先同步扫一次(只扫 Video 目录时实测 0.0s)。不扫就拿不到
        # state.json 里那个路径对应的曲目实体,启动后小窗会是空的
        # —— 与 mu_music “只恢复数据不装载” 是同族问题。
        try:
            roots = (config.STORAGE_ROOTS
                     if int(self.settings.get("scan_idx", 0)) == 1 else None)
            self.library.scan(roots)
        except Exception as e:
            logger.error("启动扫描失败", e)
        self.playlist = Playlist()
        self.video = None

        self.screen = None               # 整屏临时态("splash" = 启动页)
        self.page = PAGE_PLAYER          # 用户要求:启动默认落在播放页
        self.focus = "list"
        self.nav_sel = self.page
        self.level = LEVEL_ROOT
        self.row_sel = 0
        self.page_no = 0
        self.group_sel = 0
        self.cur_group = "__all__"

        self.set_tab = 0
        self.set_level = 0
        self.set_sel = 0
        self.opt_sel = 0
        self.panel_opt = None

        self.status_msg = ""
        self.status_until = 0.0
        self.panel = None
        self.guide_sel = 0

        self._f_pos = 0.0
        self._f_dur = 0.0
        self._playing = False
        self._loaded = False
        self._loaded_at = 0.0
        self._fullscreen = False       # 启动留在小窗;选片/按 A 才进全屏
        self._bri_warned = False
        self._resume_pos = 0.0
        self._resume_path = None
        self._ctrl_until = 0.0
        self._seek_osd = None        # (累计秒数, 消失时刻, 本次时刻, 目标位置)
        self._seek_from = 0.0
        # 长按方向键连续快进状态:当前方向/按下时刻/上次 seek 时刻
        self._ff_dir = None
        self._ff_t0 = 0.0
        self._ff_last = 0.0
        self._focus_area = "video"   # 小窗焦点:"video" 画面 / "queue" 列表 / "meta" 信息区
        self._queue_sel = 0          # 焦点在列表时的游标(全局索引)
        self._fs_focus = None        # 全屏暂停焦点:-1=进度条,0..n=按钮序号
        self._hb_t = 0.0
        self._eof_handled = False
        # 播放中的临时倍速:从设置的“默认倍速”起算,但**不写回设置** ——
        # 否则今天按了 1.5x,明天开机还是 1.5x(用户报的“启动后速度不对”)。
        # ⚠ 这里故意不读 settings["speed_idx"]:旧版本把播放中的调整
        #   存进去了,老用户的配置里可能残留 1.5x。启动一律 1 倍速。
        self._speed_idx = SPEED_DEFAULT_IDX
        self._play_cmd_at = 0.0    # 最近一次用户播放/暂停意图的时刻
        self._last_toggle = 0.0    # 上一次真正执行的播放/暂停翻转(防抖用)
        self._last_frame = None    # 暂停时复用的上一帧
        self._last_frame_sz = None
        self._q_top = 0            # 播放列表可见窗口起点
        self._resync = 0           # “想播却停着”的补发次数
        self._kick_at = 0.0
        self._exit_at = 0.0
        self._trig_at = {}
        self._shift_t = 0.0            # 待机造成的墙钟偏移
        self._last_tick = time.time()
        self._frame_dt = 0.0
        self._fps = 0.0
        self._fps_n = 0
        self._fps_t = time.time()
        self._draw_err = 0
        self._tick_err = 0
        self._stall_stage = 0
        self._stall_pos = -1.0
        self._stall_since = 0.0
        self._seek_at = 0.0          # 最近一次 seek/装载(停滞判据的宽限起点)
        self._bat_val = None
        self._bat_chg = False
        self._bat_t = 0.0
        self._batst_t = 0.0
        self._net_on = False
        self._net_t = 0.0
        self._subs = []
        self._auds = []
        self._track_kick = 0.0
        self._thumb_queue = []
        self._thumb_busy = 0      # 正在抽帧的线程数(并发上限见 _maybe_thumbs)
        self._thumb_fail = set()  # 本会话抽失败的 path(不再重试,防重排无限卡在同一批)
        self._root_page = 0       # 进目录前的视频库最外层页码/选中(按 B 回来恢复)
        self._root_sel = 0
        self._frame_stub = None      # 离屏验证用的假视频帧
        # 电源 / 盒盖 / 背光(与 mu_music 同一套字段名,便于对照排障)
        self._inhibit = None
        self._pwr_warned = False
        self._pwr_chk = 0.0
        self._lid_prev = None
        self._lid_down = 0.0
        self._lid_seen = None
        self._lid_t = 0.0
        self._bl_off = False
        self._bl_saved = None
        # 0 档耳机电流声对策的状态(见 _fix_zero_output)
        self._hpdet_node = _find_hp_det_node()
        self._hpdet_warned = False   # “找不到检测脚”只提示一次
        self._zero_fix = False       # 正在用“播放器静音 + 通路保持”替代系统的关通道
        self._path_t = 0.0           # 上次核对输出通路的时刻
        self._path_due = 0.0         # 按键后要求提前核对一次的时刻
        self._state_t = 0.0
        self._running = True

        self.input = InputManager(enabled=not config.OFFSCREEN)
        self.player = None
        self.player_err = ""
        if use_player and not config.OFFSCREEN:
            from core.vplayer import LibmpvPlayer
            self.player = LibmpvPlayer(volume=self.settings.get("volume", 70),
                                        logger=logger,
                                        hwdec=self.settings.get("hwdec", "no"))
            ok, info = self.player.start(audio=True)
            if not ok:
                self.player_err = info
                logger.error("libmpv 启动失败: %s" % info)
                self.player = None
        self._restore_state()
        logger.log("页面=%s 分组=%s 队列=%d" % (
            PAGE_LABELS[self.page], self.cur_group, self.playlist.count()))

    # ---------- 状态与设置 ----------
    def _load_settings(self):
        st = config.read_settings()
        if isinstance(st, dict):
            self.settings.update(st)
        for k, v in config.DEFAULT_SETTINGS.items():
            if k not in self.settings:
                self.settings[k] = v
        # 脏数据兜底:越界的索引会让渲染直接 KeyError(mu_music 踩过)
        for key, limit in (("theme_idx", len(theme.THEMES)),
                           ("lang_idx", len(i18n.LANGS)),
                           ("speed_idx", len(SPEEDS)),
                           ("sub_size", len(SUB_SIZES)),
                           ("sub_delay_idx", len(SUB_DELAYS)),
                           ("sub_charset_idx", len(CHARSETS))):
            try:
                n = int(self.settings.get(key, 0))
            except (TypeError, ValueError):
                n = 0
            if not 0 <= n < limit:
                self.settings[key] = config.DEFAULT_SETTINGS.get(key, 0)
        # 音量刻度迁移:旧版把播放器内部的 0-130 存进了 settings,现在存的是用户
        # 百分比 0-100。>100 只可能是旧刻度写进来的 → 按比例映射(130→100);0-100
        # 原样保留(用户看到的数字不变)。不写回也能跑,下次存设置时自然落新刻度。
        try:
            v = int(self.settings.get("volume", config.DEFAULT_SETTINGS["volume"]))
        except (TypeError, ValueError):
            v = config.DEFAULT_SETTINGS["volume"]
        if v > config.VOL_MAX:
            v = int(round(v * config.VOL_MAX / float(config.VOL_ENGINE_MAX)))
        self.settings["volume"] = max(0, min(config.VOL_MAX, v))

    def _save_settings(self):
        try:
            with open(config.SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=1)
        except Exception as e:
            logger.error("写设置失败", e)

    def _restore_state(self):
        st = self._read_state()
        if not st:
            return
        try:
            path = st.get("path")
            pos = float(st.get("pos") or 0)
            dur = float(st.get("dur") or 0)
            queue = st.get("queue") or []
            qidx = int(st.get("qidx") or 0)
        except (TypeError, ValueError):
            return
        _one = self.library.find(path) if path else None
        vids = [_one] if _one else []
        if queue:
            idx = self.library._path_idx
            items = [idx[p] for p in queue if p in idx]
            if items:
                self.playlist.set_list(items, qidx)
                self.video = self.playlist.current()
        elif vids:
            self.video = vids[0]
        if self.video is not None and path == self.video.path:
            self._resume_path = path
            self._resume_pos = pos if (not dur or pos < dur - 5) else 0.0
            self._f_pos = self._resume_pos
            self._f_dur = dur
            self._loaded = False
            self._playing = False

    def _read_state(self):
        try:
            with open(config.STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_state(self):
        cur = self.video
        data = {
            "path": cur.path if cur else None,
            "pos": round(self._f_pos, 1),
            "dur": round(self._f_dur, 1),
            "queue": [v.path for v in self.playlist.items][:400],
            "qidx": self.playlist.index,
            "page": self.page,
            "group": self.cur_group,
            "t": int(time.time()),
        }
        try:
            with open(config.STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except Exception as e:
            logger.error("写状态失败", e)

    def _toast(self, msg, dur=2.0):
        self.status_msg = tr(msg) if msg else ""
        self.status_until = time.time() + dur

    # ---------- 播放 ----------
    def _accept_pos(self, v, now):
        """进度判据(唯一来源):非 0 一律采信;0 只在已装载且过 2.5s 后采信。
        mu_music 里同一个字段有两处写入,漏改一处就让断点被抹成 0:00。"""
        if v:
            return True
        return self._loaded and (now - self._loaded_at) >= 2.5

    def play_video(self, video, items=None, index=0, fullscreen=True):
        """fullscreen=True 用于从视频库选片(直接全屏观影);
        小窗列表里选片要传 False,否则选一首就跳走。"""
        if video is None:
            return
        if items is not None:
            self.playlist.set_list(items, index)
        self.video = video
        self._queue_sel = self.playlist.index
        if fullscreen:
            self._focus_area = "video"
        # 从小窗列表选片时焦点要留在列表,方便连续挑下一集
        self._resume_path = video.path
        self._resume_pos = self.library.resume_of(video.path) \
            if self.settings.get("auto_resume", True) else 0.0
        self._eof_handled = False
        self.page = PAGE_PLAYER
        self._fullscreen = fullscreen    # 选片即全屏播放
        self._show_ctrl()
        self._play_current()

    def _play_current(self, play=True):
        cur = self.video
        if cur is None:
            self._toast(tr("没有可播放的视频"))
            return
        if not os.path.exists(cur.path):
            self._toast(tr("文件已不存在"))
            logger.error("文件不存在: %s" % cur.path)
            return
        if not self.player:
            self._toast(tr("缺少媒体解码库 libmpv,可以看列表但无法播放"), 3.0)
            self.page = PAGE_LIBRARY
            return
        start = self._resume_pos if (cur.path == self._resume_path) else None
        self._resume_pos = 0.0
        logger.log("play: %s  起播位置=%s" % (cur.name,
                                             ("%.1fs" % start) if start else "0"))
        self.player.load(cur.path, start_at=start, play=play)
        self._last_frame = None        # 换片必须丢帧缓存,否则先闪上一部的画面
        self._last_frame_sz = None
        self._loaded = True
        self._loaded_at = time.time()
        self._playing = play
        self._f_pos = start or 0.0
        self._f_dur = 0.0
        self._eof_handled = False
        self._mark_seek()
        self._subs = []
        self._auds = []
        self._track_kick = time.time() + KICK_DELAY
        self._apply_settings_to_player()

    def _apply_settings_to_player(self):
        p = self.player
        if not p:
            return
        try:
            p.set_volume(int(self.settings.get("volume", 70)))
            p.set_speed(SPEEDS[self._speed_idx])
            p.set_aspect(self.settings.get("aspect", "keep"))
            p.set_sub_visible(bool(self.settings.get("sub_visible", True)))
            p.set_sub_scale(SUB_SIZES[int(self.settings.get("sub_size", 2))])
            p.set_sub_delay(SUB_DELAYS[int(self.settings.get("sub_delay_idx", 3))])
        except Exception as e:
            logger.error("下发播放设置失败", e)

    def _mark_seek(self):
        """任何 seek / 装载都从这里过:重置停滞计时并起一段宽限。
        不加宽限会“越治越卡”:用户快进后 mpv 停在目标位置缓冲,
        1.2s 后自愈又推一次同位置 seek → 第二次缓冲 → 看得见的连跳。"""
        now = time.time()
        self._seek_at = now
        self._stall_since = now
        self._stall_pos = -1.0
        self._stall_stage = 0

    def _nudge(self):
        """恢复播放后轻推一次 seek。
        设备实测:仅 set_pause(False) 不够,mpv 的显示时钟会停在
        暂停那一刻,pos 要卡满一个 stall 阈值才动(用户看到的卡顿)。
        日志证据:每次 pause=False 后约 1.2s 都触发“播放停滞 →
        同位置轻推 seek”,推完就正常推进 —— 所以恢复时就该推。
        """
        if not self.player or not self._loaded:
            return
        try:
            self.player.seek_to(self._f_pos)
            self._mark_seek()
            logger.log("恢复播放 → 轻推 seek(pos=%.1f)" % self._f_pos)
        except Exception as e:
            logger.error("恢复轻推失败", e)

    def toggle_play(self):
        """播放/暂停。空载时必须先让后端装载文件,否则按了没反应(mu_music 坑 16)。"""
        now = time.time()
        # 防抖:TOGGLE_DEBOUNCE 内的重复按一律吃掉
        if now - self._last_toggle < TOGGLE_DEBOUNCE:
            logger.log("toggle 防抖忽略(距上次 %.2fs)" % (now - self._last_toggle))
            return
        self._last_toggle = now
        self._play_cmd_at = now
        if not self.player or not self._loaded or self.player.idle():
            self._play_current(play=True)
            return
        # 已经停在末尾时按播放 = 从头重播。keep-open=yes 会让 mpv 播完后
        # 保持 pause=yes + eof-reached=yes,不重播的话按 A 永远起不来
        # (设备实测:心跳里 pos 一分不动、play 一直是 0)。
        if not self._playing and self._f_dur > 0 and \
                self._f_pos >= self._f_dur - 1.0:
            logger.log("已到末尾,从头重播")
            self._eof_handled = False
            self._seek(0.0)
            self.player.set_pause(False)
            self._playing = True
            self._show_ctrl()
            return
        self._playing = self.player.toggle()
        if self._playing:
            self._nudge()          # 不等 stall 自愈,当场把时钟推起来
        self._show_ctrl()
        logger.log("pause=%s" % (not self._playing))

    def next_video(self, auto=False):
        if not self.playlist.items:
            self._toast(tr("队列为空"))
            return
        v = self.playlist.next(wrap=not auto)
        if v is None:
            if auto:
                # 自动播完不再弹提示(用户要求);靠日志留痕
                logger.log("队列到尾,停止")
            return
        self.video = v
        self._resume_path = v.path
        self._resume_pos = self.library.resume_of(v.path) \
            if self.settings.get("auto_resume", True) else 0.0
        self._play_current()
        self._show_ctrl()

    def prev_video(self):
        if not self.playlist.items:
            return
        v = self.playlist.prev()
        if v is None:
            return
        self.video = v
        self._resume_path = v.path
        self._resume_pos = self.library.resume_of(v.path) \
            if self.settings.get("auto_resume", True) else 0.0
        self._play_current()
        self._show_ctrl()

    def _seek(self, sec):
        if not self.player or not self._loaded or self.player.idle():
            # 空载时 seek 是空操作,改走起播(mu_music 坑 16)
            if self.video:
                self._resume_pos = max(0.0, float(sec))
                self._resume_path = self.video.path
                self._play_current()
            return
        self.player.seek_to(sec)
        self._f_pos = float(sec)
        self._mark_seek()
        self._show_ctrl()

    def seek_rel(self, delta):
        delta = int(delta)
        now = time.time()
        prev = self._seek_osd
        # 1.2s 内连续按要累加显示(主流播放器都这么做的)
        if prev and now - prev[2] < 1.2:
            acc = prev[0] + delta
        else:
            acc = delta
        self._seek_from = self._f_pos
        target = max(0.0, self._f_pos + delta)
        if self._f_dur > 0:
            target = min(target, self._f_dur)
        self._seek_osd = (acc, now + 1.6, now, target)
        logger.log("seek %+ds → %.1fs (累计 %+ds)" % (delta, target, acc))
        self._seek(target)

    def _ff_start(self, direction):
        """按下左/右方向键:先走一个常规步进,并进入长按追踪
        (后续加速交给 _watch_ff 在 tick 里做)。"""
        self._ff_dir = direction
        self._ff_t0 = self._ff_last = time.time()
        self.seek_rel(SEEK_STEP if direction == "RIGHT" else -SEEK_STEP)

    def _watch_ff(self, now):
        """长按方向键时按持续时长加速连续 seek。方向松开(HAT 回中)
        或暂停(进控件焦点)时停止。"""
        if not self._ff_dir:
            return
        held = self.input.held_dir() if self.input else None
        if held != self._ff_dir:
            self._ff_dir = None
            return
        elapsed = now - self._ff_t0
        if elapsed < FF_DELAY:
            return
        # 步进随按住时长增长,但不超过上限
        step = int(min(FF_MAX_STEP,
                       SEEK_STEP * (1.0 + (elapsed - FF_DELAY) * FF_RATE)))
        # 重复间隔逐渐缩短
        interval = max(FF_INTERVAL_MIN,
                       FF_INTERVAL0 - (elapsed - FF_DELAY) * 0.05)
        if now - self._ff_last >= interval:
            self._ff_last = now
            self.seek_rel(step if self._ff_dir == "RIGHT" else -step)

    def change_volume(self, delta):
        # 用户刻度 0-100(百分比);播放器内部的 0-130 由后端自己换算
        v = int(self.settings.get("volume", 70)) + int(delta)
        v = max(0, min(config.VOL_MAX, v))
        self.settings["volume"] = v
        if self.player:
            self.player.set_volume(v)
        self._toast(tr("音量 %d%%", v), 1.2)
        self._show_ctrl()
        self._save_settings()
        # 不按下的瞬间写通路 —— keymon 收到同一个音量键也会写一次 OFF,
        # 两次“关→开”切换就是两声刺啦。只留一个延迟核对。
        self._path_due = time.time() + self.PATH_KEY_DELAY

    # ---- 0 档耳机电流声对策(MIYOO 专属;外放本来就正常,一律不动)----
    PATH_CTRL_NAME = "Playback Path"
    PATH_OFF = 0            # 本机候选表实测:0=OFF 1=RCV 2=SPK 3=HP 4=HP_NO_MIC …
    PATH_SPEAKER = 2
    PATH_HEADPHONE = 3
    PATH_POLL_T = 2.0       # 定期核对通路的间隔(一次 amixer ~12ms,别太密)
    PATH_KEY_DELAY = 0.25   # 按键后等多久再读(给 keymon 留出写 ALSA 的时间)

    def _amixer_set(self, name, value):
        """按控制名写 ALSA(本机 root 可写,不写死 numid,换固件编号也不会失效)。
        ⚠ 越界值会被 amixer 静默截断到最大项,所以只允许传已知合法档位。"""
        try:
            import subprocess
            r = subprocess.run(["amixer", "cset", "name='%s'" % name, str(value)],
                               capture_output=True, text=True, timeout=3)
            return r.returncode == 0
        except Exception as e:
            logger.error("写 ALSA 控制失败", e)
            return False

    def _read_playback_path(self):
        """读 ALSA 的 Playback Path(0=OFF 2=喇叭 3=耳机)。读不到 None。
        用 `cget` 只拿这一个控制:与 `contents` 一样 ~12ms,但不会被
        前面那些 BOOL 控制的 `: values=on` 带坑。"""
        try:
            import subprocess
            out = subprocess.run(["amixer", "cget", "name='%s'" % self.PATH_CTRL_NAME],
                                 capture_output=True, text=True, timeout=3).stdout
        except Exception as e:
            logger.error("读 ALSA 通路失败", e)
            return None
        return _amixer_value(out)

    def _apply_zero_mute(self):
        """libmpv 是新实例时(启动 / 待机唤醒重建)把静音状态补回去 ——
        它不记得上一轮设过 mute,而通路还由我们开着,不补就是漏音。"""
        if self._zero_fix and self.player and self.player.alive():
            self.player.set_mute(True)

    def _fix_zero_output(self, path):
        """path 是刚读到的 Playback Path。只在「插着耳机 + 通路被 keymon 关成 OFF」
        时接管:先让播放器静音、再把通路写回 HP(3)。其它情况什么都不动。
        ⚠ 顺序不能反:“通路开着 + SPK Volume=0”并不静音,先开通路会漏出
          一小下声音(音乐版实测:用户听到的是“从 4% 按到 0% 音量往上跳一下”)。
        ⚠ 没插耳机(外放)别接管 —— 外放的 OFF 是真静音且无噪声,系统原样才对。"""
        if path is None or not self.use_player:
            return
        live = bool(self.player and self.player.alive())
        if path != self.PATH_OFF:
            if self._zero_fix:              # 通路已被系统恢复 → 解除我们的静音
                self._zero_fix = False
                if live:
                    self.player.set_mute(False)
                logger.log("通路已恢复(%d) → 解除 0 档静音" % path)
            return
        in_hp = _hp_det_in(self._hpdet_node) if self._hpdet_node else None
        if in_hp is False:                  # 没插耳机:外放本来就没这毛病
            if self._zero_fix:              # 上一轮接管过(比如刚拔了耳机)
                if self._amixer_set(self.PATH_CTRL_NAME, self.PATH_OFF):
                    self._zero_fix = False
                    if live:
                        self.player.set_mute(False)
                    logger.log("0 档且没插耳机 → 交回系统静音")
                else:
                    logger.log("0 档:写回 OFF 失败,继续自己接管(别让通路悬着)")
            return
        if in_hp is None:                   # 检测脚读不到:不敢乱开通路
            if not self._hpdet_warned:
                self._hpdet_warned = True
                logger.log("找不到耳机检测脚,0 档电流声对策跳过")
            return
        if not live:
            # 播放器不在,静音无从保证 —— 开通路只会漏音,不如留着系统的 OFF
            return
        if not self._zero_fix:
            if not self.player.set_mute(True):
                logger.log("0 档:静音没写进去,本轮不动通路(否则会漏音)")
                return
            self._zero_fix = True
            logger.log("0 档 → 播放器静音 + 通路保持(消电流声)")
        if self._amixer_set(self.PATH_CTRL_NAME, self.PATH_HEADPHONE):
            logger.log("通路被系统关成 OFF(0 档) → 恢复为 HP(3)")

    def _watch_output(self, now):
        """定期核对输出通路。不能只在音量键后读:在启动器里改音量、待机前后
        被重置、漏收按键,都会让 0 档出现而不经过 change_volume。"""
        if not self.use_player or config.OFFSCREEN:
            return
        due = bool(self._path_due) and now >= self._path_due
        if not due and now - self._path_t < self.PATH_POLL_T:
            return
        self._path_due = 0.0
        self._path_t = now
        self._fix_zero_output(self._read_playback_path())

    def cycle_speed(self, step=1):
        i = max(0, min(len(SPEEDS) - 1, self._speed_idx + step))
        self._speed_idx = i
        if self.player:
            self.player.set_speed(SPEEDS[i])
        self._toast(tr("倍速 %s", SPEED_NAMES[i]), 1.4)
        self._show_ctrl()
        # 故意不调 _save_settings():临时倍速不该活到下次启动

    def cycle_aspect(self):
        cur = self.settings.get("aspect", "keep")
        try:
            i = ASPECTS.index(cur)
        except ValueError:
            i = 0
        i = (i + 1) % len(ASPECTS)
        self.settings["aspect"] = ASPECTS[i]
        if self.player:
            self.player.set_aspect(ASPECTS[i])
        self._toast(tr("画面比例 %s", ASPECT_NAMES[i]), 1.6)
        self._show_ctrl()
        self._save_settings()

    def toggle_sub(self):
        if not self.player:
            return
        subs = self.player.sub_tracks()
        self._subs = subs
        if not subs:
            # 没有内嵌轨就找同目录外挂字幕文件
            found = self._find_external_sub()
            if found and self.player.add_subtitle(found):
                self._toast(tr("字幕: %s", os.path.basename(found)))
                self.settings["sub_visible"] = True
            else:
                self.settings["sub_visible"] = not self.settings.get("sub_visible", True)
                self._toast(tr("字幕 开") if self.settings["sub_visible"] else tr("字幕 关"))
            self.player.set_sub_visible(bool(self.settings["sub_visible"]))
            self._show_ctrl()
            self._save_settings()
            return
        vis = self.settings.get("sub_visible", True)
        if vis:
            nxt = self.player.cycle_sub()
            if nxt == "no":
                self.settings["sub_visible"] = False
                self._toast(tr("字幕 关"))
            else:
                lbl = self._track_label(self.player.sub_tracks(), nxt)
                self._toast(tr("已切到字幕 %s", lbl))
        else:
            self.settings["sub_visible"] = True
            self.player.set_sub(subs[0]["id"])
            self._toast(tr("已切到字幕 %s", self._track_label(subs, subs[0]["id"])))
        self.player.set_sub_visible(bool(self.settings["sub_visible"]))
        self._show_ctrl()
        self._save_settings()

    def _find_external_sub(self, video=None):
        v = video or self.video
        if not v:
            return None
        base = os.path.splitext(v.path)[0]
        for ext in config.SUB_EXTS:
            for cand in (base + ext, base + ext.upper()):
                if os.path.exists(cand):
                    return cand
        for d in config.SUB_DIR_NAMES:
            dd = os.path.join(os.path.dirname(v.path), d)
            if os.path.isdir(dd):
                for fn in os.listdir(dd):
                    stem = os.path.splitext(fn)[0].lower()
                    if os.path.splitext(fn)[1].lower() in config.SUB_EXTS and \
                            stem and stem in os.path.basename(v.path).lower():
                        return os.path.join(dd, fn)
        return None

    @staticmethod
    def _track_label(tracks, tid):
        for t in tracks:
            if t.get("id") == tid:
                return t.get("title") or t.get("lang") or ("#%s" % tid)
        return "#%s" % tid

    def cycle_audio(self):
        if not self.player:
            return
        auds = self.player.audio_tracks()
        self._auds = auds
        if len(auds) < 2:
            self._toast(tr("单音轨"))
            return
        nxt = self.player.cycle_audio()
        self._toast(tr("已切到音轨 %s", self._track_label(
            self.player.audio_tracks(), nxt)))
        self._show_ctrl()

    # ---------- 字幕面板 / 音轨面板(MKV 多轨,各司其职) ----------
    def open_sub_panel(self):
        """只列当前片子的内嵌字幕轨 + 关闭项。"""
        if not self.player:
            self._toast(tr("未在播放"))
            return
        self._refresh_tracks()
        items = []
        subs = self._subs or []
        if subs:
            for t in subs:
                tid = t["id"]
                label = t.get("title") or t.get("lang") or ("#%s" % tid)
                bits = [b for b in (t.get("codec"),
                                    tr("外挂") if t.get("external") else "") if b]
                items.append({"label": label, "sub": " · ".join(bits),
                              "selected": bool(t.get("selected")),
                              "act": (lambda x=tid: self._pick_sub(x))})
            items.append({"label": tr("关闭字幕"), "sub": "",
                          "selected": not self.settings.get("sub_visible", True),
                          "act": lambda: self._sub_off()})
        else:
            items.append({"label": tr("无内嵌字幕"),
                          "sub": tr("同目录外挂字幕自动加载"),
                          "disabled": True})
        sel = next((i for i, it in enumerate(items) if it.get("selected")), 0)
        self.panel = {"kind": "tracks", "title": tr("字幕"),
                      "items": items, "sel": sel}

    def open_audio_panel(self):
        """只列当前片子的音轨(单轨时置灰)。"""
        if not self.player:
            self._toast(tr("未在播放"))
            return
        self._refresh_tracks()
        items = []
        auds = self._auds or []
        if len(auds) >= 2:
            for t in auds:
                tid = t["id"]
                label = t.get("title") or t.get("lang") or ("#%s" % tid)
                bits = [b for b in (t.get("codec"),
                                    tr("外挂") if t.get("external") else "") if b]
                items.append({"label": label, "sub": " · ".join(bits),
                              "selected": bool(t.get("selected")),
                              "act": (lambda x=tid: self._pick_audio(x))})
        elif len(auds) == 1:
            t = auds[0]
            items.append({"label": t.get("title") or t.get("lang") or ("#%s" % t["id"]),
                          "sub": t.get("codec", ""), "selected": True, "disabled": True})
        else:
            items.append({"label": tr("无音轨"), "disabled": True})
        sel = next((i for i, it in enumerate(items) if it.get("selected")), 0)
        self.panel = {"kind": "tracks", "title": tr("音轨"),
                      "items": items, "sel": sel}

    def _pick_sub(self, tid):
        if not self.player:
            return
        self.player.set_sub(tid)
        self.player.set_sub_visible(True)
        self.settings["sub_visible"] = True
        self._save_settings()
        lbl = self._track_label(self.player.sub_tracks(), tid)
        self._toast(tr("已切到字幕 %s", lbl))

    def _sub_off(self):
        if not self.player:
            return
        self.player.set_sub(None)
        self.player.set_sub_visible(False)
        self.settings["sub_visible"] = False
        self._save_settings()
        self._toast(tr("字幕 关"))

    def _pick_audio(self, tid):
        if not self.player:
            return
        self.player.set_audio(tid)
        lbl = self._track_label(self.player.audio_tracks(), tid)
        self._toast(tr("已切到音轨 %s", lbl))

    def toggle_fav(self):
        if not self.video:
            return
        on = self.library.toggle_fav(self.video.path)
        self._toast(tr("已收藏") if on else tr("已取消收藏"), 1.4)

    def _show_ctrl(self):
        self._ctrl_until = time.time() + CTRL_HIDE_AFTER

    # ---------- 主循环 ----------
    def run(self):
        self._recover_backlight()
        self._apply_sleep_block(bool(self.settings.get("keep_screen_on", True)))
        self._scan_async()
        self._splash()
        # 启动就在播放页小窗里显示上一部:必须真装载才能出画面,
        # 但用 play=False —— 开机就炸响很容打扰到别人。
        if self.video and self.player:
            self._resume_path = self.video.path
            self._resume_pos = self.library.resume_of(self.video.path) \
                if self.settings.get("auto_resume", True) else 0.0
            self.page = PAGE_PLAYER
            self._fullscreen = False
            resume = self._resume_pos
            self._play_current(play=False)
            logger.log("启动恢复上次:%s @ %.1fs(小窗,未起播)" % (
                self.video.name, resume))
        logger.log("主循环开始")
        last = time.time()
        while self._running:
            now = time.time()
            dt = now - last
            last = now
            try:
                evs = self.input.drain() if self.input else []
            except Exception:
                evs = []
            if evs:
                self._handle(evs)
            try:
                self._tick(dt, now)
            except Exception as e:
                # tick 里出错不该干掉整个程序(上次就是日志函数没定义
                # 导致开屏即退)。记下来继续跑,连续太多次才退。
                self._tick_err += 1
                logger.error("tick 异常 #%d" % self._tick_err, e)
                if self._tick_err >= 20:
                    logger.error("tick 连续异常过多,退出")
                    break
            try:
                self.render()
            except Exception as e:
                self._draw_err += 1
                logger.error("渲染异常 #%d" % self._draw_err, e)
                # 连续失败先试着重建渲染器(待机唤醒后 renderer 会失效),
                # 重建成功就继续跑 —— 不能一上来就把整个 app 踢掉。
                if self._draw_err in (3, 7):
                    try:
                        if self.ui.recreate_renderer():
                            logger.log("渲染连续失败 → 已尝试重建渲染器")
                    except Exception as e2:
                        logger.error("重建渲染器失败", e2)
                if self._draw_err >= 20:
                    logger.error("连续渲染失败(已尝试重建),退出")
                    break
            self._watch_power(now)
            self._sleep_frame()
        self._cleanup()

    def _sleep_frame(self):
        """播放页靠 libmpv 的 render 自带节流;暂停与静态页面要主动降帧,
        否则会空转把 CPU 吃满、机器发热。"""
        if self.page == PAGE_PLAYER and self._playing and self._loaded:
            return
        if self.page == PAGE_PLAYER and self._loaded and not self._playing:
            time.sleep(0.05)        # 暂停:20fps 足够
            return
        time.sleep(0.045)           # 列表/设置:约 22fps

    def _tick(self, dt, now):
        # 帧率统计(每 2s 结算一次)
        self._fps_n += 1
        if now - self._fps_t >= 2.0:
            self._fps = self._fps_n / (now - self._fps_t)
            self._fps_n = 0
            self._fps_t = now
        # 长按方向键连续快进(仅全屏播放页、非暂停时跟踪)
        if self._ff_dir:
            if self.page == PAGE_PLAYER and self._playing and self._loaded:
                self._watch_ff(now)
            else:
                self._ff_dir = None
        if self._kick_at and now >= self._kick_at:
            self._kick_at = 0.0
            self._refresh_tracks()
        if self.player and self._loaded:
            try:
                self.player.pump_events()
            except Exception as e:
                logger.error("pump_events", e)
        if self.page == PAGE_PLAYER and self.player and self._loaded:
            st = self.player.probe()
            if st:
                if self._accept_pos(st.get("pos") or 0.0, now):
                    self._f_pos = float(st.get("pos") or 0.0)
                d = float(st.get("dur") or 0.0)
                if d > 0:
                    self._f_dur = d
                # 用户刚发过播放/暂停指令时先信任本地意图 ——
                # mpv 的 pause 属性在频繁切换时会滞后,拿它反向覆盖
                # _playing 会让界面一直显示暂停,看着就是卡死。
                if now - self._play_cmd_at > 0.8:
                    real = not st.get("paused")
                    if real == self._playing:
                        self._resync = 0
                    elif self._playing and not real and self._resync < 3:
                        # 用户要播而 mpv 却停着:先补发恢复,不直接把
                        # 界面改成暂停(否则看着就是“卡住不动”)。
                        self._resync += 1
                        self.player.set_pause(False)
                        self._play_cmd_at = now
                        logger.log("检测到意外暂停 → 补发恢复 #%d" % self._resync)
                    else:
                        logger.log("播放状态跟随 mpv: %d→%d (pos=%.1f)" % (
                            int(self._playing), int(real), self._f_pos))
                        self._playing = real
                        self._resync = 0
                # 只走 _watch_eof(它内部会查 eof-reached 并做三重保护);
                # 直接用 st["eof"] 会绕过保护造成切集风暴。
                if self._watch_eof():
                    self._on_finished()
                self._watch_stall(st, now)
        # 每 10s 存一次位置,崩溃/断电也能续播
        if self.video and self._loaded and now - getattr(self, "_state_t", 0) > 10.0:
            self._state_t = now
            self._save_state()
        # 定期核对输出通路(0 档耳机电流声对策,见 _fix_zero_output)
        self._watch_output(now)
        self._heartbeat(now)
        self._maybe_thumbs()

    def _heartbeat(self, now):
        """周期状态快照。现场排障时最有用的就是这行 —— 能看出卡在哪。
        日志绝不能拖死主循环,所以整块包起来。"""
        if now - self._hb_t < 20.0:
            return
        self._hb_t = now
        try:
            logger.heartbeat({
                "page": PAGE_LABELS[self.page],
                "mode": "全屏" if self._fullscreen else "小窗",
                "pos": round(self._f_pos, 1),
                "dur": round(self._f_dur, 1),
                "play": int(bool(self._playing)),
                "load": int(bool(self._loaded)),
                "fps": round(self._fps, 1),
                "idx": "%d/%d" % (self.playlist.index + 1, self.playlist.count()),
                "err": self._draw_err + self._tick_err,
            })
        except Exception as e:
            logger.error("心跳日志失败", e)

    def _watch_eof(self):
        if not self.player:
            return False
        fin, why = self.player.is_finished()
        if not fin:
            return False
        # 硬保护 1:时长还没读到就报“播完”一定是假的 —— 切文件时
        # 旧事件的典型特征(设备实测到 dur=0.0)。
        if self._f_dur <= 0:
            logger.log("eof 忽略(dur 未知) why=%s" % why)
            return False
        # 硬保护 2:刚装载 3s 内的 end-file 属于上一个文件
        if time.time() - self._loaded_at < 3.0:
            logger.log("eof 忽略(装载保护期) why=%s" % why)
            return False
        # 硬保护 3:位置离结尾还远不可能是自然播完
        if self._f_pos < self._f_dur - 2.0:
            logger.log("eof 忽略(pos=%.1f dur=%.1f) why=%s" % (
                self._f_pos, self._f_dur, why))
            return False
        logger.log("eof: %s pos=%.1f dur=%.1f" % (why, self._f_pos, self._f_dur))
        return True

    def _on_finished(self):
        # 幂等:keep-open 下 eof-reached 会一直为真,不卡一下会每帧触发,
        # 把队列一路刷到尾。
        if self._eof_handled:
            return
        self._eof_handled = True
        self._save_pos()
        if self.settings.get("auto_next", True):
            self.next_video(auto=True)
        else:
            self._playing = False
            logger.log("播放结束(未开自动下一集)")

    def _save_pos(self):
        if self.video and self._f_dur:
            self.library.remember(self.video.path, self._f_pos, self._f_dur)

    def _watch_stall(self, st, now):
        """画面冻住的自愈:位置长时间不动但仍在"播放"就逐级处理。
        判据必须吃 probe() 快照,不能拿"查询返回 0"当故障(mu_music 假阳性教训)。"""
        if not st or st.get("paused") or not self._playing:
            self._stall_stage = 0
            self._stall_pos = -1.0
            return
        pos = float(st.get("pos") or 0.0)
        if pos <= 0 or not st.get("dur"):
            return
        if now - self._seek_at < SEEK_GRACE:
            # 刚 seek/装载完:只跟位置,不判停滞(宽限窗结束后重新计时)
            self._stall_pos = pos
            self._stall_since = now
            return
        if abs(pos - self._stall_pos) > 0.4:
            self._stall_pos = pos
            self._stall_since = now
            self._stall_stage = 0
            return
        if now - self._stall_since < STALL_LIMIT:
            return
        self._stall_stage += 1
        self._stall_since = now
        # 分级自愈。日志证明“按播放后时间轴停住”这个场景下,
        # 同位置 seek 能把它推动(20.8s 重发 seek → 23.3s 已正常),
        # 所以第一级就用 seek,不要浪费在重发 set_pause 上。
        if self._stall_stage == 1:
            logger.log("播放停滞(pos=%.1f) → 同位置轻推 seek" % pos)
            self.player.seek_to(pos)
        elif self._stall_stage == 2 and pos > 2:
            logger.log("播放停滞未解(pos=%.1f) → 回退 seek" % pos)
            self.player.seek_to(max(0.0, pos - 0.5))
        elif self._stall_stage >= 3:
            logger.log("播放停滞升级 → 重载文件")
            self._resume_path = self.video.path if self.video else None
            self._resume_pos = pos
            self._play_current()
            self._stall_stage = 0

    def _refresh_tracks(self):
        if not self.player:
            return
        try:
            self._subs = self.player.sub_tracks()
            self._auds = self.player.audio_tracks()
            logger.log("轨道: 字幕 %d 条 / 音轨 %d 条" % (len(self._subs), len(self._auds)))
        except Exception as e:
            logger.error("取轨道失败", e)

    def _scan_async(self):
        if self.library.count():
            return
        import threading

        def work():
            try:
                # 扫整张卡时不限制到 Video 目录;系统目录由 SKIP_DIR_NAMES 裁掉
                roots = (config.STORAGE_ROOTS
                         if int(self.settings.get("scan_idx", 0)) == 1 else None)
                n = self.library.scan(roots)
                logger.log("后台扫描完成 %d" % len(n))
                self._relink()
            except Exception as e:
                logger.error("扫描失败", e)
            self.library.scanning = False
        threading.Thread(target=work, daemon=True).start()
        self.library.scanning = True

    def _relink(self):
        """扫描完成后重连队列:启动时从 state.json 恢复的路径在扫描前查不到
        实体,不重连就会一直是空队列(mu_music 同款问题)。"""
        try:
            idx = self.library._path_idx
            items = [idx[p] for p in [v.path for v in self.playlist.items]
                     if p in idx]
            if items:
                keep = self.video.path if self.video else None
                pos = next((i for i, v in enumerate(items)
                            if v.path == keep), 0)
                self.playlist.set_list(items, pos)
                self.video = self.playlist.current()
            self._thumb_fail = set()     # 重新扫描后:失败的缩略图再给一次机会
            self._queue_thumbs()
        except Exception as e:
            logger.error("重连队列失败", e)

    def _maybe_thumbs(self):
        """后台为可见行生成缩略图,并发 2 路。
        ffmpeg 每张 1~2s(大头是读片+解码,不是参数),串行一页 6 张要 8s+;
        H616 4 核开 2 路能把一页拉到 4~5s。MIYOO 的 libmpv 抽帧本身是单 worker
        队列,多一路只是排队不抢资源。"""
        if not self.settings.get("thumb", True) or config.OFFSCREEN:
            return
        # 正在播放时暂停抽帧:后台抽帧线程会另起一个 libmpv 实例,与主
        # 播放器抢 CPU,导致 1080p 掉帧 + 音频 underrun 爆音。离开播放再补。
        if self.page == PAGE_PLAYER and self._playing and self._loaded:
            return
        if self._thumb_busy >= 2 or not self._thumb_queue:
            return
        path = self._thumb_queue.pop(0) if self._thumb_queue else None
        if path is None:
            return
        import threading
        video = self.library.find(path)
        if video is None:
            logger.error("缩略图跳过:找不到条目 %s" % path)
            return
        if vl.has_thumb(video, THUMB_GEN_W, THUMB_GEN_H):
            return

        self._thumb_busy += 1

        def work(v=video):          # 默认参数绑定,不能只靠闭包里的循环变量
            try:
                r = vl.make_thumb(v, THUMB_GEN_W, THUMB_GEN_H)
                if r is None:
                    # 失败记黑名单(否则每次按键/翻页重排都会反复卡在同一批)
                    self._thumb_fail.add(v.path)
                    logger.error("缩略图失败(返回空) %s %s" % (
                        os.path.basename(v.path), getattr(vl, "_last_err", "")))
                # 抽帧时顺手把时长也探了:列表要显示时长,而 ffprobe 很快
                if not v.dur:
                    d = self.library.probe_duration(v.path)
                    if self.library.set_dur(v.path, d):
                        self.library.save_db()
            except Exception as e:
                logger.error("缩略图失败 %s" % os.path.basename(v.path), e)
            finally:
                self._thumb_busy -= 1
        threading.Thread(target=work, daemon=True).start()

    # ---------- 按键 ----------
    def _handle(self, events):
        for e in events:
            logger.key(e)
            if e == "MENU_HOLD":
                logger.log("长按 MENU → 退出")
                self._running = False
                return
            if e == "VOL_UP":
                self.change_volume(VOL_STEP)
                continue
            if e == "VOL_DOWN":
                self.change_volume(-VOL_STEP)
                continue
            if self.screen == "splash":
                return
            if self.panel:
                self._handle_panel(e)
                return
            if self.page == PAGE_LIBRARY:
                self._handle_library(e)
            elif self.page == PAGE_PLAYER:
                self._handle_player(e)
            else:
                self._handle_settings(e)

    def _ltrig(self, name, action):
        """扳机双击确认(沿用 mu_music 的防误触设计)。action 是待执行的函数。"""
        if not self.settings.get("trig_double", True):
            action()
            return
        now = time.time()
        last = self._trig_at.get(name, 0.0)
        if now - last <= TRIG_DBL_WINDOW:
            self._trig_at[name] = 0.0
            action()
        else:
            self._trig_at[name] = now
            self._toast(tr("双击才切集,再按一次 %s 确认", name), 1.0)

    def _handle_player(self, e):
        # 小窗与全屏的方向键语义完全不同,分开走
        if self._fullscreen:
            self._handle_fs_keys(e)
        else:
            self._handle_win_keys(e)

    def _handle_win_keys(self, e):
        """小窗:方向键**只**做焦点选择,不参与快进快退与亮度。"""
        self._show_ctrl()
        if e == "A":
            self._activate_focus()
        elif e == "Y":
            self.toggle_play()
        elif e in ("UP", "DOWN", "LEFT", "RIGHT"):
            self._nav_focus_win(e)
        elif e == "B":
            if self._focus_area == "queue":      # 列表 → 画面 → 视频库
                self._focus_area = "video"
                return
            self._save_pos()
            self.page = PAGE_LIBRARY
            self.focus = "list"
            logger.log("小窗 → 视频库(音频继续)")
        elif e in ("L1", "R1"):
            self._switch_page(-1 if e == "L1" else 1)
        elif e == "L2":
            self._ltrig("L2", self.prev_video)
        elif e == "R2":
            self._ltrig("R2", lambda: self.next_video(auto=False))
        elif e == "X":
            self.toggle_fav()
        elif e == "SELECT":
            self.toggle_sub()
        elif e == "MENU":
            self.cycle_audio()
        elif e == "START":
            self.enter_fullscreen()

    def _handle_fs_keys(self, e):
        """全屏:播放中方向键 = 亮度/seek;**暂停后方向键 = 控件焦点**。"""
        paused = self._playing is False and self._loaded
        if e == "A":
            if paused and self._fs_focus is not None:
                self._activate_fs()      # 暂停且已移过焦点 → 执行焦点项
                return
            self.toggle_play()
            if self._playing:            # 恢复播放就退出选择态
                self._fs_focus = None
            return
        if e == "Y":
            if paused:
                # 暂停时控件层已显示:沿用原行为(有焦点执行 / 否则恢复播放)
                if self._fs_focus is not None:
                    self._activate_fs()
                else:
                    self.toggle_play()
                return
            # 播放中按 Y = 呼出/收起控件层, 不暂停(用户要求)
            if self._ctrl_shown():
                self._ctrl_until = 0.0
            else:
                self._show_ctrl()
            return
        if e in ("UP", "DOWN", "LEFT", "RIGHT"):
            if paused:
                self._ff_dir = None
                self._nav_focus_fs(e)
            elif e == "LEFT":
                self._ff_start("LEFT")
            elif e == "RIGHT":
                self._ff_start("RIGHT")
            elif e == "UP":
                self.change_brightness(BRIGHT_STEP)
            else:
                self.change_brightness(-BRIGHT_STEP)
            self._show_ctrl()
            return
        if e == "B":
            if not self._loaded:
                # 空态没有画面可缩,直接回视频库,不要让人按两次
                self._save_pos()
                self.page = PAGE_LIBRARY
                self.focus = "list"
                logger.log("空态全屏 → 视频库")
                return
            self._fullscreen = False
            self._focus_area = "video"
            self._fs_focus = None
            self._show_ctrl()
            logger.log("全屏 → 小窗")
            return
        if e == "START":
            self.toggle_fullscreen()
        elif e in ("L1", "R1"):
            self._toast(tr("全屏中 · 按 B 出小窗"), 1.4)
            logger.log("全屏模式忽略 %s(防误触切页)" % e)
        elif e == "L2":
            self._ltrig("L2", self.prev_video)
        elif e == "R2":
            self._ltrig("R2", lambda: self.next_video(auto=False))
        elif e == "X":
            self.toggle_fav()
        elif e == "SELECT":
            self.toggle_sub()
        elif e == "MENU":
            self.cycle_audio()

    def _nav_focus_fs(self, e):
        """全屏暂停时的控件焦点移动。↑/↓ 在进度条与按钮行之间跳。"""
        n = len(FS_CTRL)
        cur = self._fs_focus
        if cur is None:
            cur = 1                       # 默认落在播放/暂停上
        if e == "UP":
            cur = -1 if cur != -1 else 1
        elif e == "DOWN":
            cur = 1 if cur == -1 else cur
        elif e == "LEFT":
            cur = -1 if cur <= 0 else cur - 1
        elif e == "RIGHT":
            cur = -1 if cur >= n - 1 else cur + 1
        self._fs_focus = cur
        if cur == -1:
            self._toast(tr("进度条 · ←→ 跳转"), 1.0)
        else:
            self._toast(tr(FS_LABELS[cur]), 1.0)

    def _activate_fs(self):
        """全屏暂停态按 A 执行焦点项。
        ⚠ 每个 FS_CTRL 项都必须有分支,否则按下去“没反应也没变化”
        (曾经就漏了 play 与 fav,而且末尾无条件把 _playing 写回 False)。"""
        cur = self._fs_focus
        if cur is None:
            self.toggle_play()
            return
        if cur == -1:                     # 进度条上按 A = 退出选择态继续播
            self._fs_focus = None
            self.toggle_play()
            return
        key = FS_CTRL[cur]
        self._fs_focus = None
        if key == "play":
            self.toggle_play()
            return                        # 恢复播放就退出选择态
        if key == "prev":
            self.prev_video()
        elif key == "next":
            self.next_video(auto=False)
        elif key == "sub":
            self.open_sub_panel()
        elif key == "audio":
            self.open_audio_panel()
        elif key == "fav":
            self.toggle_fav()
        elif key == "window":
            self._fullscreen = False
            self._focus_area = "video"
            return
        # 执行完保持原状:进到这个函数时本来就是暂停态,
        # 再强写 _playing 会与 mpv 实际状态对不上,触发自愈反复抖动。

    def _nav_focus_win(self, e):
        """小窗方向键:四个方向**只**在元素之间移动焦点。
        布局是「画面左上 / 信息左下 / 列表右侧」,所以:
          video  →右去 queue、→下去 meta
          meta   →上去 video、→右去 queue
          queue  →左/上去 video,↑↓ 在列表内选片
        亮度与快进退不在小窗做 —— 那是全屏的事。"""
        items = self.playlist.items
        area = self._focus_area
        # 焦点变化不弹文字提示 —— 选中框与底色已经说明了,弹层只会遮画面
        if area == "queue":
            # 画面在左、列表在右 → ← 回画面;↑ 在首项时越界也回画面。
            # ↑↓ 优先用来在列表里选片(列表项本身就是可选元素)。
            if e == "LEFT":
                self._focus_area = "video"
            elif e == "UP":
                if self._queue_sel <= 0 or not items:
                    self._focus_area = "video"
                else:
                    self._queue_sel -= 1
            elif e == "DOWN" and items:
                self._queue_sel = min(len(items) - 1, self._queue_sel + 1)
            return
        if area == "meta":
            if e in ("UP", "LEFT"):
                self._focus_area = "video"
            elif e == "RIGHT" and items:
                self._focus_area = "queue"
                self._queue_sel = max(0, self.playlist.index)
            return
        # video
        if e == "RIGHT" and items:
            self._focus_area = "queue"
            self._queue_sel = max(0, self.playlist.index)
        elif e == "DOWN":
            self._focus_area = "meta"
        elif e in ("UP", "LEFT"):
            self._toast(tr("按 A 进全屏后再用方向键"), 1.4)

    def _activate_focus(self):
        """A 键:对当前焦点元素执行动作。"""
        if self._fullscreen:
            self.toggle_play()
            return
        items = self.playlist.items
        if self._focus_area == "queue" and items:
            idx = max(0, min(len(items) - 1, self._queue_sel))
            if idx == self.playlist.index:
                self.toggle_play()        # 已经在这部上,A 就当作播放/暂停
                return
            self.play_video(items[idx], items, idx, fullscreen=False)
            logger.log("队列焦点 → 播放 %s" % items[idx].name)
            return
        if self._focus_area == "meta":
            self.toggle_fav()             # 信息区显示的就是收藏状态
            return
        self.enter_fullscreen()

    def enter_fullscreen(self):
        """小窗焦点在画面时按 A → 全屏并起播。"""
        if self.video is None:
            self._toast(tr("没有可播放的视频"))
            self.page = PAGE_LIBRARY
            return
        if not self._loaded:
            # 启动恢复的待命态(还没起播):按 A 直接起播;起播失败别进空全屏
            self._play_current(play=True)
            if not self._loaded:
                return
        self._fullscreen = True
        self._focus_area = "video"
        if not self._playing and self.player and self._loaded:
            self.player.set_pause(False)
            self._playing = True
            self._play_cmd_at = time.time()
            self._nudge()
        self._last_frame = None        # 进全屏尺寸变了,丢缓存帧
        self._last_frame_sz = None
        logger.log("小窗 → 全屏播放(A)")

    def toggle_fullscreen(self):
        self._fullscreen = not self._fullscreen
        if not self._fullscreen:
            self._focus_area = "video"
            self._fs_focus = None
            self._show_ctrl()
        # 模式切换不弹提示 —— 画面本身已经足够说明,弹层只会碍事
        logger.log("播放页模式 → %s" % ("全屏" if self._fullscreen else "小窗"))

    # ---- 亮度 ----
    def _bl_max(self):
        try:
            with open(os.path.join(os.path.dirname(BL_NODE), "max_brightness")) as f:
                return max(1, int(f.read().strip()))
        except Exception:
            return 255

    def _bright_read(self):
        """当前亮度百分比。读不到返回 None(不能当成 0)。"""
        if BL_KIND == "disp":
            v = self._disp_get_level()          # 0~200 标度
            return None if v is None else int(round(v * 100.0 / DISP_GET_MAX))
        if BL_KIND == "file":
            v = self._read_bl()
            return None if v is None else int(round(v * 100.0 / self._bl_max()))
        return None

    def _bright_write(self, pct):
        pct = max(0, min(100, int(pct)))
        if BL_KIND == "disp":
            # SET(0~255) 与 GET(0~200) 不同标度且经了亮度曲线,不能直接换算写回
            # —— 用二分逼近把 GET 拉到目标值(与合盖熄屏还原同一条验证过的路)
            return self._disp_restore_to(int(round(pct * DISP_GET_MAX / 100.0)))
        if BL_KIND == "file":
            return self._write_bl(int(round(pct * self._bl_max() / 100.0)))
        return False

    def change_brightness(self, delta):
        cur = self._bright_read()
        if cur is None:
            if not self._bri_warned:
                self._bri_warned = True
                logger.log("本机无可用亮度接口(BL_KIND=%r)" % BL_KIND)
            self._toast(tr("本机不支持亮度调节"), 1.8)
            return
        target = max(BRIGHT_MIN, min(100, cur + int(delta)))
        if target == cur:
            self._toast(tr("亮度 %d%%", cur), 1.0)
            return
        self._bright_write(target)
        self._toast(tr("亮度 %d%%", target), 1.2)
        logger.log("亮度 %d%% → %d%%" % (cur, target))

    def _handle_library(self, e):
        if self.level == LEVEL_ROOT:
            self._handle_lib_root(e)
        else:
            self._handle_lib_folder(e)

    def _groups(self):
        return self.library.folder_groups()

    def _rows(self):
        if self.level == LEVEL_ROOT:
            return self._groups()
        return self.library.videos_of(self.cur_group)

    def _page_rows(self, row_h):
        h = self.ui.screen_height
        return max(3, int(h - self._chrome_top() - NAV_H - 14) // row_h)

    def _chrome_top(self):
        return self._hint_off() + TOPBAR_H

    def _hint_off(self):
        """按键提示开着就占一行;关掉后那一行自动让给状态栏。"""
        return HINT_H

    def _handle_lib_root(self, e):
        rows = self._rows()
        per = self._page_rows(GROUP_ROW_H)
        pages = max(1, (len(rows) + per - 1) // per)
        if e in ("UP", "DOWN"):
            self._move_index(e, len(rows), per, "row_sel")
        elif e == "LEFT":
            self.page_no = max(0, self.page_no - 1)
            self._clamp_sel(len(rows), per, "row_sel")
        elif e == "RIGHT":
            self.page_no = min(pages - 1, self.page_no + 1)
            self._clamp_sel(len(rows), per, "row_sel")
        elif e == "L1":
            self._switch_page(-1)
        elif e == "R1":
            self._switch_page(1)
        elif e == "A":
            idx = self._abs_sel(len(rows), per)
            if 0 <= idx < len(rows):
                self._root_page = self.page_no
                self._root_sel = self.row_sel
                self._open_group(rows[idx])
        elif e == "B":
            self._exit_request()

    def _open_group(self, g):
        self.cur_group = g["key"]
        self.level = LEVEL_FOLDER
        self.row_sel = 0
        self.page_no = 0
        self._queue_thumbs()
        logger.log("进入分组 %s(%d)" % (g["name"], g["n"]))

    def _handle_lib_folder(self, e):
        rows = self._rows()
        grid = self._is_grid()
        cols = self._grid_dims(self.ui.screen_width)[0] if grid else 1
        per = self._per_page()
        pages = max(1, (len(rows) + per - 1) // per)
        if grid:
            # 宫格:方向上/下跳一整行,左/右逐格;翻页交给 L1/R1
            step = {"UP": -cols, "DOWN": cols, "LEFT": -1, "RIGHT": 1}.get(e)
            if step is not None:
                self._move_sel(rows, step, per, pages)
        else:
            if e == "UP":
                self._move_sel(rows, -1, per, pages)
            elif e == "DOWN":
                self._move_sel(rows, 1, per, pages)
            elif e == "LEFT":
                self.page_no = max(0, self.page_no - 1)
                self._clamp_sel(len(rows), per, "row_sel")
            elif e == "RIGHT":
                self.page_no = min(pages - 1, self.page_no + 1)
                self._clamp_sel(len(rows), per, "row_sel")
        if e == "L1":
            self._switch_page(-1)
        elif e == "R1":
            self._switch_page(1)
        elif e == "A":
            idx = self._abs_sel(len(rows), per)
            if 0 <= idx < len(rows):
                self.play_video(rows[idx], rows, idx)
        elif e == "X":
            idx = self.page_no * per + self.row_sel
            if 0 <= idx < len(rows):
                on = self.library.toggle_fav(rows[idx].path)
                self._toast(tr("已收藏") if on else tr("已取消收藏"), 1.2)
        elif e == "Y":
            self.toggle_view()
        elif e == "B":
            self.level = LEVEL_ROOT
            # ☠ 必须恢复最外层的页码/选中:目录里翻过页时 page_no 可能是 3,
            #   带回 root 会越界 → _visible() 取空 → 中间一片白屏
            self.page_no = getattr(self, "_root_page", 0)
            self.row_sel = getattr(self, "_root_sel", 0)
            self.focus = "list"
        self._queue_thumbs()

    def _move_sel(self, rows, delta, per, pages):
        idx = max(0, min(len(rows) - 1, self.page_no * per + self.row_sel + delta))
        self.page_no = min(pages - 1, idx // per)
        self.row_sel = idx - self.page_no * per

    def _is_grid(self):
        return int(self.settings.get("view_idx", 1)) == 1

    def toggle_view(self):
        self.settings["view_idx"] = 0 if self._is_grid() else 1
        self._save_settings()
        self.row_sel = min(self.row_sel, self._per_page() - 1)
        self._queue_thumbs()
        self._toast(tr("视频库视图 %s", tr(VIEW_NAMES[
            int(self.settings["view_idx"])])), 1.4)

    def _per_page(self):
        if self.level != LEVEL_FOLDER:
            return self._page_rows(GROUP_ROW_H)
        if self._is_grid():
            cols, gap, cw, ch = self._grid_dims(self.ui.screen_width)
            return max(2, cols * self._grid_rows_fit(gap, ch))
        return self._page_rows(VIDEO_ROW_H)

    def _grid_dims(self, w):
        cols = 3 if w >= 620 else 2
        gap = 10
        cw = (w - gap * (cols + 1)) // cols
        ch = int(cw * 9 / 16)
        return cols, gap, cw, ch

    def _grid_rows_fit(self, gap, ch):
        h = self.ui.screen_height
        avail = h - self._chrome_top() - NAV_H - 12
        # 图下只留一行名字(时长/续播都叠在图上),否则 480 高装不下两行
        return max(1, int((avail + gap) // (ch + 26 + gap)))

    def _toggle_simplified(self):
        self.settings["thumb"] = not self.settings.get("thumb", True)
        # 整句走 tr,不要 "缩略图 " + tr("开") 这样拼 —— 拼完的串永远查不到表
        self._toast(tr("缩略图 %s", tr("开") if self.settings["thumb"] else tr("关")), 1.2)
        self._save_settings()

    def _queue_thumbs(self):
        """把缺缩略图的视频排进后台队列:目录页时当前页/下一页优先,其余全库随后。
        视频库最外层顶部的「获取缩略图 X/Y」按全库算,所以队列要覆盖全库
        (以前只排当页+下一页,进度数字永远不会涨到顶)。"""
        if not self.settings.get("thumb", True):
            return
        first = []
        if self.level == LEVEL_FOLDER:
            rows = self._rows()
            per = self._per_page()
            lo = self.page_no * per
            first = rows[lo:lo + 2 * per]
        q = []
        seen = set()
        fail = self._thumb_fail
        for v in list(first) + list(self.library.videos):
            p = v.path
            if p in seen or p in fail:
                continue
            seen.add(p)
            if not vl.has_thumb(v, THUMB_GEN_W, THUMB_GEN_H):
                q.append(p)
        self._thumb_queue = q

    def _exit_request(self):
        """视频库首页连按两次 B 才退出(与 mu_music 一致)。"""
        now = time.time()
        if now - self._exit_at < 2.0:
            self._running = False
            logger.log("双击 B → 退出程序")
            return
        self._exit_at = now
        self._toast(tr("再按一次 B 退出"), 1.8)

    def _switch_page(self, direction):
        # 三页环形切页。全屏模式的禁用在 _handle_player 里单独做
        # (那里还要弹提示),不能在这里硬拦 —— 否则小窗模式下
        # 根本没法从播放页去设置页。
        self.page = (self.page + direction) % 3
        self.nav_sel = self.page
        # 分页游标是各页共用的字段,不带零过去会让新页停在上一页的页码上
        self.page_no = 0
        self.row_sel = min(self.row_sel, max(0, self._per_page() - 1))
        self._show_ctrl()
        if self.page == PAGE_LIBRARY:
            self._queue_thumbs()
        logger.log("切页 → %s" % PAGE_LABELS[self.page])

    def _handle_panel(self, e):
        kind = self.panel.get("kind")
        if e in ("B", "MENU"):
            self.panel = None
            return
        if kind == "guide":
            n = len(self.panel.get("sections", []))
            if e == "UP":
                self.guide_sel = max(0, self.guide_sel - 1)
            elif e == "DOWN":
                self.guide_sel = min(n - 1, self.guide_sel + 1)
            return
        items = self.panel.get("items", [])
        sel = self.panel.get("sel", 0)

        def movable(i):
            return (0 <= i < len(items) and not items[i].get("header")
                    and not items[i].get("disabled"))
        if e == "UP":
            i = sel - 1
            while i >= 0 and not movable(i):
                i -= 1
            if i >= 0:
                self.panel["sel"] = i
        elif e == "DOWN":
            i = sel + 1
            while i < len(items) and not movable(i):
                i += 1
            if i < len(items):
                self.panel["sel"] = i
        elif e == "A":
            if movable(sel):
                act = items[sel].get("act")
                self.panel = None
                if act:
                    act()

    # ---------- 设置页 ----------
    def _handle_settings(self, e):
        if self.set_level == 0:
            self._handle_set_home(e)
        elif self.set_level == 1:
            self._handle_set_rows(e)
        else:
            self._handle_set_options(e)

    def _move_index(self, e, n, per, sel_attr="set_sel"):
        """把 (page_no, sel) 当成一维索引移动。
        ⚠ 不能写 `sel = max(0, sel-1)`:sel 是页内游标,在第一行时
        永远停在 0,回不到上一页(用户报的“第二页按上没反应”)。
        """
        if n <= 0:
            return
        pages = max(1, (n + per - 1) // per)
        idx = self.page_no * per + getattr(self, sel_attr)
        if e == "UP":
            idx -= 1
        elif e == "DOWN":
            idx += 1
        idx = max(0, min(n - 1, idx))
        self.page_no = min(pages - 1, idx // per)
        setattr(self, sel_attr, idx - self.page_no * per)

    def _handle_set_home(self, e):
        groups = self._setting_groups()
        per = self._page_rows(GROUP_ROW_H)
        pages = max(1, (len(groups) + per - 1) // per)
        if e in ("UP", "DOWN"):
            self._move_index(e, len(groups), per)
        elif e == "LEFT":
            self.page_no = max(0, self.page_no - 1)
            self._clamp_sel(len(groups), per, "set_sel")
        elif e == "RIGHT":
            self.page_no = min(pages - 1, self.page_no + 1)
            self._clamp_sel(len(groups), per, "set_sel")
        elif e == "L1":
            self._switch_page(-1)
        elif e == "R1":
            self._switch_page(1)
        elif e == "A":
            idx = self._abs_sel(len(groups), per)
            if 0 <= idx < len(groups):
                if groups[idx].get("key") == "__exit_app":
                    self._ask_exit_app()
                    return
                self.set_tab = idx
                self.set_level = 1
                self.set_sel = 0
                self.page_no = 0
        elif e == "B":
            self.page = PAGE_PLAYER
            self.set_level = 0
            self.focus = "ctrl"
            logger.log("退出设置 → 播放页")

    def _current_group(self):
        groups = self._setting_groups()
        if 0 <= self.set_tab < len(groups):
            return groups[self.set_tab]
        return groups[0] if groups else {"rows": []}

    def _handle_set_rows(self, e):
        rows = self._current_group().get("rows", [])
        per = self._page_rows(SET_ROW_H)
        pages = max(1, (len(rows) + per - 1) // per)
        if e in ("UP", "DOWN"):
            self._move_index(e, len(rows), per)
        elif e == "LEFT":
            self.page_no = max(0, self.page_no - 1)
            self._clamp_sel(len(rows), per, "set_sel")
        elif e == "RIGHT":
            self.page_no = min(pages - 1, self.page_no + 1)
            self._clamp_sel(len(rows), per, "set_sel")
        elif e == "L1":
            self._switch_page(-1)
        elif e == "R1":
            self._switch_page(1)
        elif e == "B":
            self.set_level = 0
            self.page_no = 0
            self.set_sel = self.set_tab
        elif e == "A":
            idx = self._abs_sel(len(rows), per)
            if 0 <= idx < len(rows):
                self._apply_row(rows[idx])

    def _handle_set_options(self, e):
        row = self.panel_opt if self.panel_opt else None
        if row is None:
            self._leave_options()
            return
        opts = row.get("opts", [])
        per = self._page_rows(OPT_ROW_H)
        if e in ("UP", "DOWN"):
            self._move_index(e, len(opts), per, "opt_sel")
        elif e == "LEFT":
            pages = max(1, (len(opts) + per - 1) // per)
            self.page_no = max(0, self.page_no - 1)
            self._clamp_sel(len(opts), per, "opt_sel")
        elif e == "RIGHT":
            pages = max(1, (len(opts) + per - 1) // per)
            self.page_no = min(pages - 1, self.page_no + 1)
            self._clamp_sel(len(opts), per, "opt_sel")
        elif e == "L1":
            self._switch_page(-1)
        elif e == "R1":
            self._switch_page(1)
        elif e == "B":
            self._leave_options()
        elif e == "A":
            # ⚠ opt_sel 是页内游标,必须换算成全局索引再取值 ——
            #   直接传 opt_sel 会在第二页选到第一页的项(用户报的“跳到别的页”)
            idx = self._abs_sel(len(opts), per)
            if not (0 <= idx < len(opts)):
                return
            if row.get("multi"):        # 多选:就地翻转,B 才返回
                self._opt_flip(row, idx)
            else:                        # 单选:选定即返回
                self._opt_pick(row, idx)
                self._leave_options()

    def _apply_row(self, r):
        kind = r.get("kind")
        key = r.get("key")
        if kind == "toggle":
            self.settings[key] = not bool(self.settings.get(key, False))
            self._save_settings()
            self._set_changed(key)
        elif kind in ("cycle", "flags"):
            # 候选页与设置行列表共用 page_no —— 进候选页前记住外层页码/游标,
            # 返回时还原。否则在候选页翻到第 2 页选完回来,外层也停在第 2 页
            # (用户报:选完音量 100 光标落在“扳机双击切集” —— 外层第二页第一行)
            self._set_outer_page = self.page_no
            self._set_outer_sel = self.set_sel
            self.set_level = 2
            self.panel_opt = r
            per = self._page_rows(OPT_ROW_H)
            cur = self._opt_current(r)
            if cur < 0:
                cur = 0
            # 当前值是全局索引,要拆成 (页码, 页内游标) 才能正确高亮
            self.page_no = cur // per
            self.opt_sel = cur % per
        elif kind == "action":
            self._do_action(key)

    def _leave_options(self):
        """从候选页回到设置行列表:恢复进候选前记下的外层页码与游标。"""
        self.set_level = 1
        self.panel_opt = None
        self.page_no = getattr(self, "_set_outer_page", 0)
        self.set_sel = getattr(self, "_set_outer_sel", 0)

    def _set_changed(self, key):
        """设项生效(必须真的能作,不能只存个数字)。"""
        if key == "theme_idx":
            theme.apply(self.ui, int(self.settings.get("theme_idx", 0)))
        elif key == "lang_idx":
            I18n.set_lang(self.settings.get("lang_idx", 0))
        elif key == "volume":
            if self.player:
                self.player.set_volume(int(self.settings.get("volume", 70)))
        elif key in ("sub_visible", "sub_size", "sub_delay_idx", "sub_charset_idx",
                     "sub_pos"):
            self._apply_settings_to_player()
        elif key == "speed_idx":
            # 设置页改“默认倍速”必须当场生效 —— 以前 _set_changed 里没有
            # 这个分支,只存了个数字,所以看着“切换倍速没反应”。
            self._speed_idx = int(self.settings.get("speed_idx", 2))
            if self.player:
                self.player.set_speed(SPEEDS[self._speed_idx])
        elif key == "aspect":
            if self.player:
                self.player.set_aspect(self.settings.get("aspect", "keep"))
        elif key == "hwdec":
            mode = self.settings.get("hwdec", "auto")
            _hwname = tr(dict(config.HWDEC_MODES).get(mode, mode))
            cur = getattr(self.player, "hwdec_mode", None) if self.player else None
            if self.player and cur == mode:
                # 当前生效的就是这个解码方式 → 直接生效
                self.player.set_hwdec(mode)
                self._toast(tr("解码方式: %s", _hwname), 1.8)
            elif not self.player:
                self._toast(tr("解码方式: %s", _hwname), 1.8)
            else:
                # 换解码方式要重开 mpv 的 hwdec → 提示,确认后退出,下次启动生效
                self._ask_restart_for_decoder(mode)
        elif key == "keep_screen_on":
            self._apply_screen_blank()
        elif key in ("scan_idx", "view_idx"):
            if key == "scan_idx":
                self._toast(tr("重启后生效: %s", tr(SCAN_SCOPES[
                    int(self.settings.get("scan_idx", 0))])), 2.4)
        elif key == "lid_blanking":
            if not self.settings.get("lid_blanking", True):
                self._blank_off()

    def _ask_restart_for_decoder(self, mode):
        """切换解码方式要重开 mpv 的 hwdec → 弹确认框;确认后正常退出,下次启动生效。"""
        name = tr(dict(config.HWDEC_MODES).get(mode, mode))
        self.panel = {
            "kind": "tracks",
            "title": tr("切换解码方式：%s", name),
            "hint": tr("↑↓ 选择 · A 确认 · B 取消"),
            "items": [
                {"label": tr("确认退出，下次启动生效"), "act": self._quit_now},
                {"label": tr("取消"), "act": None},
            ],
            "sel": 0,
        }

    def _quit_now(self):
        """请求正常退出:run() 主循环结束 → _cleanup(释放播放器/SDL)。"""
        self._running = False

    def _ask_exit_app(self):
        """退出程序前先确认(防误触,默认停在“取消”)。"""
        self.panel = {
            "kind": "tracks",
            "title": tr("退出程序？"),
            "hint": tr("↑↓ 选择 · A 确认 · B 取消"),
            "items": [
                {"label": tr("确认退出"), "act": self._quit_now},
                {"label": tr("取消"), "act": None},
            ],
            "sel": 1,
        }

    def _ask_reset_settings(self):
        """恢复初始设置前先确认(防误触,默认停在“取消”)。"""
        self.panel = {
            "kind": "tracks",
            "title": tr("恢复初始设置？"),
            "hint": tr("↑↓ 选择 · A 确认 · B 取消"),
            "items": [
                {"label": tr("确认恢复(全部设置恢复默认)"),
                 "act": self._reset_settings},
                {"label": tr("取消"), "act": None},
            ],
            "sel": 1,
        }

    def _reset_settings(self):
        """恢复初始设置:全部设置回默认值并立即生效(不动视频/收藏/观看记录)。"""
        old = dict(self.settings)
        self.settings = dict(config.DEFAULT_SETTINGS)
        self._save_settings()
        logger.log("恢复初始设置")
        # 立即生效的部分(与 _set_changed 各分支同源; 解码方式/屏幕比例要重开程序)
        theme.apply(self.ui, int(self.settings.get("theme_idx", 0)))
        I18n.set_lang(self.settings.get("lang_idx", 0))
        self._speed_idx = int(self.settings.get("speed_idx", SPEED_DEFAULT_IDX))
        if self.player:
            try:
                self.player.set_volume(int(self.settings.get("volume", 70)))
                self._apply_settings_to_player()
            except Exception as e:
                logger.error("重置后下发播放设置失败", e)
        try:
            self._apply_screen_blank()
        except Exception as e:
            logger.error("重置后应用息屏设置失败", e)
        restart = (old.get("hwdec") != self.settings.get("hwdec")
                   or old.get("res") != self.settings.get("res"))
        self._toast(tr("已恢复初始设置，退出重进后生效") if restart
                    else tr("已恢复初始设置"), 2.2)

    def _opt_current(self, r):
        key = r.get("key")
        # 倍速以运行时值为准 —— 启动固定 1.00x 而配置里可能还残留
        # 旧版写进去的 1.5x,两边不一致会让设置页与实际播放的对不上。
        if key == "speed_idx":
            return self._speed_idx
        if r.get("multi"):
            return -1
        if key == "volume":
            # settings 里存的是用户音量(0..100),候选列表是台阶下标 ——
            # 必须换算成下标,不能把数值直接当索引用。
            try:
                v = int(self.settings.get(key, 70))
            except (TypeError, ValueError):
                v = 70
            if v in self.VOLS:
                return self.VOLS.index(v)
            # 音量键 ±5 可能得到 65/75 这类不在台阶上的值 → 取最近一档
            return min(range(len(self.VOLS)), key=lambda i: abs(self.VOLS[i] - v))
        if key == "res":
            try:
                return max(0, [c for c, _n in config.RESOLUTIONS].index(
                    self.settings.get("res", "auto")))
            except ValueError:
                return 0
        if key == "aspect":
            try:
                return ASPECTS.index(self.settings.get("aspect", "keep"))
            except ValueError:
                return 0
        if key == "hwdec":
            try:
                return [m for m, _n in config.HWDEC_MODES].index(
                    self.settings.get("hwdec", "auto"))
            except ValueError:
                return 0
        try:
            return int(self.settings.get(key, r.get("default", 0)))
        except (TypeError, ValueError):
            return 0

    def _opt_pick(self, r, idx):
        key = r.get("key")
        if key == "res":
            self.settings["res"] = config.RESOLUTIONS[idx][0]
            self._save_settings()
            self._toast(tr("重启后生效: %s", tr(config.RESOLUTIONS[idx][1])), 2.5)
            return
        if key == "hwdec":
            self.settings["hwdec"] = config.HWDEC_MODES[idx][0]
            self._save_settings()
            self._set_changed(key)
            return
        if key == "volume":
            # 候选行给的是台阶下标,写进 settings 的必须是音量数值
            # (以前存的是下标:选 100% 被存成 10 → 摘要显示 10% 几乎没声)
            if 0 <= idx < len(self.VOLS):
                self.settings[key] = int(self.VOLS[idx])
            self._save_settings()
            self._set_changed(key)
            return
        self.settings[key] = idx
        self._save_settings()
        self._set_changed(key)

    def _opt_flip(self, r, idx):
        self.settings[r["key"]] = idx
        self._save_settings()
        self._set_changed(r["key"])

    def _do_action(self, key):
        # ⚠ 设置页里的 action 行 key 带 `__` 前缀(避免与 settings 键名撞车),
        #   这里曾经按不带前缀的字符串判,导致四个动作全部点不动。
        k = key[2:] if key and key.startswith("__") else key
        if k == "rescan":
            self.library.videos = []
            self.library.by_folder = {}
            self.library._reindex()   # 路径索引与分组缓存得跟着清,
            #                          否则空列表这几帧仍拿得到旧索引
            self._toast(tr("正在扫描…"))
            self._scan_async()
        elif k == "clear_thumb":
            n = vl.clear_thumb_cache()
            self._toast(tr("已清空缩略图缓存(%d 个文件)", n), 2.2)
        elif k == "about":
            self.panel = {"kind": "about"}
        elif k == "guide":
            self.panel = {"kind": "guide", "sections": self._guide_sections(),
                          "sel": 0}
            self.guide_sel = 0
        elif k == "reset_settings":
            self._ask_reset_settings()
        elif k == "exit_app":
            self._ask_exit_app()

    # ---------- 电池 / 网络(顶栏状态栏) ----------
    def _read_battery(self):
        """顶栏电量 + 充电标志。容量 20s 取一次就够,但 status 必须单独
        按 `_BATST_TTL` 轮询 —— 两者共用一个时间戳时,插上充电器后闪电
        要等到下一次容量刷新才出来(最长 20s)。"""
        now = time.time()
        need_cap = self._bat_val is None or now - self._bat_t >= _BAT_TTL
        need_st = now - self._batst_t >= _BATST_TTL
        if not need_cap and not need_st:
            return self._bat_val
        try:
            if need_cap:
                with open(BAT_PATH) as f:
                    self._bat_val = max(0, min(100, int(f.read().strip())))
                self._bat_t = now
            if need_st:
                self._bat_chg = self._read_charging()
                self._batst_t = now
        except Exception:
            # 容量节点读不到:推后时间戳,别每帧重试(保留上一次的值)
            self._bat_t = now
        return self._bat_val

    @staticmethod
    def _read_charging():
        """是否在充电。以 ac/online / usb/online 为准(即插即变):
        任一为 1 → 充电;两个 online 节点能读到且都为 0 → 未充电。
        ⚠ online 能读到时**不能再回退 battery/status** —— 满电拔充电器
        后 rk817 的 status 会滞留 "Full" 一段时间,回退会把拔了电误报
        成还在充电(用户反馈“一直显示充电中”)。只有 online 节点都
        缺失/读不到时,才回退 status。同样不能写 `"chargin" in st`
        (Discharging 含 chargin,设备实测误报)。"""
        online_seen = False
        for node in (AC_ONLINE, USB_ONLINE):
            try:
                with open(node) as f:
                    v = f.read().strip()
            except OSError:
                continue
            online_seen = True
            if v == "1":
                return True
        if online_seen:
            return False
        # 没有 online 节点才回退 status
        try:
            with open(BAT_STATUS) as f:
                st = f.read().strip().lower()
            return st in ("charging", "full")
        except OSError:
            return False

    def _read_net(self):
        now = time.time()
        if now - self._net_t < _NET_TTL:
            return self._net_on
        self._net_t = now
        try:
            # 默认路由(destination=00000000)最靠谱:只看 wlan0 operstate
            # 会把“接了 SSID 但没分到 IP”误报成已连。
            with open(NET_ROUTE_TABLE) as f:
                for line in f.readlines()[1:]:
                    cols = line.split()
                    if len(cols) >= 2 and cols[1] == "00000000":
                        self._net_on = True
                        return True
        except Exception:
            pass
        self._net_on = False
        return False

    # ---------- 休眠 / 盒盖 / 背光 ----------
    def _apply_screen_blank(self):
        """“播放时不休眠”开关:setterm 控息屏 + 上/下两道待机闸门。"""
        on = bool(self.settings.get("keep_screen_on", True))
        if not on:
            self._blank_off()
        args = "-blank 0 -powerdown 0" if on else "-blank 10 -powerdown 20"
        try:
            import subprocess
            subprocess.Popen("setterm %s > /dev/tty0 2>/dev/null" % args,
                             shell=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except Exception:
            pass
        self._apply_sleep_block(on)

    def _apply_sleep_block(self, block):
        """两道闸门:固件闩锁 /tmp/.power_key(pwr_new.sh 的 sleep_down 开头
        就查它),再加 systemd-inhibit 拦 logind。关闭时必须真删,否则合盖不待机。"""
        old = getattr(self, "_inhibit", None)
        if block:
            self._pwr_take()
            if old is not None and old.poll() is None:
                return True
            import subprocess
            try:
                self._inhibit = subprocess.Popen(
                    ["systemd-inhibit", "--what=idle:sleep",
                     "--who=%s" % config.APP_NAME, "--why=正在播放",
                     "--mode=block", "sleep", "infinity"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                logger.log("已申请 idle:sleep 抑制锁")
                return True
            except Exception as e:
                self._inhibit = None
                logger.log("systemd-inhibit 不可用:%r(仅靠闩锁与 setterm)" % e)
                return False
        self._pwr_drop()
        if old is not None:
            try:
                old.terminate()
                for _ in range(10):
                    if old.poll() is not None:
                        break
                    time.sleep(0.05)
                if old.poll() is None:
                    old.kill()
            except Exception:
                pass
            self._inhibit = None
            logger.log("已释放抑制锁")
        return False

    def _pwr_take(self):
        """上闩锁。内容写成自己的 pid,这样能接管上个被 kill 实例留下的陈旧锁。"""
        want = str(os.getpid())
        cur = None
        try:
            with open(PWR_LOCK) as f:
                cur = f.read().strip()
        except OSError:
            pass
        if cur == want:
            return False
        try:
            with open(PWR_LOCK, "w") as f:
                f.write(want)
            logger.log("已上休眠闩锁 %s%s" % (
                PWR_LOCK, "(接管陈旧锁 pid=%s)" % cur if cur else ""))
            return True
        except OSError as e:
            logger.log("写 %s 失败:%r" % (PWR_LOCK, e))
            return False

    def _pwr_drop(self):
        try:
            os.remove(PWR_LOCK)
            logger.log("已释放闩锁,合盖可待机")
        except OSError:
            pass

    @staticmethod
    def _hall_closed():
        """霍尔节点:0=合盖,1=开盖。读不到返回 None,不能当合盖。"""
        try:
            with open(HALL_NODE) as f:
                v = f.read().strip()
        except OSError:
            return None
        return v == "0" if v in ("0", "1") else None

    def _read_bl(self):
        if not BL_NODE:
            return None
        try:
            with open(BL_NODE) as f:
                return int(f.read().strip())
        except Exception:
            return None

    def _write_bl(self, v):
        if not BL_NODE:
            return False
        try:
            with open(BL_NODE, "w") as f:
                f.write(str(int(v)))
            return True
        except Exception as e:
            logger.error("写背光 %s=%s 失败" % (BL_NODE, v), e)
            return False

    def _disp_call(self, num, level=0):
        """给 /dev/disp 发亮度 ioctl。缓冲区给足 64 个 unsigned long,
        给小了会越界读;ctypes 必须声明 argtypes,否则 64 位指针被截成 EFAULT。"""
        if not DISP_DEV:
            return False, None
        try:
            import ctypes
            fd = os.open(DISP_DEV, os.O_RDWR)
            try:
                libc = ctypes.CDLL("libc.so.6", use_errno=True)
                libc.ioctl.restype = ctypes.c_int
                libc.ioctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p]
                buf = (ctypes.c_ulong * 64)()
                buf[0], buf[1] = 0, level
                rc = libc.ioctl(fd, num, ctypes.addressof(buf))
                return rc >= 0, rc
            finally:
                os.close(fd)
        except Exception as e:
            logger.error("disp ioctl 0x%x 失败" % num, e)
            return False, None

    def _disp_get_level(self):
        ok, rc = self._disp_call(DISP_IOC_GET_LEVEL)
        return rc if ok else None

    def _disp_set_level(self, level):
        ok, _rc = self._disp_call(DISP_IOC_SET_LEVEL, int(level))
        return ok

    def _disp_restore_to(self, target):
        """SET 与 GET 不同标度(SET 255 ↔ GET 200),不能直接写回 ——
        用二分搜索把 GET 逼到 ±DISP_TOLERANCE。"""
        lo, hi = 0, DISP_LEVEL_MAX
        for _ in range(8):
            mid = (lo + hi) // 2
            if not self._disp_set_level(mid):
                return False
            cur = self._disp_get_level()
            if cur is None:
                return False
            if abs(cur - target) <= DISP_TOLERANCE:
                return True
            if cur < target:
                lo = mid + 1
            else:
                hi = mid - 1
            if lo > hi:
                break
        return True

    def _blank_on(self):
        """只切背光,不碰闩锁也不碰 pwr_new.sh —— 系统继续跑,声音不中断。"""
        if self._bl_off:
            return
        if BL_KIND == "disp":
            lvl = self._disp_get_level()
            if lvl is None:
                if not self._pwr_warned:
                    self._pwr_warned = True
                    logger.log("%s 读不到背光档位,合盖熄屏不生效" % DISP_DEV)
                return
            if not self._disp_set_level(0):
                return
            self._bl_off = True
            self._bl_saved = lvl
            try:
                with open(BL_SAVED, "w") as f:
                    f.write("disp:%d" % lvl)
            except OSError:
                pass
            logger.log("合盖 → 背光档位 %d 压到 0" % lvl)
            return
        cur = self._read_bl()
        if cur is None:
            if not self._pwr_warned:
                self._pwr_warned = True
                logger.log("读不到背光节点(%s),合盖熄屏不生效" % (BL_NODE or "无"))
            return
        if cur <= 0:
            return          # 已经是黑的:别把 0 当成用户亮度存下来
        if not self._write_bl(0):
            return
        self._bl_off = True
        self._bl_saved = cur
        try:
            with open(BL_SAVED, "w") as f:
                f.write(str(cur))
        except OSError:
            pass
        logger.log("合盖 → 关背光(原亮度 %d)" % cur)

    def _blank_off(self):
        if not self._bl_off:
            return
        self._bl_off = False
        v = self._bl_saved
        self._bl_saved = None
        if BL_KIND == "disp":
            if v is not None and self._disp_restore_to(v):
                logger.log("开盖 → 背光档位还原到 %d" % v)
        elif v:
            self._write_bl(v)
            logger.log("开盖 → 背光恢复 %d" % v)
        try:
            os.remove(BL_SAVED)
        except OSError:
            pass

    def _recover_backlight(self):
        """上个实例可能死在熄屏态,启动时先救回来。"""
        try:
            with open(BL_SAVED) as f:
                tag = f.read().strip()
        except OSError:
            return
        try:
            os.remove(BL_SAVED)
        except OSError:
            pass
        if not tag:
            return
        if tag.startswith("disp:"):
            if BL_KIND != "disp":
                return
            try:
                want = int(tag.split(":", 1)[1])
            except ValueError:
                return
            if self._disp_restore_to(want):
                logger.log("恢复上个实例遗留的背光档位 %d" % want)
            return
        try:
            v = int(tag)
        except ValueError:
            return
        if v and self._read_bl() == 0:
            self._write_bl(v)
            logger.log("恢复上个实例遗留的背光 %d" % v)

    def _watch_lid_backlight(self, now):
        """边沿触发 + 稳定 LID_HOLD 秒才动手,避免翻盖抖动闪黑。"""
        if not self.settings.get("lid_blanking", True):
            self._blank_off()
            self._lid_seen = None
            self._lid_t = 0.0
            return
        closed = self._hall_closed()
        if closed is None:
            return
        if closed != self._lid_seen:
            self._lid_seen = closed
            self._lid_t = now
            return
        if now - self._lid_t < LID_HOLD:
            return
        if closed:
            self._blank_on()
        else:
            self._blank_off()

    def _watch_power(self, now):
        if self.settings.get("keep_screen_on", True):
            if now - self._pwr_chk >= 1.0:
                self._pwr_chk = now
                if not os.path.exists(PWR_LOCK):
                    self._pwr_take()
                self._watch_lid_backlight(now)
            self._lid_prev = None
            self._lid_down = 0.0
            return
        closed = self._hall_closed()
        if closed is None:
            if not self._pwr_warned:
                self._pwr_warned = True
                logger.log("读不到 %s,本机不做合盖待机" % HALL_NODE)
            return
        if self._lid_prev is None:
            self._lid_prev = closed
            return
        if closed and not self._lid_prev:
            self._lid_down = now
        elif not closed:
            self._lid_down = 0.0
        self._lid_prev = closed
        if self._lid_down and now - self._lid_down >= LID_HOLD:
            self._lid_down = 0.0
            self._request_standby()
            self._lid_prev = self._hall_closed()

    def _request_standby(self):
        """走厂商待机路径,不直接写 /sys/power/state。本调用会阻塞到唤醒。"""
        if not os.path.exists(PWR_SCRIPT):
            if not self._pwr_warned:
                self._pwr_warned = True
                logger.log("本机没有厂商待机脚本(%s),合盖待机交给 keymon,"
                           "本程序只管熄背光" % (PWR_SCRIPT or "无"))
            return
        playing = bool(self._loaded and self._playing)
        logger.log("合盖 → 请求待机(待机前播放中=%d)" % int(playing))
        try:
            self._save_pos()
            self._save_state()
        except Exception:
            pass
        try:
            if self.player and self.player.alive():
                self.player.set_pause(True)
                time.sleep(0.05)
        except Exception as e:
            logger.error("待机前暂停失败", e)
        t0 = time.time()
        try:
            import subprocess
            subprocess.call(["bash", PWR_SCRIPT, "auto"])
        except Exception as e:
            logger.error("调用 %s auto 失败" % PWR_SCRIPT, e)
        self._after_standby(time.time() - t0, playing)

    # 唤醒后要整体后移的墙钟字段,否则看门狗会把“睡了半小时”当成播放停滞
    _SHIFT_T = ("_loaded_at", "_stall_since", "_kick_at", "_state_t",
                "_ctrl_until", "_exit_at", "status_until", "_fps_t",
                "_last_tick", "_seek_at", "_path_t", "_path_due")

    def _after_standby(self, slept, playing):
        logger.log("已唤醒(睡了 %.0fs)" % slept)
        for attr in self._SHIFT_T:
            v = getattr(self, attr, None)
            if isinstance(v, (int, float)) and v:
                setattr(self, attr, v + slept)
        self._stall_stage = 0
        self._stall_pos = -1.0
        # 唤醒后必须先重建 SDL 渲染上下文 —— suspend 期间帧缓冲/纹理
        # 被驱动重置,继续用旧 renderer 会花屏,且每帧报错累加就会
        # 触发“连续渲染失败,主动退出”(用户报的两项)。
        try:
            if self.ui.recreate_renderer():
                logger.log("唤醒:已重建渲染器")
        except Exception as e:
            logger.error("唤醒后重建渲染器失败", e)
        self._draw_err = 0
        self._last_frame = None
        self._last_frame_sz = None
        cur = self.video
        if not (self._loaded and cur):
            return
        # 唤醒后光解除暂停救不了出声:AO 随 suspend 死过一次,必须原位重载。
        if self.player is not None and not self.player.alive():
            logger.log("唤醒:libmpv 实例已不在 → 重建")
            try:
                self.player.kill()
            except Exception:
                pass
            ok, info = self.player.start(audio=True)
            if not ok:
                logger.error("重建 libmpv 失败: %s" % info)
                return
        # 重建出来的 mpv 不记得我们的 0 档静音(而通路还由我们开着)→ 补回去
        self._apply_zero_mute()
        pos = self._f_pos or 0.0
        self._resume_pos = pos
        self._resume_path = cur.path
        self._play_current(play=playing)
        if playing:
            logger.log("唤醒续播:%s @ %.1fs" % (cur.name, pos))
        else:
            self._toast(tr("已从上次位置继续"), 2)

    def _cleanup(self):
        logger.log("清理退出 stats=%s" % logger.stats())
        try:
            self._save_pos()
            self._save_state()
        except Exception:
            pass
        self._blank_off()
        self._apply_sleep_block(False)
        if self.player:
            try:
                self.player.kill()
            except Exception as e:
                logger.error("关闭 libmpv 失败", e)
        if self.input:
            self.input.stop()
        try:
            self.ui.quit()
        except Exception:
            pass

    # ===================== 渲染 =====================
    def render(self):
        self.ui.begin_frame()
        if getattr(self, "screen", None) == "splash":
            self.render_splash()
            self._render_toast()
            self.ui.end_frame()
            return
        # 全屏弹层打开时不画导航栏,否则弹层页脚会跟它撞在一起
        # (不用“画完再盖”:金属主题背景是渐变,盖一块纯色会露接缝)
        self._want_nav = not self.panel
        if self.page == PAGE_LIBRARY:
            self.render_library()
            self._maybe_nav()
        elif self.page == PAGE_SETTINGS:
            self.render_settings()
            self._maybe_nav()
        else:
            # 播放页自己决定要不要导航栏:有画面时沉浸观影,不画
            self.render_player()
        if self.panel:
            kind = self.panel.get("kind")
            if kind == "guide":
                self._render_guide(self.panel)
            elif kind == "tracks":
                self._render_list_panel(self.panel)
            else:
                self._render_panel(self.panel)
        self._render_toast()
        self.ui.end_frame()

    def _maybe_nav(self):
        if getattr(self, "_want_nav", True):
            self._render_nav()

    def _render_toast(self):
        """临时提示:居中置顶 + 半透底(与 mu_music 同款式)。"""
        if self.status_msg and time.time() < self.status_until:
            ui = self.ui
            w = ui.screen_width
            tw = ui.measure(self.status_msg, 18) + 48
            x0 = max(6, (w - tw) // 2)
            y0, y1 = 6, 42
            ui.overlay_r([x0, y0, x0 + tw, y1], 18, "#0e1016", 0.62)
            ui.rect_r([x0, y0, x0 + tw, y1], 18,
                      outline=ui.tint(ui.highlight, 0.55), width=2)
            ui.text_centered(x0 + tw // 2, y0 + 18, self.status_msg,
                             size=18, color="#ffffff")

    def _topbar(self, title, right="", back=False, icons=()):
        ui = self.ui
        w = ui.screen_width
        title, right = tr(title), tr(right)
        y = self._hint_off() + TOPBAR_H // 2 + 2
        x = 14
        if back:
            ui.icon_aa(x + 8, y, "back", ui.highlight, r=11)
            x += 28
        ui.text((x, y), ui.clip(title, 24, w - x - 150), size=24, color=ui.fg,
                anchor="lm")
        rx = w - 14
        for kind in icons:
            ui.icon_aa(rx - 10, y, kind, ui.text_sub, r=10)
            rx -= 34
        if right:
            ui.text((rx, y), right, size=17, color=ui.text_sub, anchor="rm")
        ui.line((0, self._hint_off() + TOPBAR_H + 2),
                (w, self._hint_off() + TOPBAR_H + 2), ui.tint(ui.fg, 0.10), width=1)

    def _render_top_strip(self):
        """顶部那一行的统一入口:优先按键提示,否则自动画状态栏。"""
        if self.settings.get("hints", False):
            self._render_hints()
            return
        self._render_status_bar()

    def _render_status_bar(self):
        """左上时间,右上网络柱+百分比+电池。弹层时不画。"""
        if self.panel:
            return
        ui = self.ui
        w = ui.screen_width
        col = ui.tint(ui.fg, 0.75)
        cy = HINT_H // 2 + 1
        ui.text((14, cy), time.strftime("%H:%M"), size=18, color=col, anchor="lm")
        rx = w - 14
        pct = self._read_battery()
        bw, bh = 28, 15
        bx = rx - bw
        by = cy - bh // 2
        ui.rect_r([bx, by, bx + bw, by + bh], 3, outline=col, width=2)
        ui.rect([bx + bw + 2, cy - 3, bx + bw + 5, cy + 3], fill=col)
        if pct is not None:
            inner_w = bw - 6
            fill_w = max(2, int(inner_w * pct / 100))
            if self._bat_chg:
                fill_col = ui.accent
            elif pct <= 15:
                fill_col = "#e57373"
            else:
                fill_col = col
            ui.rect([bx + 3, by + 3, bx + 3 + fill_w, by + bh - 3], fill=fill_col)
            if self._bat_chg:
                # 充电必须有形状上的区别 —— 只改填充色在多数主题下
                # 看不出来。画个闪电(通用“正在充电”符号)。
                mx = bx + bw // 2
                bolt = [(mx + 3, cy - 6), (mx - 2, cy + 1), (mx + 0, cy + 1),
                        (mx - 3, cy + 6), (mx + 2, cy - 1), (mx + 0, cy - 1)]
                for _i in range(len(bolt) - 1):
                    ui.line(bolt[_i], bolt[_i + 1], "#FFFFFF", width=2)
            lbl = "%d%%" % pct
            lw = ui.measure(lbl, 17)
            ui.text((bx - 7, cy), lbl, size=17, color=col, anchor="rm")
            rx = bx - 7 - lw - 12
        else:
            rx = bx - 12
        net = self._read_net()
        n, bar_w, gap = 5, 4, 3
        step = bar_w + gap
        total_w = n * step - gap
        left = rx - total_w
        max_h = bh + 3
        base = by + bh
        for i in range(n):
            hh = max(3, int(round(max_h * (i + 1) / float(n))))
            bxx = left + i * step
            c = col if net else ui.tint(ui.fg, 0.22)
            ui.rect([bxx, base - hh, bxx + bar_w, base], fill=c)

    def _render_hints(self):
        if not self.settings.get("hints", False):
            return
        if self.panel:
            return
        if self.status_msg and time.time() < self.status_until:
            return
        # help_bar 的键帽是以 y 为中心画的(y-11 ~ y+11),
        # 传小于 12 的值会让框顶到负坐标、被屏幕切掉一截。
        self._hint_bar(17)

    def _hint_bar(self, y):
        ui = self.ui
        trig = tr("双击切集") if self.settings.get("trig_double", True) else tr("切集")
        if self.page == PAGE_PLAYER and self._fullscreen:
            if self._playing is False:
                items = [("←→", "选择"), ("↑", "进度条"), ("A", "执行"),
                         ("Y", "继续播放"), ("B", "回小窗")]
            else:
                items = [("A", "暂停"), ("Y", "控件"), ("←→", "±10s"), ("↑↓", "亮度"),
                         ("L2/R2", trig), ("B", "出小窗")]
        elif self.page == PAGE_PLAYER:
            items = [("←→↑↓", "选元素"), ("A", "执行"), ("Y", "暂停"),
                     ("L2/R2", trig), ("L1/R1", "切页"), ("B", "回视频库")]
        elif self.page == PAGE_LIBRARY and self.level == LEVEL_ROOT:
            items = [("↑↓", "选择"), ("A", "进入"), ("L1/R1", "切页"), ("B×2", "退出")]
        elif self.page == PAGE_LIBRARY:
            items = [("↑↓", "选择"), ("A", "播放"), ("B", "返回"),
                     ("L1/R1", "切页"), ("X", "收藏"), ("Y", "视图")]
        elif self.page == PAGE_SETTINGS and self.set_level == 0:
            items = [("↑↓", "选分组"), ("A", "进入"), ("←→", "翻页"), ("B", "退出设置")]
        elif self.page == PAGE_SETTINGS and self.set_level == 1:
            items = [("↑↓", "选项"), ("A", "修改"), ("←→", "翻页"), ("B", "回分组")]
        elif self.page == PAGE_SETTINGS:
            items = [("↑↓", "选项"), ("A", "确定"), ("B", "返回")]
        else:
            items = [("↑↓", "选择"), ("A", "确认"), ("B", "返回")]

        def _w(its):
            t = 0
            for btn, label in its:
                t += max(24, ui.measure(btn, 15) + 12) + ui.measure(label, 15) + 24
            return t
        while len(items) > 3 and _w(items) > ui.screen_width - 20:
            items.pop()
        ui.help_bar([(k, tr(v)) for k, v in items], y=y)

    def _render_nav(self):
        """底部三图标导航栏。"""
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        top = h - NAV_H
        ui.rect([0, top, w, h], fill=ui.bg)
        ui.line((0, top), (w, top), ui.tint(ui.fg, 0.10), width=1)
        step = w / 3.0
        for i in range(3):
            cx = int(step * (i + 0.5))
            cy = top + NAV_H // 2
            sel = (i == self.page)
            focused = (self.focus == "nav" and i == self.nav_sel)
            label = tr(PAGE_LABELS[i])
            ir, gap = 11, 11
            tw = ui.measure(label, 16)
            gw = ir * 2 + gap + tw
            x0 = cx - gw // 2
            pad = 16
            if sel or focused:
                pw = gw + pad * 2
                ph = 20
                ui.rect_r([cx - pw // 2, cy - ph, cx + pw // 2, cy + ph], ph,
                          fill=ui.tint(ui.highlight, 0.12) if sel else None)
                if focused:
                    ui.rect_r([cx - pw // 2, cy - ph, cx + pw // 2, cy + ph], ph,
                              outline=ui.accent, width=2)
            col = ui.highlight if sel else ui.tint(ui.fg, 0.55)
            ui.icon_aa(x0 + ir, cy, PAGE_ICONS[i], col, r=ir)
            ui.text((x0 + ir * 2 + gap, cy), label, size=16, color=col, anchor="lm")
        self._render_top_strip()

    # ---------- 视频库 ----------
    def render_library(self):
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        if self.level == LEVEL_ROOT:
            self._render_lib_root(w, h)
        else:
            self._render_lib_folder(w, h)

    def _render_lib_root(self, w, h):
        ui = self.ui
        groups = self._groups()
        n = self.library.count()
        right = tr("共 %d 个视频", n) if n else ""
        self._topbar("视频库", right, icons=("refresh",) if self.library.scanning else ())
        # 获取缩略图进度:只在视频库最外层顶部中间显示(字体同右侧那个),
        # X=全库已有缩略图数 / Y=全库视频数;后台任务完/全部有图就消失。
        if (n and self.settings.get("thumb", True)
                and (self._thumb_busy > 0 or self._thumb_queue)):
            have = sum(1 for v in self.library.videos
                       if vl.has_thumb(v, THUMB_GEN_W, THUMB_GEN_H))
            if have < n:
                ui.text_centered(w // 2, self._hint_off() + TOPBAR_H // 2 + 2,
                                 tr("获取缩略图 %d/%d", have, n),
                                 size=17, color=ui.text_sub)
        top = self._chrome_top() + 6
        bottom = h - NAV_H - 10
        per = self._page_rows(GROUP_ROW_H)
        pages = max(1, (len(groups) + per - 1) // per)
        if self.page_no >= pages:          # 越界兜底:宁可翻回上一页不能白屏
            self.page_no = pages - 1
            self.row_sel = 0
        rows = self._visible(groups, per)
        y = top + 4
        for i, g in rows:
            self._group_card(14, y, w - 28, g, i == self.row_sel)
            y += GROUP_ROW_H + SET_GAP
        if not groups:
            self._empty_hint(top, bottom)
        self._page_mark(len(groups), self.row_sel, self.page_no, top, bottom)

    def _visible(self, rows, per):
        """返回 (页内序号, 条目) 列表。
        ⚠ 序号必须是**页内**的:row_sel / set_sel / opt_sel 都按页内保存,
        渲染时拿 `i == sel` 比高亮。之前用 start=lo 返回全局序号,
        导致第二页起高亮全部错位、看起来“选中了但按 A 没反应”。
        需要全局索引时用 `self.page_no * per + sel`。"""
        lo = self.page_no * per
        return list(enumerate(rows[lo:lo + per]))

    def _abs_sel(self, n, per):
        """页内游标 → 全局索引(越界时自动钳回本页最后一行)。"""
        lo = self.page_no * per
        cnt = max(1, min(per, n - lo))
        return lo + max(0, min(self._page_sel(), cnt - 1))

    def _page_sel(self):
        """当前层级正在用的页内游标。"""
        if self.page == PAGE_SETTINGS:
            return self.opt_sel if self.set_level == 2 else self.set_sel
        return self.row_sel

    def _clamp_sel(self, n, per, sel_attr):
        """翻页/切列表后把页内游标钳到本页实际行数内。
        不钳的话从满页翻到只剩 1 行的尾页,游标还停在 4,
        算出的全局 idx 越界 → A 键静默失效(用户报的“第二页点不了”)。"""
        lo = self.page_no * per
        cnt = max(1, min(per, n - lo))
        cur = getattr(self, sel_attr)
        setattr(self, sel_attr, max(0, min(cur, cnt - 1)))

    def _group_icon(self, key):
        if key == "__fav__":
            return "heart"
        if key == "__recent__":
            return "recent"
        if key == "__all__":
            return "list"
        return "folder_video"

    def _group_card(self, x, y, w, g, selected):
        ui = self.ui
        h = GROUP_ROW_H
        name = tr(g["name"])
        if selected:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.tint(ui.accent, 0.20))
            ui.rect_r([x, y, x + w, y + h], 10, outline=ui.accent, width=2)
        else:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.panel)
        cy = y + h // 2
        ui.icon_aa(x + 26, cy, self._group_icon(g["key"]),
                   ui.highlight if selected else ui.text_sub, r=13)
        ui.text((x + 50, cy), ui.clip(name, 21, w - 130), size=21,
                color=ui.fg, anchor="lm")
        sub = g.get("sub")
        if sub:
            ui.text((x + 50, cy + 17), ui.clip(tr(sub), 13, w - 130), size=13,
                    color=ui.text_sub, anchor="lm")
        ui.text((x + w - 14, cy), "%d" % g["n"], size=19,
                color=ui.fg if selected else ui.text_sub, anchor="rm")

    def _render_lib_folder(self, w, h):
        ui = self.ui
        rows = self._rows()
        gname = self._group_title()
        self._topbar(gname, tr("%d 个视频", len(rows)) if rows else "", back=True)
        top = self._chrome_top() + 4
        bottom = h - NAV_H - 10
        if rows:
            per = self._per_page()
            if self.page_no >= max(1, (len(rows) + per - 1) // per):
                self.page_no = 0
                self.row_sel = 0
        if self._is_grid() and self.settings.get("thumb", True):
            self._render_lib_grid(w, rows, top, bottom)
        else:
            self._render_lib_list(w, rows, top, bottom)
        if not rows:
            self._empty_hint(top, bottom, tr("没有可播放的视频"))
        self._page_mark(len(rows), self.row_sel, self.page_no, top, bottom)

    def _thumb_img(self, v):
        if not self.settings.get("thumb", True):
            return None
        return vl.load_thumb(v, THUMB_GEN_W, THUMB_GEN_H)

    def _request_thumb(self, v):
        """小窗没画面可显示时,把当前视频插到缩略图队列最前面(优先)。"""
        if (not self.settings.get("thumb", True) or config.OFFSCREEN
                or v is None or not getattr(v, "path", None)):
            return
        q = getattr(self, "_thumb_queue", None)
        if q is None:
            self._thumb_queue = [v.path]
        else:
            if v.path in q:
                q.remove(v.path)
            q.insert(0, v.path)     # 当前要显示的封面优先,别排到队尾干等

    def _render_lib_grid(self, w, rows, top, bottom):
        """宫格视图:大图在上,名字在下。这是视频播放器该有的样子。"""
        ui = self.ui
        cols, gap, cw, ch = self._grid_dims(w)
        per = self._per_page()
        visible = self._visible(rows, per)
        if not visible:
            return
        cell_h = ch + 26
        y = top + 2
        run = []
        for i, v in visible:
            run.append((i, v))
            if len(run) == cols:
                for k, (i2, v2) in enumerate(run):
                    x = gap + k * (cw + gap)
                    self._grid_cell(x, y, cw, ch, v2, i2 == self.row_sel,
                                    self.video and v2.path == self.video.path)
                y += cell_h + gap
                run = []
        for k, (i2, v2) in enumerate(run):          # 不满一行收尾
            x = gap + k * (cw + gap)
            self._grid_cell(x, y, cw, ch, v2, i2 == self.row_sel,
                            self.video and v2.path == self.video.path)

    def _grid_cell(self, x, y, cw, ch, v, selected, playing):
        ui = self.ui
        ty0 = y
        ty1 = y + ch
        img = self._thumb_img(v)
        if img is not None:
            ui.fit_frame(img, [x, ty0, x + cw, ty1], rounded=8)
        else:
            ui.rect_r([x, ty0, x + cw, ty1], 8, fill=ui.tint(ui.fg, 0.10))
            ui.icon_aa(x + cw // 2, ty0 + ch // 2, "film",
                       ui.tint(ui.fg, 0.30), r=int(ch * 0.22))
        if selected:
            ui.rect_r([x - 3, ty0 - 3, x + cw + 3, ty1 + 3], 10,
                      outline=ui.accent, width=3)
        if playing:
            ui.circle_aa(x + cw // 2, ty0 + ch // 2, int(ch * 0.22),
                         fill=ui.tint("#000000", 0.55))
            ui.icon_aa(x + cw // 2, ty0 + ch // 2, "play", "#ffffff",
                       r=int(ch * 0.12))
        # 角标:收藏右上,时长右下,续播进度沿图底整条
        if self.library.is_fav(v.path):
            ui.circle_aa(x + cw - 14, ty0 + 14, 12, fill="#1b1f27")
            ui.icon_aa(x + cw - 14, ty0 + 14, "heart", "#ff6b6b", r=7)
        dur = v.dur_text()
        dw = ui.measure(dur, 13) + 12
        ui.rect_r([x + cw - dw - 6, ty1 - 22, x + cw - 6, ty1 - 5], 4,
                  fill="#12151b")
        ui.text_centered(x + cw - 6 - dw // 2, ty1 - 13, dur, size=13,
                         color="#e6e9ef")
        rp = self.library.resume_of(v.path)
        if rp > 5 and v.dur > 0:
            frac = max(0.0, min(1.0, rp / v.dur))
            ui.rect_r([x, ty1 - 4, x + cw, ty1], 2, fill="#2a2f3a")
            ui.rect_r([x, ty1 - 4, x + int(cw * frac), ty1], 2, fill=ui.accent)
        # 下方一行名字
        ui.text((x + 2, ty1 + 15), ui.clip(v.name, 16, cw - 4), size=16,
                color=ui.fg if selected else ui.text_sub, anchor="lm")

    def _render_lib_list(self, w, rows, top, bottom):
        ui = self.ui
        per = self._per_page()
        y = top
        for i, v in self._visible(rows, per):
            self._video_row(14, y, w - 28, VIDEO_ROW_H, i, v,
                            i == self.row_sel, self.video and v.path == self.video.path)
            y += VIDEO_ROW_H + 4

    def _group_title(self):
        if self.cur_group in ("__all__", "__fav__", "__recent__"):
            return {"__all__": "全部视频", "__fav__": "我的收藏",
                    "__recent__": "最近播放"}[self.cur_group]
        return os.path.basename(self.cur_group.rstrip(os.sep)) or self.cur_group

    def _video_row(self, x, y, w, hh, i, v, selected, playing):
        ui = self.ui
        if selected:
            ui.rect_r([x, y, x + w, y + hh], 9, fill=ui.tint(ui.accent, 0.20))
            ui.rect_r([x, y, x + w, y + hh], 9, outline=ui.accent, width=2)
        else:
            ui.rect_r([x, y, x + w, y + hh], 9, fill=ui.panel)
        # 缩略图区:未生成时先画一个胶片占位,不要留白
        tx0, ty0, tx1, ty1 = x + 8, y + 7, x + 8 + THUMB_W, y + 7 + THUMB_H
        img = self._thumb_img(v)
        if img is not None:
            ui.fit_frame(img, [tx0, ty0, tx1, ty1], rounded=5)
        else:
            ui.rect_r([tx0, ty0, tx1, ty1], 5, fill=ui.tint(ui.fg, 0.10))
            ui.icon_aa((tx0 + tx1) // 2, (ty0 + ty1) // 2, "film",
                       ui.tint(ui.fg, 0.30), r=13)
        if playing:
            ui.circle_aa(tx0 + THUMB_W - 12, ty1 - 11, 10, fill=ui.accent)
            ui.icon_aa(tx0 + THUMB_W - 12, ty1 - 11, "play", "#ffffff", r=5)
        lx = tx1 + 14
        cy = y + hh // 2
        ui.text((lx, cy - 10), ui.clip(v.name, 21, w - THUMB_W - 90), size=21,
                color=ui.fg, anchor="lm")
        meta = " · ".join([p for p in (v.ext.lstrip(".").upper(), v.size_text(),
                                       v.dur_text()) if p])
        ui.text((lx, cy + 13), ui.clip(meta, 14, w - THUMB_W - 120), size=14,
                color=ui.text_sub, anchor="lm")
        rx = x + w - 12
        if self.library.is_fav(v.path):
            ui.icon_aa(rx, cy, "heart", ui.heart, r=9)
            rx -= 26
        if self.library.resume_of(v.path) > 5:
            ui.icon_aa(rx, cy, "recent", ui.tint(ui.fg, 0.55), r=9)

    def _empty_hint(self, top, bottom, msg=None):
        ui = self.ui
        cy = (top + bottom) // 2
        ui.icon_aa(ui.screen_width // 2, cy - 34, "film", ui.tint(ui.fg, 0.25), r=26)
        ui.text_centered(ui.screen_width // 2, cy + 8,
                         msg or tr("把视频放进卡上的 Video 目录后重新扫描"),
                         size=18, color=ui.text_sub, max_width=ui.screen_width - 60)

    def _page_mark(self, n, sel, page, top, h):
        """右侧分页指示。"""
        ui = self.ui
        per = self._per_page() if self.level == LEVEL_FOLDER else \
            self._page_rows(GROUP_ROW_H)
        pages = max(1, (n + per - 1) // per)
        if pages <= 1:
            return
        x = ui.screen_width - 8
        dot = 5
        total = pages * (dot + 4) - 4
        y0 = top + max(0, (h - top - total) // 2)
        for i in range(pages):
            c = ui.accent if i == page else ui.tint(ui.fg, 0.22)
            ui.circle(x, y0 + i * (dot + 4), dot // 2 + 1, fill=c)

    # ---------- 播放页 ----------
    def _ctrl_shown(self):
        return time.time() < self._ctrl_until

    def render_player(self):
        """三态:无影片=空提示,全屏=沉浸观影,小窗=画中画+参数+控件。
        启动恢复了上次影片(未起播)也走小窗布局:画面框用缩略图顶住
        (以前落空态页,整屏近黑一片,用户当黑屏)。"""
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        if self.video is None and self._frame_stub is None:
            self._render_player_empty(w, h)
            self._maybe_nav()
            self._render_top_strip()
            return
        if self._fullscreen and self._loaded:
            self._render_fullscreen(w, h)
        else:
            self._render_windowed(w, h)

    def _grab_frame(self, fw, fh):
        """按目标尺寸取帧。小窗模式传小窗尺寸,解码后缩放开销更小。"""
        # 暂停时画面本来就是静止的,直接复用上一帧 —— 不再每帧去请
        # 求渲染(双重保险:即便 render 不阻塞了,重复渲染也是白烧 CPU)。
        if (not self._playing and self._last_frame is not None
                and self._last_frame_sz == (fw, fh)):
            return self._last_frame
        frame = None
        if self.player and self._loaded and not config.OFFSCREEN:
            try:
                frame = self.player.render_frame(fw, fh)
            except Exception as e:
                logger.error("取帧失败", e)
        if frame is None:
            frame = self._frame_stub
        else:
            self._last_frame = frame
            self._last_frame_sz = (fw, fh)
        return frame

    def _render_fullscreen(self, w, h):
        ui = self.ui
        frame = self._grab_frame(w, h)
        if frame is None:
            self._render_player_empty(w, h)
            self._maybe_nav()
            self._render_top_strip()
            return
        # libmpv 已按 keepaspect 在缓冲里加好黑边,直接整帧贴
        ui.video_frame(frame, [0, 0, w, h],
                       mode=self.settings.get("aspect", "keep"))
        if self.player:
            try:
                self.player.set_sub_pos(100)
            except Exception:
                pass
        # 全屏不叠控件,但底部贴一条极细进度条(用户要求):
        # 要看得出在走、走到哪,又不挡画面
        self._render_mini_progress(w, h)
        if self._seek_osd and time.time() < self._seek_osd[1]:
            self._render_seek_osd(w, h)
        if self._loaded and (self._playing is False or self._ctrl_shown()):
            # 暂停 = 唤出控件层并进入焦点选择(用户要求);
            # 播放中按 Y 也能唤出(几秒后自动收起, 不暂停)
            self._render_fs_controls(w, h)
        else:
            ui.overlay_r([-2, -2, w + 2, 5], 0, "#05070c", 0.45)
        self._render_fps(w, h, False)

    def _render_mini_progress(self, w, h):
        """全屏模式底部贴边进度条 —— 只要细细一条,不能挡画面。
        设置里“隐藏进度条”打开时不画。"""
        if self.settings.get("hide_progress", False):
            return
        ui = self.ui
        ratio = (self._f_pos / self._f_dur) if self._f_dur > 0 else 0.0
        bh = 3
        y0 = h - bh
        ui.rect([0, y0, w, h], fill="#1A1D24")
        if ratio > 0:
            ui.rect([0, y0, max(2, int(w * ratio)), h], fill=ui.accent)

    def _render_pause_osd(self, w, h):
        """暂停时的中心状态圈 + 时间。"""
        ui = self.ui
        cx, cy = w // 2, h // 2
        ui.circle_aa(cx, cy, 42, fill="#0B0D12", outline=ui.accent, width=3)
        ui.icon_aa(cx, cy, "play", "#FFFFFF", r=19)
        txt = "%s / %s" % (_fmt_time(self._f_pos), _fmt_time(self._f_dur))
        tw = ui.measure(txt, 17) + 28
        ui.rect_r([cx - tw // 2, cy + 54, cx + tw // 2, cy + 82], 14,
                  fill="#0B0D12")
        ui.text_centered(cx, cy + 68, txt, size=17, color="#E9EDF3")

    def _render_seek_osd(self, w, h):
        """快进快退反馈:方向 + 秒数 + 新旧时间 + 进度条。
        参考主流播放器:居中大字,松手后自动消失。"""
        ui = self.ui
        acc, until, _t0, target = self._seek_osd
        cx, cy = w // 2, h // 2
        bw, bh = 220, 104
        # 半透底(用户要求):完全遮住的浮层会看不出在看什么
        ui.overlay_r([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2],
                     14, "#0B0D12", 0.72)
        ui.rect_r([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2],
                  14, outline=ui.tint("#FFFFFF", 0.18), width=2)
        kind = "forward" if acc > 0 else "back"
        ui.icon_aa(cx - 62, cy - 24, kind, ui.accent, r=15)
        label = "%+d 秒" % int(acc)
        ui.text((cx - 38, cy - 24), tr(label), size=24, color="#FFFFFF",
                anchor="lm")
        # 跳转前后的时间
        moved = getattr(self, "_seek_from", self._f_pos)
        timeline = "%s → %s" % (_fmt_time(moved), _fmt_time(target))
        ui.text_centered(cx, cy + 12, timeline, size=17, color="#C9CFDA")
        # 目标位置的进度
        ratio = (target / self._f_dur) if self._f_dur > 0 else 0.0
        py = cy + 34
        ui.rect_r([cx - bw // 2 + 24, py, cx + bw // 2 - 24, py + 5], 2,
                  fill="#333A46")
        ui.rect_r([cx - bw // 2 + 24, py,
                   cx - bw // 2 + 24 + int((bw - 48) * ratio), py + 5], 2,
                  fill=ui.accent)
        ui.circle(cx - bw // 2 + 24 + int((bw - 48) * ratio), py + 2, 5,
                  fill="#FFFFFF")

    def _win_geom(self, w, h):
        """小窗布局几何:左视频窗 + 左下信息区,右侧播放队列。
        不预留 TOPBAR_H,也不放外层进度条 —— 进度体现在队列当前项上,
        页面更干净(用户明确不要外层进度条)。"""
        top = self._hint_off() + 8
        qw = int(w * 0.315)            # 列表收窄,把宽度让给画面
        qx = w - qw - 10
        wx = 10
        ww = qx - 20
        wh = int(ww * 9 / 16)
        qh = h - NAV_H - 10 - top
        my = top + wh + 8
        mh = qh - wh - 8
        return wx, top, ww, wh, qx, qw, qh, my, mh

    def _render_windowed(self, w, h):
        """小窗(画中画):左边看片+下方信息,右边播放队列。
        不摆控件也不摆进度条 —— 要控件就按 A 进全屏。切页时不暂停。"""
        ui = self.ui
        wx, wy, ww, wh, qx, qw, qh, my, mh = self._win_geom(w, h)
        frame = self._grab_frame(ww, wh)
        ui.rect_r([wx, wy, wx + ww, wy + wh], 8, fill="#0B0D12")
        if frame is None and self.video is not None:
            # 还没解码出第一帧(刚启动、或取帧失败):先顶一张缩略图,
            # 否则小窗中间就是一个纯黑洞(用户报的启动观感问题)。
            img = self._thumb_img(self.video)
            if img is not None:
                ui.fit_frame(img, [wx, wy, wx + ww, wy + wh], rounded=8)
            else:
                # 缩略图还没生成:请后台优先抽这一张;先用占位图标顶着,别留纯黑
                self._request_thumb(self.video)
                ui.icon_aa(wx + ww // 2, wy + wh // 2, "film",
                           ui.tint(ui.fg, 0.25), r=26)
        elif frame is not None:
            ui.video_frame(frame, [wx, wy, wx + ww, wy + wh],
                           mode=self.settings.get("aspect", "keep"), rounded=8)
        ui.rect_r([wx, wy, wx + ww, wy + wh], 8,
                  outline=ui.accent if self._focus_area == "video"
                  else ui.tint(ui.fg, 0.14),
                  width=3 if self._focus_area == "video" else 2)
        # 暂停时的中心状态圈:做得极淡,不能把画面挡出一块黑斑
        # (用户反馈“黑乎乎的很丑”)。
        if frame is not None and not self._playing and self._loaded:
            cx, cy = wx + ww // 2, wy + wh // 2
            ui.circle_aa(cx, cy, 24, outline=ui.tint("#FFFFFF", 0.75), width=2)
            ui.icon_aa(cx, cy, "play", ui.tint("#FFFFFF", 0.8), r=11)
        if self.player:
            try:
                self.player.set_sub_pos(100)
            except Exception:
                pass
        self._render_video_meta(wx, my, ww, mh)
        self._render_queue_panel(qx, wy, qw, qh)
        self._maybe_nav()
        self._render_top_strip()

    def _decode_label(self):
        """控件层右侧的解码方式短语:跟着「设置 → 解码方式」的选择走。"""
        if self.settings.get("hwdec", "auto") == "no":
            return tr("软件解码")
        return tr("硬件解码")

    def _render_fs_controls(self, w, h):
        """全屏暂停时唤出的控件层:进度条 + 按钮行,带焦点高亮。
        行距要算上控件半径,否则提示文字会与控件圈重叠。"""
        ui = self.ui
        bh = 140
        y0 = h - bh
        ui.overlay_r([-2, y0, w + 2, h + 2], 0, "#080A0F", 0.82)
        # 操作提示原本在控件层最底(和按钮圈挤在一起), 移到屏幕上方
        ui.overlay_r([-2, -2, w + 2, 36], 0, "#080A0F", 0.78)
        tip = tr("Y 收起控件 · ←→ 快进退 · A 暂停") if self._playing \
            else tr("方向键选择 · A 执行 · B 回小窗")
        ui.text_centered(w // 2, 18, tip, size=14, color="#C9CFDA")
        v = self.video
        if v is not None:
            ui.text((18, y0 + 18), ui.clip(v.name, 19, w - 150), size=19,
                    color="#F2F4F8", anchor="lm")
            if self.playlist.items:
                ui.text((w - 18, y0 + 18),
                        tr("%s - %d/%d", self._decode_label(),
                           self.playlist.index + 1, self.playlist.count()),
                        size=15, color="#A8B0BE", anchor="rm")
        ratio = (self._f_pos / self._f_dur) if self._f_dur > 0 else 0.0
        py = y0 + 46
        on_prog = self._fs_focus == -1
        bx0, bx1 = 92, w - 92          # 两端留给时间
        ui.rect_r([bx0, py, bx1, py + (8 if on_prog else 5)], 3, fill="#3A414D")
        px = bx0 + int((bx1 - bx0) * ratio)
        ui.rect_r([bx0, py, max(bx0 + 4, px), py + (8 if on_prog else 5)], 3,
                  fill=ui.accent)
        ui.circle_aa(px, py + 2, 8 if on_prog else 6, fill="#FFFFFF")
        if on_prog:
            ui.rect_r([bx0 - 6, py - 7, bx1 + 6, py + 15], 6,
                      outline=ui.accent, width=2)
        ui.text((18, py + 3), _fmt_time(self._f_pos), size=15,
                color="#F2F4F8", anchor="lm")
        ui.text((w - 18, py + 3), _fmt_time(self._f_dur), size=15,
                color="#A8B0BE", anchor="rm")
        n = len(FS_CTRL)
        span = (w - 60) / float(n)
        cy = y0 + 96
        for i, key in enumerate(FS_CTRL):
            cx = int(30 + span * (i + 0.5))
            focused = self._fs_focus == i
            if focused:
                ui.circle_aa(cx, cy, 24, fill=ui.accent)
                col = "#FFFFFF"
            else:
                ui.circle_aa(cx, cy, 24, fill="#1C212B")
                col = "#C9CFDA"
            icon = FS_ICONS[key]
            if key == "play":
                icon = "pause" if self._playing else "play"
            elif key == "fav":
                # 收藏要有看得见的变化:实心/空心 + 已收藏时染成心色
                fav = bool(self.video and self.library.is_fav(self.video.path))
                icon = "heart" if fav else "heart_outline"
                if fav:
                    col = "#FFFFFF" if focused else ui.heart
            ui.icon_aa(cx, cy, icon, col, r=11)

    def _render_video_meta(self, x, y, w, h):
        """视频窗下方:标题 + 所在目录/时长 + 状态标签 + 收藏。"""
        ui = self.ui
        v = self.video
        if v is None:
            return
        # 行距按字体真实占位算(见 graphic.line_h):20 号标题占 22px,而信息行
        # 是居中锚点还要再让出半行 —— 之前写死 26 等于让信息行顶进标题下沿
        # (用户反馈“标题和视频信息之间没有间隔,贴得太近”)。
        gap = 8
        yy = y + 2
        ui.text((x, yy), ui.clip(v.name, 20, w - 4), size=20,
                color=ui.fg, anchor="la")
        yy += ui.line_h(20) + gap
        mid = yy + ui.line_h(14) // 2
        folder = os.path.basename(v.folder.rstrip(os.sep)) or v.folder
        fclip = ui.clip(folder, 14, 120)      # 只裁一次,下面量宽也用同一结果
        # 目录名前画个小文件夹图标 —— 不加的话“Video · MP4 · …”开头那个
        # Video 会被误读成文件类型(它其实是所在目录)。
        ui.icon_aa(x + 7, mid + 1, "folder_video", ui.text_sub, r=7)
        fx = x + 18
        ui.text((fx, mid), fclip, size=14,
                color=ui.text_sub, anchor="lm")
        rest = " · ".join([p for p in (
            v.ext.lstrip(".").upper(),
            _fmt_time(self._f_dur or v.dur), v.size_text()) if p])
        ui.text((fx + ui.measure(fclip, 14) + 8, mid),
                rest, size=14, color=ui.text_sub, anchor="lm")
        yy += ui.line_h(14) + gap
        # 状态小标签行:分辨率 / 倍速 / 音轨 / 字幕
        vw = vh = 0
        nsub = naud = 0
        if self.player:
            try:
                vw, vh, _ar = self.player.video_params()
                nsub = len(self._subs or self.player.sub_tracks())
                naud = len(self._auds or self.player.audio_tracks())
            except Exception:
                pass
        sp = SPEEDS[self._speed_idx]
        tags = []
        if vw:
            tags.append("%d×%d" % (vw, vh))
        if abs(sp - 1.0) > 1e-6:
            tags.append("%.2gx" % sp)
        if naud > 1:
            tags.append(tr("音轨 %d") % naud)
        if nsub:
            tags.append(tr("字幕 %d") % nsub)
        tx = x
        for t in tags:
            tw = ui.measure(t, 13) + 14
            if tx + tw > x + w:
                break
            ui.rect_r([tx, yy, tx + tw, yy + 20], 10, fill=ui.tint(ui.fg, 0.07))
            ui.text_centered(tx + tw // 2, yy + 10, t, size=13, color=ui.text_sub)
            tx += tw + 6
        # 收藏状态 + 操作提示同一行底部
        by = y + h - 14
        if self.library.is_fav(v.path):
            ui.icon_aa(x + 9, by, "heart", ui.heart, r=9)
            ui.text((x + 24, by), tr("已收藏"), size=14, color=ui.heart, anchor="lm")
        else:
            ui.icon_aa(x + 9, by, "heart_outline", ui.text_sub, r=9)
            ui.text((x + 24, by), tr("收藏"), size=14, color=ui.text_sub, anchor="lm")
        hint = {"video": tr("A 全屏播放"), "queue": tr("A 播放该集"),
                "meta": tr("A 收藏")}[self._focus_area]
        ui.text((x + w, by), hint, size=14, color=ui.highlight, anchor="rm")
        # 焦点在信息区时给整块描边
        if self._focus_area == "meta":
            ui.rect_r([x - 6, y - 6, x + w + 6, y + h + 6], 8,
                      outline=ui.accent, width=2)

    def _render_queue_panel(self, x, y, w, h):
        """右侧播放队列。进度只画在当前项上,不再单独搞外层进度条。"""
        ui = self.ui
        items = self.playlist.items
        ui.rect_r([x, y, x + w, y + h], 8, fill=ui.panel,
                  outline=ui.tint(ui.accent, 0.6) if self._focus_area == "queue" else None,
                  width=2)
        if not items:
            ui.icon_aa(x + w // 2, y + h // 2 - 14, "list", ui.tint(ui.fg, 0.25), r=18)
            ui.text_centered(x + w // 2, y + h // 2 + 16, tr("队列为空"), size=15,
                             color=ui.text_sub, max_width=w - 20)
            return
        row_h = 56
        rows = max(1, int((h - 30) // row_h))
        cur = max(0, self.playlist.index)
        # 焦点在列表时以焦点为中心滚动,否则以当前播放项为中心
        foc = self._queue_sel if self._focus_area == "queue" else cur
        top_i = max(0, min(foc - rows // 2, max(0, len(items) - rows)))
        self._q_top = top_i          # 留个窗口起点便于诊断/自检滚动
        ui.text((x + 12, y + 16), tr("播放列表"), size=15, color=ui.text_sub,
                anchor="lm")
        ui.text((x + w - 12, y + 16), "%d/%d" % (cur + 1, len(items)), size=15,
                color=ui.text_sub, anchor="rm")
        yy = y + 28
        for k in range(top_i, min(len(items), top_i + rows)):
            # 行体两侧再内缩 6px:焦点框往外扩 8px 后与面板描边之间
            # 还有呼吸空间,不会两条线贴在一起(用户反馈)
            self._queue_row(x + 14, yy, w - 28, row_h - 8, items[k], k == cur,
                            k == foc and self._focus_area == "queue")
            yy += row_h
        if len(items) > rows:
            # 右侧滚动指示:当前窗口在整列中的位置
            bar_h = max(14, int((y + h - 6 - yy + row_h) * rows / len(items)))
            ty = y + 28 + int((yy - 6 - y - 28 - bar_h) * top_i /
                              max(1, len(items) - rows))
            ui.rect_r([x + w - 5, y + 28, x + w - 2, y + h - 6], 1,
                      fill=ui.tint(ui.fg, 0.06))
            ui.rect_r([x + w - 5, ty, x + w - 2, ty + bar_h], 1, fill=ui.accent)

    def _queue_row(self, x, y, w, h, v, current, focused):
        ui = self.ui
        tw = 76
        th = int(tw * 9 / 16)
        ty = y + (h - th) // 2
        # ⚠ 选中底色必须先画,再画缩略图 —— 反过来会把缩略图盖掉
        #   (用户报的“被选中的条目缩略图没有了”)。
        # 焦点框比行体往外扩 9px,与面板描边拉开距离
        if focused:
            ui.rect_r([x - 9, y - 4, x + w + 9, y + h + 4], 8,
                      fill=ui.tint(ui.accent, 0.14),
                      outline=ui.accent, width=2)
        elif current:
            ui.rect_r([x - 9, y - 4, x + w + 9, y + h + 4], 8,
                      outline=ui.tint(ui.accent, 0.55), width=2)
        img = self._thumb_img(v)
        if img is not None:
            ui.fit_frame(img, [x, ty, x + tw, ty + th], rounded=4)
        else:
            ui.rect_r([x, ty, x + tw, ty + th], 4, fill=ui.tint(ui.fg, 0.10))
            ui.icon_aa(x + tw // 2, ty + th // 2, "film", ui.tint(ui.fg, 0.30), r=10)
        lx = x + tw + 9
        ui.text((lx, y + 9), ui.clip(v.name, 14, w - tw - 12), size=14,
                color=ui.fg if (current or focused) else ui.text_sub, anchor="lm")
        ui.text((lx, y + 30), v.dur_text(), size=13, color=ui.text_sub, anchor="lm")
        if current:
            ui.icon_aa(lx + ui.measure(v.dur_text(), 13) + 12, y + 30,
                       "pause" if self._playing else "play", ui.accent, r=6)
            # 当前项底边的细进度条 —— 这就是小窗里唯一的进度表达
            ratio = (self._f_pos / self._f_dur) if self._f_dur > 0 else 0.0
            by = y + h - 1
            ui.rect_r([x, by, x + w, by + 3], 1, fill=ui.tint(ui.fg, 0.10))
            ui.rect_r([x, by, x + max(2, int(w * ratio)), by + 3], 1, fill=ui.accent)

    def _render_player_empty(self, w, h):
        """未选片时的播放页:保持与 mu_music 一致的惰渲染风格。"""
        ui = self.ui
        ui.rect([0, 0, w, h], fill="#05060a")
        cy = h // 2
        ui.icon_aa(w // 2, cy - 46, "film", ui.tint(ui.fg, 0.30), r=30)
        ui.text_centered(w // 2, cy + 6, tr("未在播放"), size=26, color=ui.fg)
        hint = tr("在视频库里选一部开始") if self.library.count() \
            else tr("把视频放进卡上的 Video 目录后重新扫描")
        ui.text_centered(w // 2, cy + 40, hint, size=17, color=ui.text_sub,
                         max_width=w - 70)
        if self.video:
            ui.text_centered(w // 2, cy + 74, ui.clip(self.video.name, 16, w - 80),
                             size=16, color=ui.tint(ui.fg, 0.45))

    def _render_fps(self, w, h, show):
        """调试用帧率角标(设置里开“显示帧率”才画)。"""
        if not self.settings.get("show_fps", False) or not show:
            return
        ui = self.ui
        ui.text((w - 16, 60), "%.0f fps" % self._fps, size=13,
                color="#c3cad6", anchor="rm")

    # ---------- 设置页 ----------
    # 候选行就是用户看到的百分比(上限不是播放器的 130,那层刻度不外露)
    VOLS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]

    def _setting_groups(self):
        return [
            {"key": "ui", "name": "界面设置", "icon": "palette", "rows": [
                {"key": "theme_idx", "label": "主题", "kind": "cycle",
                 "opts": [t["name"] for t in theme.THEMES]},
                {"key": "lang_idx", "label": "语言", "kind": "cycle",
                 "opts": list(i18n.LANGS)},
                {"key": "res", "label": "屏幕比例", "kind": "cycle",
                 "opts": [n for _c, n in config.RESOLUTIONS],
                 "desc": "改后需重启生效"},
                {"key": "hints", "label": "按键提示", "kind": "toggle",
                 "desc": "顶部居中显示按键说明;关闭后该行显示时间/电量/网络"},
                {"key": "show_fps", "label": "显示帧率", "kind": "toggle"},
                {"key": "__guide", "label": "使用说明", "kind": "action"},
                {"key": "__about", "label": "关于", "kind": "action"},
            ]},
            {"key": "play", "name": "播放设置", "icon": "play", "rows": [
                {"key": "volume", "label": "音量", "kind": "cycle",
                 "opts": ["%d%%" % v for v in self.VOLS]},
                {"key": "speed_idx", "label": "默认倍速", "kind": "cycle",
                 "opts": list(SPEED_NAMES)},
                {"key": "aspect", "label": "默认画面比例", "kind": "cycle",
                 "opts": list(ASPECT_NAMES)},
                {"key": "auto_next", "label": "自动下一集", "kind": "toggle",
                 "desc": "播完自动播放同目录下一个文件"},
                {"key": "auto_resume", "label": "记住播放位置", "kind": "toggle",
                 "desc": "下次打开同一文件从上次位置继续"},
                {"key": "trig_double", "label": "扳机双击切集", "kind": "toggle"},
                {"key": "hwdec", "label": "解码方式", "kind": "cycle",
                 "opts": [n for _m, n in config.HWDEC_MODES],
                 "desc": "自动/硬解 都用 rkmpp 硬解(省 CPU 更流畅);软解才用 CPU"},
            ]},
            {"key": "sub", "name": "字幕设置", "icon": "subtitle", "rows": [
                {"key": "sub_visible", "label": "字幕显示", "kind": "toggle"},
                {"key": "sub_size", "label": "字幕大小", "kind": "cycle",
                 "opts": list(SUB_SIZE_NAMES)},
                {"key": "sub_delay_idx", "label": "字幕延迟", "kind": "cycle",
                 "opts": list(SUB_DELAY_NAMES)},
                {"key": "sub_charset_idx", "label": "字幕编码", "kind": "cycle",
                 "opts": list(CHARSET_NAMES)},
            ]},
            {"key": "feat", "name": "功能设置", "icon": "sliders", "rows": [
                {"key": "keep_screen_on", "label": "播放时不休眠", "kind": "toggle"},
                {"key": "lid_blanking", "label": "合盖关背光省电", "kind": "toggle",
                 "desc": "仅在常亮开启时生效"},
                {"key": "hide_progress", "label": "隐藏进度条", "kind": "toggle",
                 "desc": "隐去全屏播放时底部的细进度条"},
                {"key": "__reset_settings", "label": "恢复初始设置", "kind": "action",
                 "desc": "全部设置恢复默认值，不影响视频和收藏"},
            ]},
            {"key": "scan", "name": "扫描与缓存", "icon": "film", "rows": [
                {"key": "scan_idx", "label": "扫描范围", "kind": "cycle",
                 "opts": list(SCAN_SCOPES),
                 "desc": "扫整张卡会慢一些"},
                {"key": "view_idx", "label": "视频库视图", "kind": "cycle",
                 "opts": list(VIEW_NAMES)},
                {"key": "thumb", "label": "缩略图", "kind": "toggle"},
                {"key": "__rescan", "label": "重新扫描", "kind": "action"},
                {"key": "__clear_thumb", "label": "清空缩略图缓存", "kind": "action"},
            ]},
            {"key": "__exit_app", "name": "退出程序", "icon": "power", "rows": []},
        ]

    def _opt_count(self, r):
        return len(r.get("opts", []))

    def _theme_label(self, idx):
        t = theme.THEMES[int(idx) % len(theme.THEMES)]
        return t.get("name_en") if I18n.is_en() else t["name"]

    def _set_value(self, r):
        key = r.get("key")
        if key == "volume":
            return "%d%%" % int(self.settings.get("volume", 70))
        if key == "theme_idx":
            # 主题名走 name_en,不能依赖 tr 表(表里同时收录了才能兼得到)
            return self._theme_label(self.settings.get("theme_idx", 0))
        if key == "res":
            cur = self.settings.get("res", "auto")
            for c, n in config.RESOLUTIONS:
                if c == cur:
                    return tr(n)
            return tr("自动识别")
        if key in ("aspect", "theme_idx", "lang_idx", "speed_idx", "sub_size",
                   "sub_delay_idx", "sub_charset_idx"):
            idx = self._opt_current(r)
            opts = r.get("opts", [])
            return tr(opts[idx]) if 0 <= idx < len(opts) else ""
        if r.get("kind") == "toggle":
            return tr("开") if self.settings.get(key) else tr("关")
        return ""

    def render_settings(self):
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        if self.set_level == 0:
            self._render_set_home(w, h)
        elif self.set_level == 1:
            self._render_set_rows(w, h)
        else:
            self._render_set_options(w, h)

    def _render_set_home(self, w, h):
        ui = self.ui
        self._topbar("设置", self._res_label())
        groups = self._setting_groups()
        top = self._chrome_top() + 6
        bottom = h - NAV_H - 10
        per = self._page_rows(GROUP_ROW_H)
        y = top + 4
        for i, g in self._visible(groups, per):
            self._set_group_card(14, y, w - 28, g, i == self.set_sel)
            y += GROUP_ROW_H + SET_GAP
        self._page_mark(len(groups), self.set_sel, self.page_no, top, bottom)

    def _res_label(self):
        return "%dx%d" % (config.SCREEN_W, config.SCREEN_H)

    def _set_group_card(self, x, y, w, g, selected):
        ui = self.ui
        h = GROUP_ROW_H
        name = tr(g["name"])
        if selected:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.tint(ui.accent, 0.20))
            ui.rect_r([x, y, x + w, y + h], 10, outline=ui.accent, width=2)
        else:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.panel)
        cy = y + h // 2
        ui.icon_aa(x + 26, cy, g.get("icon", "sliders"),
                   ui.highlight if selected else ui.text_sub, r=13)
        summary = self._group_summary(g)
        if summary:
            ui.text((x + 50, cy - 8), ui.clip(name, 21, w - 190), size=21,
                    color=ui.fg, anchor="lm")
            ui.text((x + 50, cy + 13), ui.clip(summary, 13, w - 130), size=13,
                    color=ui.text_sub, anchor="lm")
        else:
            # 无摘要的分组(如最外层的“退出程序”): 文字垂直居中
            ui.text((x + 50, cy), ui.clip(name, 21, w - 190), size=21,
                    color=ui.fg, anchor="lm")
        if g.get("key") != "__exit_app":
            ui.icon_aa(x + w - 20, cy, "chevron", ui.tint(ui.fg, 0.40), r=9)

    def _group_summary(self, g):
        parts = []
        for r in g.get("rows", [])[:3]:
            lbl = tr(r["label"])
            val = self._set_value(r)
            if val and r.get("kind") != "action":
                parts.append("%s %s" % (lbl, val))
            elif r.get("kind") == "toggle":
                parts.append("%s %s" % (lbl, val))
        return " · ".join(parts)

    def _render_set_rows(self, w, h):
        ui = self.ui
        g = self._current_group()
        rows = g.get("rows", [])
        self._topbar(g["name"], "", back=True)
        top = self._chrome_top() + 6
        bottom = h - NAV_H - 10
        per = self._page_rows(SET_ROW_H)
        y = top + 2
        for i, r in self._visible(rows, per):
            self._set_card(14, y, w - 28, r, i == self.set_sel)
            y += SET_ROW_H + SET_GAP
        self._page_mark(len(rows), self.set_sel, self.page_no, top, bottom)

    def _set_card(self, x, y, w, r, selected):
        ui = self.ui
        h = SET_ROW_H
        has_desc = bool(r.get("desc"))
        if selected:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.tint(ui.accent, 0.18))
            ui.rect_r([x, y, x + w, y + h], 10, outline=ui.accent, width=2)
        else:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.panel)
        label = tr(r["label"])
        val = self._set_value(r)
        kind = r.get("kind")
        if has_desc:
            ui.text((x + 16, y + 18), ui.clip(label, 20, w - 130), size=20,
                    color=ui.fg, anchor="lm")
            ui.text((x + 16, y + 40), ui.clip(tr(r["desc"]), 13, w - 40), size=13,
                    color=ui.text_sub, anchor="lm")
        else:
            ui.text((x + 16, y + h // 2), ui.clip(label, 20, w - 150), size=20,
                    color=ui.fg, anchor="lm")
        rx = x + w - 16
        if kind == "action":
            ui.icon_aa(rx - 6, y + h // 2, "chevron", ui.highlight, r=10)
        else:
            ui.text((rx, y + h // 2), ui.clip(val, 18, 120), size=18,
                    color=ui.highlight if selected else ui.text_sub, anchor="rm")

    def _render_set_options(self, w, h):
        ui = self.ui
        r = self.panel_opt or {}
        opts = r.get("opts", [])
        self._topbar(r.get("label", ""), "", back=True)
        top = self._chrome_top() + 6
        bottom = h - NAV_H - 10
        per = self._page_rows(OPT_ROW_H)
        y = top + 2
        cur = self._opt_current(r)
        # _opt_current 返回全局索引,而 i 是页内序号 —— 不同一换算
        # 会让“使用中”标记在第二页整个消失
        cur_rel = cur - self.page_no * per if 0 <= cur < len(opts) else -1
        for i, name in self._visible(opts, per):
            self._opt_card(14, y, w - 28, name, i, i == self.opt_sel, i == cur_rel, r)
            y += OPT_ROW_H + SET_GAP
        self._page_mark(len(opts), self.opt_sel, self.page_no, top, bottom)

    def _opt_card(self, x, y, w, name, i, cursor, used, r):
        ui = self.ui
        h = OPT_ROW_H
        if cursor:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.tint(ui.accent, 0.22))
            ui.rect_r([x, y, x + w, y + h], 10, outline=ui.accent, width=2)
        else:
            ui.rect_r([x, y, x + w, y + h], 10, fill=ui.panel)
        ui.text((x + 18, y + h // 2), ui.clip(tr(name), 20, w - 150), size=20,
                color=ui.fg, anchor="lm")
        if used:
            ui.text((x + w - 18, y + h // 2), tr("使用中"), size=16,
                    color=ui.highlight, anchor="rm")

    # ---------- 弹层 ----------
    def _logo_img(self, size):
        """读 logo.png 缩到 size 并缓存。每帧重算 LANCZOS 是白烧 CPU。"""
        cache = getattr(self, "_logo_cache", None)
        if cache is None:
            cache = self._logo_cache = {}
        if size in cache:
            return cache[size]
        img = None
        try:
            from PIL import Image
            # logo.png 本身已是圆角矩形(RGBA,四角透明);直接缩、保留 alpha,
            # 不再叠 _rounded(那会把四角填成页面 bg 色,贴到卡片上有色差)
            img = Image.open(config.LOGO_FILE).convert("RGBA")
            r = float(size) / max(img.size)
            img = img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))),
                             Image.LANCZOS)
        except Exception as e:
            logger.error("读 logo 失败", e)
            img = None
        cache[size] = img
        return img

    def _render_list_panel(self, panel):
        """通用列表弹层(轨道面板用):分区表头 + 可选项高亮
        + 已选圆点 + 禁用项置灰。行数多时滚动窗口保证 sel 可见。"""
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        ui.overlay([0, 0, w, h], "#000000", 0.74)
        items = panel.get("items", [])
        sel = panel.get("sel", 0)
        rowh = 42
        head = 46
        maxrows = 8
        bw = min(w - 40, 460)
        x0 = (w - bw) // 2
        bh = head + min(len(items), maxrows) * rowh + 30
        y0 = (h - bh) // 2
        ui.rect_r([x0, y0, x0 + bw, y0 + bh], 16, fill=ui.panel)
        ui.rect_r([x0, y0, x0 + bw, y0 + bh], 16,
                  outline=ui.tint(ui.fg, 0.12), width=2)
        ui.top_bar([x0, y0, x0 + bw, y0 + bh], 16, 8, ui.accent)
        ui.text_centered(x0 + bw // 2, y0 + 26, panel.get("title", tr("字幕 / 音轨")),
                         size=19, color=ui.fg)
        # 滚动起点:保证 sel 落在可见窗口内
        start = 0
        if sel >= maxrows:
            start = sel - maxrows + 1
        yy = y0 + head
        shown = 0
        for i in range(start, len(items)):
            if shown >= maxrows:
                break
            it = items[i]
            if it.get("header"):
                ui.text((x0 + 22, yy + rowh // 2), it.get("label", ""),
                        size=15, color=ui.accent, anchor="lm")
            else:
                focused = (i == sel)
                if focused:
                    ui.rect_r([x0 + 10, yy + 3, x0 + bw - 10, yy + rowh - 3],
                              10, fill=ui.tint(ui.accent, 0.22))
                dis = it.get("disabled")
                ui.text((x0 + 26, yy + rowh // 2),
                        ui.clip(it.get("label", ""), 18, bw - 150), size=18,
                        color=ui.text_sub if dis else ui.fg, anchor="lm")
                if it.get("sub"):
                    ui.text((x0 + bw - 52, yy + rowh // 2),
                            ui.clip(it["sub"], 13, 96), size=13,
                            color=ui.text_sub, anchor="rm")
                if it.get("selected"):
                    ui.circle_aa(x0 + bw - 30, yy + rowh // 2, 6, fill=ui.accent)
            yy += rowh
            shown += 1
        ui.text_centered(x0 + bw // 2, y0 + bh - 15,
                         panel.get("hint") or tr("↑↓ 选择 · A 切换 · B 关闭"),
                         size=13, color=ui.text_sub)

    def _render_panel(self, panel):
        """关于弹层。居中排版:标识区 + 版本徽章 + 信息区 + 底部提示。
        之前是 logo 左上 + 一堆左右对拽的表格,看着像设备信息面板。"""
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        ui.overlay([0, 0, w, h], "#000000", 0.60)
        bw = min(w - 48, 468)
        bh = 356
        x0, y0 = (w - bw) // 2, (h - bh) // 2
        cx = x0 + bw // 2
        ui.rect_r([x0, y0, x0 + bw, y0 + bh], 18, fill=ui.panel)
        ui.rect_r([x0, y0, x0 + bw, y0 + bh], 18,
                  outline=ui.tint(ui.fg, 0.12), width=2)
        # 顶部一条色带,让卡片有“头部”而不是全靠文字撑
        ui.top_bar([x0, y0, x0 + bw, y0 + bh], 18, 8, ui.accent)
        logo = self._logo_img(72)
        if logo is not None:
            ui.active_image.paste(logo, (cx - 36, y0 + 22), logo)   # 带 alpha 贴,圆角透出卡片底
        ui.text_centered(cx, y0 + 112, "MuMu Video", size=27, color=ui.fg)
        ui.text_centered(cx, y0 + 138, tr("为掌机而生的本地视频播放器"),
                         size=14, color=ui.text_sub)
        # 版本做成胶囊徽章,比排在表格里更像“这是版本号”
        ver = "v%s" % config.VERSION
        vw = ui.measure(ver, 15) + 28
        ui.rect_r([cx - vw // 2, y0 + 154, cx + vw // 2, y0 + 178], 12,
                  fill=ui.tint(ui.accent, 0.16))
        ui.text_centered(cx, y0 + 166, ver, size=15, color=ui.highlight)
        ui.line((x0 + 26, y0 + 192), (x0 + bw - 26, y0 + 192),
                ui.tint(ui.fg, 0.10), width=1)
        rows = [
            (tr("作者"), "沐木SD (Hua Miller)"),
            (tr("设备"), config.board_name() or "ANBERNIC"),
            (tr("屏幕"), "%d×%d" % (config.SCREEN_W, config.SCREEN_H)),
            (tr("运行环境"), self._env_text()),
            (tr("视频"), "%d" % self.library.count()),
            (tr("支持格式"), "mp4 mkv avi ts wmv"),
        ]
        yy = y0 + 212
        for k, v in rows:
            ui.text((x0 + 28, yy), k, size=15, color=ui.text_sub, anchor="lm")
            ui.text((x0 + bw - 28, yy), ui.clip(str(v), 15, bw - 150), size=15,
                    color=ui.fg, anchor="rm")
            yy += 20
        ui.text_centered(cx, y0 + bh - 18, tr("B / A 关闭"), size=14,
                         color=ui.text_sub)

    def _env_text(self):
        try:
            from core import deps
            return deps.env_summary()
        except Exception:
            return ""

    def _guide_sections(self):
        return [
            {"key": "两种模式",
             "items": [("小窗", "左画面+下方信息+右侧播放列表"),
                       ("全屏", "纯净画面,底部一条贴边细进度条"),
                       ("A / START", "小窗 → 全屏播放"),
                       ("B", "全屏 → 小窗 → 视频库 逐级退出")]},
            {"key": "方向键怎么用",
             "items": [("小窗中", "↑↓←→ 只在元素间选:画面/信息/列表"),
                       ("全屏播放中", "←→ 快进退,↑↓ 屏幕亮度"),
                       ("全屏暂停后", "←→ 选控件,↑ 跳到进度条"),
                       ("A", "执行当前选中的东西")]},
            {"key": "小窗选元素",
             "items": [("选中画面", "按 A 进全屏播放"),
                       ("选中列表", "↑↓ 换集,按 A 播该集"),
                       ("选中信息区", "按 A 切换收藏"),
                       ("小窗不放控件", "进度只画在当前集底部")]},
            {"key": "播放与暂停",
             "items": [("A / Y", "播放 · 暂停(两种模式都可用)"),
                       ("全屏 Y", "显示 / 收起控件, 不暂停"),
                       ("L2 / R2", "上一集 / 下一集(双击确认)"),
                       ("L1 / R1", "小窗下切页,全屏下无效")]},
            {"key": "画面与声音",
             "items": [("SELECT", "字幕开/关/换轨"),
                       ("MENU", "切换音轨"),
                       ("X", "红心收藏"),
                       ("音量键", "音量 加 / 减"),
                       ("画面比例", "在 设置 → 播放设置 里改")]},
            {"key": "自动与缓存",
             "items": [("自动下一集", "同目录按文件名顺序续播"),
                       ("记住位置", "快播完的会自动忘掉断点"),
                       ("缩略图", "后台抽帧,首次需要等一下")]},
            {"key": "盒盖与待机",
             "items": [("播放时不休眠", "常亮继续放"),
                       ("合盖关背光", "只熄屏不待机,省电"),
                       ("关掉上面两项", "合盖就走厂商待机"),
                       ("长按 MENU", "退出程序")]},
        ]

    def _render_guide(self, panel):
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        # 压暗得足够深,背景列表文字才不会从卡片缝隙里透出来弄脏画面。
        # 标题不能加 ui.tint(ui.bg, …) 底条:浅色主题下 tint 算出来是不透明白,
        # 与压暗背景割成两块。直接亮字压在暗背景上。
        ui.overlay([0, 0, w, h], "#000000", 0.80)
        sections = panel.get("sections", [])
        head = 52
        self._guide_head = head
        # 标题带用与压暗后背景同色系的深色:盖住透出来的页面标题,
        # 又不会像 ui.bg 那样在浅色主题下变成刺眼的白块。
        ui.rect([0, 0, w, head + 4], fill="#12151b")
        ui.text_centered(w // 2, head - 18, tr("使用说明"), size=24, color="#f2f4f8")
        bottom = h - 40
        yy = head + 8
        for i, sec in enumerate(sections):
            hh = 34 + len(sec["items"]) * 30
            if yy + hh > bottom:
                break
            sel = (i == self.guide_sel)
            ui.rect_r([16, yy, w - 16, yy + hh], 10,
                      fill=ui.panel if not sel else ui.tint(ui.accent, 0.16))
            if sel:
                ui.rect_r([16, yy, w - 16, yy + hh], 10, outline=ui.accent, width=2)
            ui.text((30, yy + 17), ui.clip(tr(sec["key"]), 18, w - 90), size=18,
                    color=ui.highlight if sel else ui.fg, anchor="lm")
            ry = yy + 40
            for btn, desc in sec["items"]:
                btn = tr(btn)
                bw = max(30, ui.measure(btn, 14) + 14)
                ui.rect_r([30, ry - 11, 30 + bw, ry + 11], 5, fill=ui.panel_d)
                ui.text_centered(30 + bw // 2, ry, btn, size=14, color=ui.highlight)
                ui.text((30 + bw + 12, ry), ui.clip(tr(desc), 15, w - 90 - bw - 20),
                        size=15, color=ui.text_sub, anchor="lm")
                ry += 30
            yy += hh + 8
        ui.text_centered(w // 2, h - 22, tr("↑↓ 翻看 · B 关闭"), size=15,
                         color="#c8cdd6")

    # ---------- 启动页 ----------
    SPLASH_HOLD = 1.6

    def _splash(self):
        """启动页:亮屏后展示约 1.6s(任意键跳过),参考 MuMuPlayer 的启动画面。"""
        self.screen = "splash"
        t0 = time.time()
        while time.time() - t0 < self.SPLASH_HOLD:
            try:
                evs = self.input.drain() if self.input else []
            except Exception:
                evs = []
            if evs:
                break
            try:
                self.render()
            except Exception as e:
                logger.error("启动页渲染异常", e)
            time.sleep(0.05)
        self.screen = None

    def _splash_bg(self):
        """启动页渐变背景(品牌红 #e53935 → #7f1414),按分辨率缓存。"""
        w, h = self.ui.screen_width, self.ui.screen_height
        cache = getattr(self, "_splash_bg_cache", None)
        if cache is not None and cache.size == (w, h):
            return cache
        from PIL import Image
        top, bot = (0xe5, 0x39, 0x35), (0x7f, 0x14, 0x14)
        strip = Image.new("RGB", (1, max(1, h)))
        for yy in range(h):
            t = yy / float(max(1, h - 1))
            strip.putpixel((0, yy), tuple(int(top[i] + (bot[i] - top[i]) * t)
                                          for i in range(3)))
        img = strip.resize((w, h), Image.BILINEAR)
        self._splash_bg_cache = img
        return img

    def _splash_logo(self, size):
        """启动页 logo:缩到 size 以内并切圆角透明(参考 MuMuPlayer 直接贴图)。"""
        cache = getattr(self, "_splash_logo_cache", None)
        if cache is not None:
            return cache
        img = None
        try:
            from PIL import Image, ImageChops, ImageDraw
            img = Image.open(config.LOGO_FILE).convert("RGBA")
            img.thumbnail((size, size), Image.LANCZOS)
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, img.size[0] - 1, img.size[1] - 1],
                radius=max(2, int(min(img.size) * 0.18)), fill=255)
            # logo 自带圆角 alpha:与源 alpha 相乘(直接 putalpha 会把透明角覆盖回不透明)
            img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
        except Exception as e:
            logger.error("读 logo 失败", e)
            img = None
        self._splash_logo_cache = img
        return img

    def render_splash(self):
        ui = self.ui
        w, h = ui.screen_width, ui.screen_height
        ui.active_image.paste(self._splash_bg(), (0, 0))
        # 四周收 2px 黑边:别让亮红顶满屏幕四边(安卓同款,三端统一;用户定稿 2px)
        ui.rect([0, 0, w - 1, h - 1], outline="#000000", width=2)
        img = self._splash_logo(200)
        if img is not None:
            ui.active_image.paste(img, (w // 2 - img.width // 2,
                                        h // 2 - img.height // 2 - 30), img)
        ui.text_centered(w // 2, h // 2 + 96, config.APP_NAME, size=40,
                         color="#ffffff", bold=True)
        ui.text_centered(w // 2, h // 2 + 134, tr("MuMu 视频 · Linux 掌机版"),
                         size=16, color="#e3f2fd")
        ui.text_centered(w // 2, h - 20, "v%s" % config.VERSION, size=13,
                         color="#bbdefb")
        if self.library.scanning:
            ui.text_centered(w // 2, h - 44, tr("扫描视频中…"), size=15,
                             color="#e3f2fd")

    def _shot_themes(self):
        """逐套主题渲染同一个页面,输出多张图供对比挑选。
        配色好不好不能只看色值,得看它在真实布局上的效果。"""
        import os
        out = "/tmp/mv_themes"
        try:
            os.makedirs(out, exist_ok=True)
        except OSError:
            return 0
        keep = int(self.settings.get("theme_idx", 0))
        self._ensure_data()
        self.panel = None
        n = 0
        for i in range(len(theme.THEMES)):
            self.settings["theme_idx"] = i
            theme.apply(self.ui, i)
            # 视频库宫格 + 设置页两组最能暴露配色问题
            for page, tag in ((PAGE_LIBRARY, "lib"), (PAGE_SETTINGS, "set")):
                self.page = page
                self.level = LEVEL_FOLDER
                self.cur_group = "__all__"
                self.set_level = 1
                self.set_tab = 0
                self.set_sel = 1
                self.page_no = 0
                self.row_sel = 1
                try:
                    self.render()
                    self.ui.active_image.save("%s/%d_%s_%s.png" % (
                        out, i, theme.THEMES[i]["id"], tag))
                    n += 1
                except Exception as e:
                    logger.error("主题截图失败 %s" % theme.THEMES[i]["id"], e)
        self.settings["theme_idx"] = keep
        theme.apply(self.ui, keep)
        logger.log("主题对比图 %d 张 -> %s" % (n, out))
        return n

    # ---------- 离屏验证 ----------
    def _make_fake_frame(self):
        """造一张假视频帧,让播放页 UI 能在无头环境被渲染与审计。"""
        from PIL import Image
        w, h = self.ui.screen_width, self.ui.screen_height
        img = Image.new("RGB", (w, h))
        px = img.load()
        for yy in range(0, h, 4):
            for xx in range(0, w, 4):
                c = (40 + xx * 120 // max(1, w), 30 + yy * 100 // max(1, h), 70)
                for dy in range(4):
                    for dx in range(4):
                        if xx + dx < w and yy + dy < h:
                            px[xx + dx, yy + dy] = c
        return img

    def shot(self, name):
        """离屏渲染指定页面到 config.DUMP_FILE。
        后缀 _en 强制英文、_h 强制显示按键提示。"""
        force_en = name.endswith("_en")
        if force_en:
            name = name[:-3]
            I18n.set_lang(1)
        force_h = name.endswith("_h")
        if force_h:
            name = name[:-2]
            self.settings["hints"] = True
        self.panel = None
        self.screen = None
        if name == "themes":
            self._shot_themes()
            return
        if name == "splash":
            self.screen = "splash"
            self.render()
            self.screen = None
            return
        if name in ("lib", "lib_root"):
            self.page = PAGE_LIBRARY
            self.level = LEVEL_ROOT
            self._ensure_data()
        elif name in ("lib_folder", "lib_en"):
            self.page = PAGE_LIBRARY
            self.level = LEVEL_ROOT
            self._ensure_data()
            groups = self._groups()
            if groups:
                self._open_group(groups[min(2, len(groups) - 1)])
        elif name == "lib_list":
            self.settings["view_idx"] = 0
            self.shot("lib_folder")
            self.settings["view_idx"] = 1
            return
        elif name == "player_empty":
            self.page = PAGE_PLAYER
            self.video = None
            self.playlist.items = []
            self._loaded = False
            self._frame_stub = None
            self._ctrl_until = time.time() + 999
        elif name.startswith("player"):
            self.page = PAGE_PLAYER
            self._ensure_data()
            rows = self.library.videos_of("__all__")
            if rows:
                self.video = rows[0]
                self.playlist.set_list(rows, 0)
            self._loaded = True
            self._f_pos, self._f_dur = 137.0, 618.0
            self._playing = True
            self._frame_stub = self._make_fake_frame()
            self._ctrl_until = time.time() + 999
            self._fullscreen = name.endswith("_fs") or name.endswith("_paused")
            if name.endswith("_paused"):
                self._playing = False
                self._fs_focus = 1
            if name.endswith("_queue"):
                self._fullscreen = False
                self._focus_area = "queue"
                self._queue_sel = min(2, len(self.playlist.items) - 1)
        elif name == "settings":
            self.page = PAGE_SETTINGS
            self.set_level = 0
            self.set_sel = 1
        elif name == "set_group":
            self.page = PAGE_SETTINGS
            self.set_level = 1
            self.set_tab = 1
            self.set_sel = 1
        elif name == "set_sub":
            self.page = PAGE_SETTINGS
            self.set_level = 1
            self.set_tab = 2
            self.set_sel = 1
        elif name == "set_opts":
            self.page = PAGE_SETTINGS
            self.set_level = 2
            self.set_tab = 1
            g = self._current_group()
            self.panel_opt = g["rows"][2] if len(g["rows"]) > 2 else g["rows"][0]
            self.opt_sel = 1
        elif name == "guide":
            self.page = PAGE_LIBRARY
            self.panel = {"kind": "guide", "sections": self._guide_sections()}
            self.guide_sel = 0
        elif name == "guide_end":
            self.page = PAGE_LIBRARY
            secs = self._guide_sections()
            self.panel = {"kind": "guide", "sections": secs}
            self.guide_sel = len(secs) - 1
        elif name == "about":
            self.page = PAGE_LIBRARY
            self.panel = {"kind": "about"}
        else:
            self.page = PAGE_LIBRARY
            self.level = LEVEL_ROOT
            self._ensure_data()
        self.render()

    def _ensure_data(self):
        """离屏验证时曲库可能是空的,填几行假数据把列表画出来。
        占位文件要真存在 —— _play_current 会拒绝不存在的路径。"""
        if self.library.videos:
            return
        base = "/tmp/mvshot"
        try:
            os.makedirs(base, exist_ok=True)
        except OSError:
            pass
        names = [("第01集 开场", ".mp4", 12), ("第02集 大场面", ".mkv", 380),
                 ("演示视频 720p", ".mp4", 64),
                 ("A Very Long Episode Name 测试", ".ts", 1200),
                 ("第05集 收尾", ".mp4", 88), ("纪录片 第一集", ".wmv", 210),
                 ("演唱会现场", ".flv", 540), ("剧集 试看版", ".webm", 36)]
        vids = []
        for i, (nm, ext, mb) in enumerate(names):
            path = os.path.join(base, nm + ext)
            if not os.path.exists(path):
                try:
                    with open(path, "wb") as f:
                        f.write(b"\0" * 4096)
                except OSError:
                    pass
            v = Video(path, nm, base, ext, mb * 1048576, 0, dur=618 - i * 40)
            vids.append(v)
        self.library.videos = vids
        self.library._reindex()
        self.library.favs = [vids[1].path]
        self.library.recent = [vids[2].path]
        self.library.pos = {vids[2].path: {"pos": 300.0, "dur": 538.0, "t": 0}}
