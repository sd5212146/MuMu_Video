#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""libmpv 进程内播放器(软件渲染取帧)。

为什么不用 mu_music 那套「mpv 子进程 + JSON IPC」:
  本机(RG34xxSP / Allwinner H616)是内核 4.9 纯 fbdev 环境 —— 无 /dev/dri、
  无 /sys/class/drm、无 X11、无 Wayland,SDL 只有 mali/offscreen/dummy 三个驱动。
  mpv 子进程要显示画面就必须自己开窗口,而它与我们的 SDL 应用会互抢 /dev/fb0,
  谁后画谁覆盖,做不出「视频 + 统一 UI」的叠加。
  所以改成把 mpv 嵌进本进程:vo=libmpv + MPV_RENDER_API_TYPE_SW,
  每帧让 mpv 直接把视频(含字幕、含它自己的 OSD)渲染进一块 BGRA 缓冲,
  我们把它转成 PIL 图像贴到画布上,再画自己的 UI。画面与 UI 天然合成。

实测数据(H616 4xA53@1.5GHz,设备真机):
    480p  源 -> 720x480 : 43 fps
    720p  源 -> 720x480 : 41 fps(纯 render 22.9ms,render+PIL 取帧 35.2ms)
    1080p 源 -> 720x480 : 26 fps(瓶颈是软解,不是 render)
  本机无用户态硬解库(cedar_dev 在但没有 libvdecoder),所以只能软解。

⚠ 三个必须照做的坑(全部实测踩过,详见 NOTES.md):
  1. libmpv 依赖 libpangoft2,而系统 libfontconfig.so.1 软链指向缺
     FcWeightFromOpenTypeDouble 的旧版 → 直接 dlopen 会失败。
     必须先按全路径 RTLD_GLOBAL 预加载新版 fontconfig(见 _preload_fontconfig)。
  2. MPV_RENDER_PARAM_* 的枚举值在不同 mpv 版本里**不一样**(本机 0.34 是
     SW_SIZE=17…,而上游新版是 10…)。写死会直接段错误。所以优先从
     /usr/include/mpv/render.h 解析,解析不到才用与本机匹配的备用表。
  3. mpv_command 的 char** 参数数组**必须以 NULL 结尾**。少一格不会报错,
     而是过一会儿随机 SIGSEGV(实测在第二次 create 实例时崩)。见 _cmd()。
  4. 销毁顺序必须是 set_update_callback(None) → render_context_free →
     terminate_destroy。跳过 render_context_free 会 SIGABRT。见 kill()。
"""
import ctypes
import json
import os
import time

from . import config

# 与本机 libmpv 0.34.1 的 render.h 一致的备用枚举值(解析不到头文件时用)
_FALLBACK_PARAMS = {
    "MPV_RENDER_PARAM_INVALID": 0,
    "MPV_RENDER_PARAM_API_TYPE": 1,
    "MPV_RENDER_PARAM_ADVANCED_CONTROL": 10,
    "MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME": 12,
    "MPV_RENDER_PARAM_SW_SIZE": 17,
    "MPV_RENDER_PARAM_SW_FORMAT": 18,
    "MPV_RENDER_PARAM_SW_STRIDE": 19,
    "MPV_RENDER_PARAM_SW_POINTER": 20,
}
_RENDER_H = ("/usr/include/mpv/render.h", "/usr/local/include/mpv/render.h")
_CLIENT_H = ("/usr/include/mpv/client.h", "/usr/local/include/mpv/client.h")

# mpv 上游 MPV_EVENT_* 的备用值(仅当头文件找不到时用)
_FALLBACK_EVENTS = {
    "MPV_EVENT_FILE_LOADED": 8,
    "MPV_EVENT_END_FILE": 7,
    "MPV_EVENT_PLAYBACK_RESTART": 25,
    "MPV_EVENT_START_FILE": 6,
    "MPV_EVENT_IDLE": 11,
}
# ⚠ 不要凭记忆写:本机 client.h 实测 EOF=0、STOP=2、QUIT=3、ERROR=4、
# REDIRECT=5(新版 mpv 把 ERROR 排到了后面)。写错会把切文件当成播完,
# 连环跳到队列尾。能解析一定要解析。
_FALLBACK_END_REASON = {
    "MPV_END_FILE_REASON_EOF": 0,
    "MPV_END_FILE_REASON_STOP": 2,
    "MPV_END_FILE_REASON_QUIT": 3,
    "MPV_END_FILE_REASON_ERROR": 4,
    "MPV_END_FILE_REASON_REDIRECT": 5,
}


class _MpvEvent(ctypes.Structure):
    """struct mpv_event。用 Structure 而不是手算偏移,让 ctypes 处理对齐。"""
    _fields_ = [("event", ctypes.c_int),
                ("error", ctypes.c_char_p),
                ("reply_userdata", ctypes.c_int64),
                ("data", ctypes.c_void_p)]


def _event_map(logger=None):
    """从 client.h 解析 MPV_EVENT_* 的真实数值。
    ⚠ 这些编号在不同 mpv 版本里变过,写死会把 LOG_MESSAGE 当成 FILE_LOADED,
    续播定位就会错乱。能解析一定要解析。"""
    out = dict(_FALLBACK_EVENTS)
    for path in _CLIENT_H:
        if not os.path.exists(path):
            continue
        try:
            import re
            src = open(path, "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"typedef enum mpv_event_id\s*\{(.*?)\}\s*mpv_event_id;",
                          src, re.S)
            if not m:
                continue
            found = dict((n, int(v)) for n, v in
                         re.findall(r"(MPV_EVENT_\w+)\s*=\s*(\d+)", m.group(1)))
            if found:
                out.update(found)
                if logger:
                    logger.log("client.h 事件: FILE_LOADED=%s END_FILE=%s RESTART=%s" % (
                        found.get("MPV_EVENT_FILE_LOADED"),
                        found.get("MPV_EVENT_END_FILE"),
                        found.get("MPV_EVENT_PLAYBACK_RESTART")))
            return out, path
        except Exception as e:
            if logger:
                logger.error("解析 client.h 失败", e)
            break
    return out, None


def _reason_map(logger=None):
    """从 client.h 解析 MPV_END_FILE_REASON_* 的真实数值。
    ⚠ 本机实测 EOF=0、STOP=2,与常见资料写的 1 不同 —— 写死会把
    切文件当成播完。"""
    out = dict(_FALLBACK_END_REASON)
    for path in _CLIENT_H:
        if not os.path.exists(path):
            continue
        try:
            import re
            src = open(path, "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"typedef enum mpv_end_file_reason\s*\{(.*?)\}\s*"
                          r"mpv_end_file_reason;", src, re.S)
            if not m:
                continue
            found = dict((n, int(v)) for n, v in
                         re.findall(r"(MPV_END_FILE_REASON_\w+)\s*=\s*(\d+)",
                                    m.group(1)))
            if found:
                out.update(found)
                if logger:
                    logger.log("client.h end-file: EOF=%s STOP=%s" % (
                        found.get("MPV_END_FILE_REASON_EOF"),
                        found.get("MPV_END_FILE_REASON_STOP")))
            break
        except Exception as e:
            if logger:
                logger.error("解析 end-file 枚举失败", e)
            break
    return out


def _preload_fontconfig(logger=None):
    """绕开 fontconfig/pango 的 ABI 错配。返回说明文字或 None。"""
    def say(m):
        if logger:
            logger.log(m)
    for p in config.FONTCONFIG_CANDIDATES:
        if not os.path.exists(p):
            continue
        try:
            ctypes.CDLL(p, mode=ctypes.RTLD_GLOBAL)
            say("预加载 fontconfig: %s" % p)
            return p
        except OSError as e:
            say("预加载 %s 失败: %r" % (p, e))
    return None


def _load_libmpv(logger=None):
    """定位并加载 libmpv。返回 (handle, 路径) 或 (None, 原因)。"""
    _preload_fontconfig(logger)
    for cand in config.LIBMPV_CANDIDATES:
        try:
            lib = ctypes.CDLL(cand)
            if hasattr(lib, "mpv_render_context_render"):
                return lib, cand
        except OSError:
            continue
    return None, "libmpv 未找到或不含渲染 API"


def _param_map(logger=None):
    """从 render.h 解析 MPV_RENDER_PARAM_* 的真实数值(别信记忆里的枚举值)。"""
    out = dict(_FALLBACK_PARAMS)
    for path in _RENDER_H:
        if not os.path.exists(path):
            continue
        try:
            import re
            src = open(path, "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"typedef enum mpv_render_param_type\s*\{(.*?)\}\s*mpv_render_param_type;",
                          src, re.S)
            if not m:
                continue
            found = dict((n, int(v)) for n, v in
                         re.findall(r"(MPV_RENDER_PARAM_\w+)\s*=\s*(\d+)", m.group(1)))
            if found:
                out.update(found)
                if logger:
                    logger.log("render.h 枚举: SW_SIZE=%s SW_POINTER=%s ADV=%s" % (
                        found.get("MPV_RENDER_PARAM_SW_SIZE"),
                        found.get("MPV_RENDER_PARAM_SW_POINTER"),
                        found.get("MPV_RENDER_PARAM_ADVANCED_CONTROL")))
            return out, path
        except Exception as e:
            if logger:
                logger.error("解析 render.h 失败", e)
            break
    return out, None


class _RP(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("data", ctypes.c_void_p)]


class _SZ(ctypes.Structure):
    _fields_ = [("w", ctypes.c_int), ("h", ctypes.c_int)]


class LibmpvPlayer:
    """一个常驻的 libmpv 实例。render_frame() 必须在创建它的线程调用。"""

    def __init__(self, volume=70, logger=None, hwdec="no"):
        self.log = logger
        # self.volume 走用户刻度 0-100(界面/settings 同一套数),
        # 送 mpv 的 0-130 由 config.vol_to_engine 换算,别在这里夹 130。
        self.volume = max(0, min(config.VOL_MAX, int(volume)))
        # 用户设的是友好模式(auto/hw/no),映射到 mpv 的 hwdec 字符串。
        # 已是 mpv 值(如 rkmpp-copy)则直接用。
        self.hwdec_mode = hwdec or "auto"
        self.hwdec = config.HWDEC_MAP.get(self.hwdec_mode, self.hwdec_mode or "auto")
        self.lib = None
        self.h = None            # mpv_handle
        self.ctx = None          # mpv_render_context
        self.E = None
        self.ok = False
        self.err = ""
        self._buf = None
        self._bw = self._bh = 0
        self._rp = None
        self._seek_at = None
        self._seek_deadline = 0.0
        self._file_loaded = False
        self._loaded = False      # 是否已请求装载文件(空载时不白烧 render)
        self._has_frame = False   # render API 已报过 FRAME 标志(首帧已出)
        self._paused = False      # 本地记录的暂停意图(不信 mpv 回读)
        self._events = []
        self.EV = dict(_FALLBACK_EVENTS)   # start() 里会用 client.h 解析值覆盖
        self.REASON = dict(_FALLBACK_END_REASON)
        self._tracks_cache = None
        self._tracks_t = 0.0
        self.last_probe = {}

    # ---- 生命周期 ----
    def start(self, audio=True):
        lib, info = _load_libmpv(self.log)
        if lib is None:
            self.err = info
            return False, info
        self.lib = lib
        E, hdr = _param_map(self.log)
        self.E = E
        EV, ehdr = _event_map(self.log)
        self.EV = EV
        self.REASON = _reason_map(self.log)
        for name in ("MPV_RENDER_PARAM_SW_SIZE", "MPV_RENDER_PARAM_API_TYPE"):
            if name not in E:
                self.err = "render 枚举缺失 %s" % name
                return False, self.err
        self._bind()

        h = lib.mpv_create()
        if not h:
            self.err = "mpv_create 返回 NULL"
            return False, self.err
        self.h = h
        rejected = []
        opts = [
            ("vo", "libmpv"),
            ("terminal", "no"),
            ("msg-level", "all=no"),
            ("really-quiet", "yes"),
            ("ytdl", "no"),                    # 掌机不播在线,省得加载 lua 脚本
            ("load-scripts", "no"),
            ("osc", "no"),
            ("keep-open", "yes"),      # 播完停在最后一帧,由我们决定下一集/停住
            # ⚠ libmpv 下 idle 必须是 yes:设成 no 时 mpv_set_option_string
            #   会返回 0(看起来接受),直到 mpv_initialize 才报 -4
            #   MPV_ERROR_OPTION_FORMAT。libmpv 要求宿主自己管生命周期,
            #   不允许播放器自行终止。设备实测定位。
            ("idle", "yes"),
            ("force-window", "no"),
            ("osd-level", "0"),                # UI 由我们画,别把 mpv 的进度条烧进帧
            ("volume", str(config.vol_to_engine(self.volume))),
            ("volume-max", str(config.VOL_ENGINE_MAX)),
            ("hwdec", self.hwdec),
            ("sub-auto", "fuzzy"),
            ("sub-file-paths", ":".join(config.SUB_DIR_NAMES)),
            ("sub-ass-override", "force"),
            ("sub-forced-only", "no"),
            ("audio-channels", "stereo"),
            # 把送给声卡的采样率钉死在 48k,避开切文件时 codec PLL 重锁
            # (mu_music 实测:这是切歌后刺啦 1-2 秒的真因)。子选项名是 srate,
            # 写成 rate 会 Fatal。
            ("af", "format:srate=%d" % config.OUTPUT_RATE),
            # 加大音频总缓冲(默认~0.2s):软解 1080p 时 CPU 尖峰会短暂饿死
            # 音频线程,缓冲太小就 underrun 爆音。0.5s 缓冲多担一点延迟换不爆音。
            ("audio-buffer", "0.5"),
            # 解码跟不上时丢显示帧保音频同步(治“图像不同步、不满帧”):
            # 不丢帧的话画面会越滞后越多。
            ("framedrop", "vo"),
            # 软解提速:跳过非参考帧环路滤波 + 用更快的解码路径 + 缩放到屏
            # 用便宜的 bilinear(默认 bicubic 在 1080p→640×480 时很费)。
            ("vd-lavc-skiploopfilter", "nonref"),
            ("vd-lavc-fast", "yes"),
            ("sws-scaler", "bilinear"),
            ("demuxer-readahead-secs", "5"),
            ("demuxer-max-bytes", "20M"),
            ("video-sync", "audio" if audio else "desync"),
        ]
        if not audio:
            opts.append(("ao", "null"))
        else:
            opts.append(("ao", "alsa"))
        for k, v in opts:
            r = lib.mpv_set_option_string(h, k.encode(), str(v).encode())
            if r < 0:
                rejected.append("%s=%s(%s)" % (k, v, lib.mpv_error_string(r).decode()))
        if rejected and self.log:
            self.log.log("libmpv 拒收选项: %s" % ",".join(rejected))
        r = lib.mpv_initialize(h)
        if r < 0:
            self.err = "mpv_initialize: %s%s" % (
                lib.mpv_error_string(r).decode(),
                ("  被拒选项: " + ",".join(rejected)) if rejected else "")
            # ⚠ 失败也必须销毁。设备实测:漏一个 initialize 失败的 handle
            #   不销毁,后面再建一个实例就会崩(诊断脚本里就是这么断的)。
            try:
                lib.mpv_terminate_destroy(h)
            except Exception:
                pass
            self.h = None
            return False, self.err

        self.ctx = ctypes.c_void_p()
        api = ctypes.c_char_p(b"sw")
        adv = ctypes.c_int(0)
        p = (_RP * 2)(
            _RP(E["MPV_RENDER_PARAM_API_TYPE"], ctypes.cast(api, ctypes.c_void_p)),
            _RP(E["MPV_RENDER_PARAM_ADVANCED_CONTROL"],
                ctypes.cast(ctypes.byref(adv), ctypes.c_void_p)))
        self._adv = adv
        rc = lib.mpv_render_context_create(ctypes.byref(self.ctx), h, p)
        if rc < 0:
            self.err = "render_context_create(sw): %s" % lib.mpv_error_string(rc).decode()
            try:
                lib.mpv_terminate_destroy(h)
            except Exception:
                pass
            self.h = None
            self.ctx = None
            return False, self.err
        self._adv_keep = adv
        self.ok = True
        if self.log:
            self.log.log("libmpv 就绪 (%s, 头文件=%s)" % (info, hdr or "内置表"))
        return True, info

    def _bind(self):
        lib, c = self.lib, ctypes
        lib.mpv_create.restype = c.c_void_p
        lib.mpv_error_string.restype = c.c_char_p
        lib.mpv_initialize.argtypes = [c.c_void_p]
        lib.mpv_set_option_string.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p]
        lib.mpv_command.argtypes = [c.c_void_p, c.POINTER(c.c_char_p)]
        lib.mpv_render_context_create.argtypes = [c.POINTER(c.c_void_p), c.c_void_p,
                                                  c.POINTER(_RP)]
        lib.mpv_render_context_render.argtypes = [c.c_void_p, c.POINTER(_RP)]
        lib.mpv_render_context_update.restype = c.c_uint64
        lib.mpv_render_context_update.argtypes = [c.c_void_p]
        lib.mpv_render_context_free.argtypes = [c.c_void_p]
        lib.mpv_render_context_set_update_callback.argtypes = [c.c_void_p, c.c_void_p, c.c_void_p]
        # mpv_get_property_string 必须按 c_void_p 接,拿到的是裸指针;
        # 写成 c_char_p 会让 ctypes 自动转 bytes,指针丢失且无法安全 free。
        lib.mpv_get_property_string.restype = c.c_void_p
        lib.mpv_get_property_string.argtypes = [c.c_void_p, c.c_char_p]
        lib.mpv_set_property_string.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p]
        lib.mpv_terminate_destroy.argtypes = [c.c_void_p]
        lib.mpv_wait_event.restype = c.c_void_p
        lib.mpv_wait_event.argtypes = [c.c_void_p, c.c_double]
        lib.mpv_free.argtypes = [c.c_void_p]

    def kill(self):
        """销毁顺序不能错:摘回调 → free context → destroy handle。"""
        lib = self.lib
        if lib is None:
            return
        try:
            if self.ctx:
                lib.mpv_render_context_set_update_callback(self.ctx, None, None)
                lib.mpv_render_context_free(self.ctx)
        except Exception as e:
            if self.log:
                self.log.error("free render ctx", e)
        self.ctx = None
        try:
            if self.h:
                lib.mpv_terminate_destroy(self.h)
        except Exception as e:
            if self.log:
                self.log.error("terminate mpv", e)
        self.h = None
        self.ok = False

    # ---- 基础调用 ----
    def _cmd(self, *args):
        """mpv_command。⚠ 数组必须以 NULL 结尾,否则随机 SIGSEGV。"""
        if not self.h:
            return -1
        n = len(args)
        arr = (ctypes.c_char_p * (n + 1))()
        for i, a in enumerate(args):
            arr[i] = a.encode("utf-8") if isinstance(a, str) else a
        arr[n] = None
        return self.lib.mpv_command(self.h, arr)

    def _set(self, name, value):
        if not self.h:
            return -1
        return self.lib.mpv_set_property_string(
            self.h, name.encode(), str(value).encode())

    def _get(self, name):
        if not self.h:
            return None
        # ⚠ restype 必须是 c_void_p,不能是 c_char_p!
        #   c_char_p 会让 ctypes 把指针转成 Python bytes 并复制一份,
        #   原指针就丢了;此时再把那个 bytes 交给 mpv_free() 等于
        #   free 一块 Python 缓冲区 → talloc canary 断言直接 abort
        #   (设备实测:../ta/ta.c:293: Assertion `h->canary == CANARY' failed)。
        p = self.lib.mpv_get_property_string(self.h, name.encode())
        if not p:
            return None
        try:
            return ctypes.string_at(p).decode("utf-8", "ignore")
        finally:
            # mpv_get_property_string 返回的字符串必须交回 mpv_free,
            # 不释放就是每帧漏一点(心跳+probe 每秒要读十几个属性)。
            try:
                self.lib.mpv_free(p)
            except Exception:
                pass

    def _getf(self, name, default=0.0):
        v = self._get(name)
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    # ---- 事件 ----
    def pump_events(self):
        """非阻塞收一轮事件,并处理挂起的续播定位。
        libmpv 默认就投递所有事件,不需要 mpv_request_event。"""
        if not self.h:
            return
        wait = self.lib.mpv_wait_event
        for _ in range(32):
            ev = wait(self.h, 0)
            if not ev:
                break
            try:
                # ⚠ mpv_event.event 是 C 枚举 = 4 字节 int,不是 int64!
                #   按 c_int64 读会把后面的 error 指针低 32 位一起读进来,
                #   得到的永远是垃圾值 → file-loaded 永不置位 → 续播 seek 不发。
                # ⚠ 必须拿结构体快照!`.contents` 只是绑定同一块内存、
                #   不是复制。mpv 会在后续 wait_event 时复用该缓冲,
                #   回头再读 pe.data 就是悬垂指针 → SIGSEGV
                #   (只读第一个 int 时侥幸不碰,读 data 字段就爆)。
                pe = _MpvEvent.from_buffer_copy(
                    (ctypes.c_char * ctypes.sizeof(_MpvEvent)).from_address(ev))
                eid = pe.event
            except Exception:
                break
            if eid == 0:          # MPV_EVENT_NONE:本轮事件已取完
                break
            EV = self.EV
            if eid == EV.get("MPV_EVENT_FILE_LOADED", -1):
                self._file_loaded = True
                self._events.append("file-loaded")
            elif eid == EV.get("MPV_EVENT_PLAYBACK_RESTART", -2):
                self._file_loaded = True
            elif eid == EV.get("MPV_EVENT_END_FILE", -3):
                # ⚠ 不去读 mpv_event_end_file 的 data 指针!设备实测:
                #   同一实例第 2 次 loadfile replace 后解引用那个指针会
                #   SIGSEGV(退出码 139)。而 END_FILE 本来也区分不了
                #   “自然播完”与“被切文件打断”,所以一律只记个标记,
                #   判播完改由 eof-reached 属性负责(见 is_finished)。
                self._events.append("end-file-raw")
        self._maybe_pending_seek()

    def _maybe_pending_seek(self):
        """等文件装载完再定位:loadfile 后立刻 seek 会被 playback-restart 抹掉
        (mu_music 实测停在 1.2s 而不是请求的 30s)。"""
        if self._seek_at is None:
            return
        if not self._file_loaded:
            if time.time() >= self._seek_deadline:
                # 没等到事件就退一步:能读到走带位置说明已装载完
                if self._get("time-pos") is None:
                    self._seek_at = None
                    return
            else:
                return
        val, self._seek_at = self._seek_at, None
        dur = self._getf("duration", 0.0)
        if dur > 2.0 and val >= dur - 1.0:
            # 断点几乎在片尾(文件被替换过/上次读到脏数据)——从头放
            if self.log:
                self.log.log("断点 %.1fs 超出时长 %.1fs,改为从头播" % (val, dur))
            return
        self.seek_to(val)

    # ---- 播放控制 ----
    def load(self, path, start_at=None, play=True):
        if not self.ok:
            return False
        self._file_loaded = False
        self._has_frame = False
        self._events = []
        self._tracks_cache = None
        r = self._cmd("loadfile", path, "replace")
        self._loaded = True
        if r < 0 and self.log:
            self.log.error("loadfile rc=%d %s" % (r, path))
        # mpv 的 loadfile 默认就起播,play=False 时必须显式按下去
        # (否则唤醒后“待机前本来就是暂停”会变成刚醒就出声)
        self.set_pause(not play)
        if start_at and start_at > 1.0:
            self._seek_at = float(start_at)
            self._seek_deadline = time.time() + 4.0
        else:
            self._seek_at = None
        return r >= 0

    def set_pause(self, val):
        """暂停/继续。
        ⚠ 返回值统一表示“**现在是否在播放**”(即 not val),不是“是否暂停”。
        上一轮这里返回了 want(是否暂停),而调用方 `self._playing = toggle()`
        把它当播放标志用 → 按暂停后 _playing 反而变 True →
        自愈逻辑认为“该播却没播”→ 主动恢复播放(用户报的“暂停不住”)。
        """
        want = bool(val)
        self._paused = want
        self._set("pause", "yes" if want else "no")
        if self._get("pause") == "yes" and not want:
            self._set("pause", "no")
        elif self._get("pause") != "yes" and want:
            self._set("pause", "yes")
        return not want

    def toggle(self):
        """翻转暂停态,返回“现在是否在播放”。
        ⚠ 不能写成 `cur = self._get("pause") == "yes"; set(not cur)` ——
        频繁切换时读回来的就是旧值,翻转结果会与用户按的方向相反。"""
        return self.set_pause(not self._paused)

    def stop(self):
        self._cmd("stop")
        self._file_loaded = False
        self._loaded = False

    def seek_to(self, seconds):
        self._cmd("seek", "%.3f" % max(0.0, float(seconds)), "absolute", "exact")

    def seek_rel(self, delta):
        self._cmd("seek", "%+.3f" % float(delta), "relative", "exact")

    def set_volume(self, v):
        """v 是用户刻度 0-100;返回存下的用户刻度(不是 mpv 刻度)。"""
        self.volume = max(0, min(config.VOL_MAX, int(v)))
        self._set("volume", config.vol_to_engine(self.volume))
        return self.volume

    def set_mute(self, val):
        """静音开关(与 volume 独立)。返回是否真的写进去 —— 调用方要拿它
        决定能不能接着去开 ALSA 通路(没静音就开通路 = 漏音)。"""
        return self._set("mute", "yes" if val else "no") >= 0

    def set_hwdec(self, mode):
        """运行时切换解码方式。mode 是友好值(auto/hw/no);mpv 支持热改 hwdec,
        会从当前解码器重建。返回 mpv 实际生效值。"""
        self.hwdec_mode = mode
        val = config.HWDEC_MAP.get(mode, mode)
        self.hwdec = val
        self._set("hwdec", val)
        return val

    def set_speed(self, s):
        """倍速。⚠ mpv_set_property_string 失败是静默的,必须读回确认。"""
        want = float(s)
        rc = self._set("speed", "%.3f" % want)
        got = self._getf("speed", -1.0)
        if rc != 0 or abs(got - want) > 0.02:
            # 退回 command 通道再试一次
            self._cmd("set_property", "speed", "%.3f" % want)
            got = self._getf("speed", -1.0)
        if abs(got - want) > 0.02:
            if self.log:
                self.log.log("倍速未生效 want=%.2f got=%.2f rc=%s" % (want, got, rc))
        return rc

    def set_aspect(self, mode, panscan=0.0):
        """keep=保持比例加黑边 / fill=铺满裁边 / stretch=拉伸填满 /
        4:3、16:9 等 = 强制显示比例。"""
        if mode == "fill":
            self._set("keepaspect", "yes")
            self._set("panscan", "1.0")
            self._set("video-aspect-override", "-1")
        elif mode == "stretch":
            self._set("keepaspect", "no")
            self._set("panscan", "0")
            self._set("video-aspect-override", "-1")
        elif mode in ("4:3", "16:9", "2.35:1", "2.39:1", "1:1"):
            self._set("keepaspect", "yes")
            self._set("panscan", str(panscan))
            w, h = mode.split(":")
            self._set("video-aspect-override", "%.4f" % (float(w) / float(h)))
        else:                                   # keep
            self._set("keepaspect", "yes")
            self._set("panscan", str(panscan))
            self._set("video-aspect-override", "-1")

    # ---- 状态 ----
    def probe(self):
        """一次取回主循环要用的全部状态。
        ⚠ 末尾必须推一下 _maybe_pending_seek:挂起的续播定位不能只靠
        pump_events(),否则没人收事件时 seek 永远不发(设备实测:
        带断点装载后位置停在 1.12s 而不是请求的 7.5s)。"""
        if not self.ok:
            return None
        p = {
            "pos": self._getf("time-pos"),
            "dur": self._getf("duration"),
            "paused": self._get("pause") == "yes",
            "eof": self._get("eof-reached") == "yes",
            "idle": self._get("idle-active") == "yes",
            "cache": self._getf("cache-used", 0.0),
        }
        self.last_probe = p
        self._maybe_pending_seek()
        return p

    def loaded(self):
        """是否已有文件装载。优先吃 probe() 的快照,避免每帧多一次属性查询。"""
        if "idle" in self.last_probe:
            return not self.last_probe["idle"]
        return self._loaded and not self.idle()

    def idle(self):
        return self._get("idle-active") == "yes"

    def is_finished(self):
        """是否自然播完。
        ⚠ 只用 eof-reached 属性,不用 END_FILE 事件:
          · loadfile replace 会让 mpv 为被替换的旧文件发 END_FILE,
            把它当播完就会连环跳集(mu_music 踩过的坑);
          · 而 END_FILE 的 data 指针在第二次 loadfile 后解引用会段错误
            (设备实测),根本读不到 reason。
        eof-reached 是 mpv 维护的真实状态,切文件后会自动回 no,既安全又可靠。
        调用方(app._watch_eof)还要再做三重保护。
        """
        # END_FILE 相关标记一律清掉,不堆队列
        if any(e.startswith("end-file") for e in self._events):
            self._events = [e for e in self._events
                            if not e.startswith("end-file")]
        if self._get("eof-reached") == "yes":
            return True, "eof-reached"
        return False, ""

    def video_params(self):
        """返回 (宽, 高, 显示比例)。用于信息面板与缩略图布局。"""
        v = self._get("video-params")
        if not v:
            return 0, 0, 0.0
        try:
            d = json.loads(v)
            w = int(d.get("w") or 0)
            h = int(d.get("h") or 0)
            ar = float(d.get("aspect") or 0.0)
            return w, h, ar
        except Exception:
            return 0, 0, 0.0

    def _tracks(self):
        if self._tracks_cache is not None and time.time() - self._tracks_t < 1.0:
            return self._tracks_cache
        v = self._get("track-list")
        try:
            lst = json.loads(v) if v else []
        except ValueError:
            lst = []
        self._tracks_cache = lst
        self._tracks_t = time.time()
        return lst

    def tracks(self, kind):
        out = []
        for t in self._tracks():
            if t.get("type") != kind:
                continue
            out.append({
                "id": t.get("id"),
                "selected": bool(t.get("selected")),
                "title": t.get("title") or "",
                "lang": t.get("lang") or "",
                "codec": t.get("codec") or "",
                "profile": t.get("profile") or "",
                "external": bool(t.get("external")),
                "default": bool(t.get("default")),
                "forced": bool(t.get("forced")),
            })
        return out

    def sub_tracks(self):
        return self.tracks("sub")

    def audio_tracks(self):
        return self.tracks("audio")

    def video_tracks(self):
        return self.tracks("video")

    def select_track(self, tid):
        """按 id 选中轨道:先查它的类型,再分派到 sid / aid / vid。"""
        kind = next((t.get("type") for t in self._tracks()
                     if t.get("id") == tid), None)
        if kind == "sub":
            return self.set_sub(tid)
        if kind == "audio":
            return self.set_audio(tid)
        if kind == "video":
            self._tracks_cache = None
            return self._set("vid", str(tid))
        return -1

    def set_sub(self, tid):
        """tid 为 None 表示关闭字幕。"""
        self._tracks_cache = None
        return self._set("sid", "no" if tid is None else str(tid))

    def set_audio(self, tid):
        self._tracks_cache = None
        return self._set("aid", str(tid))

    def cycle_sub(self):
        subs = self.sub_tracks()
        if not subs:
            return None
        cur = next((t["id"] for t in subs if t["selected"]), None)
        ids = [t["id"] for t in subs]
        nxt = "no"
        if cur is not None:
            i = ids.index(cur) if cur in ids else -1
            nxt = ids[i + 1] if i + 1 < len(ids) else "no"
        elif not any(t.get("default") for t in subs):
            nxt = ids[0]
        self._tracks_cache = None
        self._set("sid", str(nxt))
        return nxt

    def cycle_audio(self):
        auds = self.audio_tracks()
        if len(auds) < 2:
            return None
        cur = next((t["id"] for t in auds if t["selected"]), None)
        ids = [t["id"] for t in auds]
        i = ids.index(cur) if cur in ids else 0
        nxt = ids[(i + 1) % len(ids)]
        self._tracks_cache = None
        self._set("aid", str(nxt))
        return nxt

    def add_subtitle(self, path):
        """sub-add 在本机返回 NOT_SUPPORTED(-12),所以优先走它,
        失败再退回设 sub-file 属性。"""
        r = self._cmd("sub-add", path)
        if r >= 0:
            self._tracks_cache = None
            return True
        r2 = self._set("sub-file", path)
        self._tracks_cache = None
        return r2 >= 0

    def set_sub_visible(self, v):
        self._set("sub-visibility", "yes" if v else "no")

    def set_sub_scale(self, pct):
        self._set("sub-scale", "%.3f" % (float(pct) / 100.0))

    def set_sub_delay(self, sec):
        self._set("sub-delay", "%.3f" % float(sec))

    def set_sub_pos(self, pct):
        self._set("sub-pos", "%.2f" % float(pct))

    def chapter_count(self):
        try:
            return int(self._get("chapters") or 0)
        except ValueError:
            return 0

    def codec_info(self):
        """返回 (视频编码, 音频编码) 文本,给小窗模式的参数面板用。"""
        vc = ac = ""
        for t in self._tracks():
            if t.get("type") == "video" and not vc:
                vc = " ".join([x for x in (t.get("codec"), t.get("profile")) if x])
            elif t.get("type") == "audio" and not ac and t.get("selected"):
                ac = " ".join([x for x in (t.get("codec"), t.get("profile")) if x])
        if not ac:
            ac = next((t.get("codec") for t in self._tracks()
                       if t.get("type") == "audio"), "") or ""
        return (vc or "—").strip(), (ac or "—").strip()

    def goto_chapter(self, idx):
        self._cmd("set_property", "chapter", str(int(idx)))

    # ---- 取帧(核心) ----
    def render_frame(self, w, h, out_mode="RGB"):
        """渲染最新一帧到 (w,h) 的 BGRA 缓冲并返回 PIL Image。
        返回 None 表示当前没有可显示画面(空载/失败)。
        ⚠ 只能在本对象 start() 的线程调用。"""
        if not self.ok:
            return None
        from PIL import Image
        # 缓冲按尺寸复用;每帧新建 1.4MB ctypes 数组是明显浪费
        if self._buf is None or self._bw != w or self._bh != h:
            self._buf = (ctypes.c_ubyte * (w * h * 4))()
            self._bw, self._bh = w, h
            self._sz = _SZ(w, h)
            self._stride = ctypes.c_int(w * 4)
            self._fmt = ctypes.c_char_p(b"bgra")
            # ⚠ advanced control 下 render 默认会**阻塞到目标时间**才返回。
            #   不显式置 0 的话主线程就卡在 mpv_render_context_render 里,
            #   按键没人处理 —— 就是“按快了会卡住一会儿、过阵子又自己
            #   好了”的真因(设备实测)。节流交给上层的 _sleep_frame。
            self._noblock = ctypes.c_int(0)
            E = self.E
            self._rp = (_RP * 6)(
                _RP(E["MPV_RENDER_PARAM_SW_SIZE"],
                    ctypes.cast(ctypes.byref(self._sz), ctypes.c_void_p)),
                _RP(E["MPV_RENDER_PARAM_SW_FORMAT"],
                    ctypes.cast(self._fmt, ctypes.c_void_p)),
                _RP(E["MPV_RENDER_PARAM_SW_STRIDE"],
                    ctypes.cast(ctypes.byref(self._stride), ctypes.c_void_p)),
                _RP(E["MPV_RENDER_PARAM_SW_POINTER"],
                    ctypes.cast(self._buf, ctypes.c_void_p)),
                _RP(E["MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME"],
                    ctypes.cast(ctypes.byref(self._noblock), ctypes.c_void_p)),
                _RP(E.get("MPV_RENDER_PARAM_INVALID", 0), None))
        if not self._loaded:
            # 空载时 render 只会白烧 CPU 并给出一帧无意义内容
            return None
        # 首帧未出时不渲染:libmpv 此时给的是零缓冲(黑图),小窗会显示一块黑+播放圈。
        # 用 render API 的 update 标志(MPV_RENDER_UPDATE_FRAME=1)判断有没有帧,
        # 出过首帧后不再查(直接重绘当前帧)。
        if not self._has_frame:
            try:
                if not (self.lib.mpv_render_context_update(self.ctx) & 1):
                    return None
            except Exception:
                pass
            self._has_frame = True
        rc = self.lib.mpv_render_context_render(self.ctx, self._rp)
        if rc < 0:
            return None
        # frombuffer 不拷贝,紧接着 convert("RGB") 才产生独立副本。
        # 用 frombytes 会多拷一次 1.38MB(实测差 ~3ms/帧)。
        img = Image.frombuffer("RGBA", (w, h), self._buf,
                               "raw", "BGRA", w * 4, 1)
        if out_mode != "RGBA":
            img = img.convert(out_mode)
        return img

    def alive(self):
        return bool(self.ok and self.h)
