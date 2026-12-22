#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""core/tplayer.py — H700 硬解播放器(全志 libtplayer 中间件,进程内 ctypes 驱动)。

为什么用 TPlayer(全志中间件)而不是手搜 libvdecoder:
  手搜方案 demux/seek/暂停/续播/音画同步全要自己造,做不好(见 notes §9.0)。
  libtplayer 内含 xplayer(demux+时钟)+ libvdecoder(VE 硬解)+ TSoundDevice(ALSA),
  一个 TPlayerCreate 就拿到完整播放器,我们只负责把帧贴上 SDL。

帧输出:
  TPLAYER_NOTIFY_VIDEO_FRAME(=11) 回调携带 VideoPicData(NV21, Y=pData0, UV=pData1)。
  源码 exp/ref_tlayer_ctrl.c:788 证实 __LayerQueueBuffer **每帧无条件回调**,
  与 disp 层是否显示无关 → 所以 SetVideoDisplay(false) 关掉硬件叠加层后照样出帧。

⚠ 三个照做的坑:
  1. TPlayerCreate 内部会立刻 TSoundDeviceCreate 打开 ALSA —— 声卡被 dmenu 占着时
     Create 直接返回 NULL(ssh 直跑复现过)。正式使用时 App 前台、dmenu 已退出,无冲突。
  2. 缺 /etc/cedarx.conf 时 gpu_align_bitwidth=0 → VideoDecCompCreate assert 直接 abort。
     必须先推 A133 参考配置(exp/ref_cedarx.conf,gpu_align_bitwidth=32, vd_output_fmt=nv21)。
  3. 回调跑在 C 线程,里面绝不能做重活/抛异常 —— 只拷帧 + 置标志,全包 try。
     指针字段必须按 c_void_p 接再 string_at(c_char_p 会按 \\0 截断,画面只剩一横条)。
"""
import ctypes as C
import os
import threading
import time

LIBDIR = os.environ.get("CEDAR_LIB", "/userdata/mu_video/cedar/lib")


_FCDIR = os.environ.get("CEDAR_FC", "/userdata/mu_video/cedar/fc")

# 音量刻度:上层(app/settings/UI)一律是用户刻度 0-100,与 core.config.VOL_MAX 同源;
# TPlayer 只吃 0-40(ref_tplayer.c TPlayerSetVolume 上限)。本模块不 import config
# (probe 脚本会把它当顶层模块直接加载),所以刻度在本地声明一份。
VOL_USER_MAX = 100
VOL_TP_MAX = 40


def _ffmpeg_env():
    """ffprobe 子进程的干净环境:只给 fc(fontconfig),不继承父进程 LD_LIBRARY_PATH
    (父进程含 cedar/lib,会让 ffmpeg/ffprobe 加载错库)。"""
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = _FCDIR
    return env

# ---- TplayerNotifyAppType(inc/tplayer.h) ----
NP_PREPARED = 0
NP_COMPLETE = 1          # 自然播完
NP_SEEK_COMPLETE = 2
NP_ERROR = 3
NP_NOT_SEEKABLE = 4
NP_BUF_START = 5
NP_BUF_END = 6
NP_VSIZE = 10            # param = int[2]{w,h}
NP_VFRAME = 11           # param = VideoPicData*
NP_AFRAME = 12
NP_SFRAME = 13
NP_DVSIZE = 14           # 实际解码尺寸 param = int[2]{w,h}

# ---- TplayerVideoScaleDownType ----
SCALE_DOWN = {1: 0, 2: 1, 4: 2, 8: 3}      # 分辨率 → 枚举(0=不缩)
# ---- 倍速 ----
# ⚠ 别照 inc/tplayer.h 的 TplayerPlaySpeedType 传枚举!设备这版 libtplayer 把参数
#   当**倍速整数直接透传给 XPlayerSetSpeed**:实测传 PLAY_SPEED_1(=4) 就变成
#   4 倍速快放(心跳 20s 墙钟推了 76.6s 内容 = 3.83x,与 4 吻合)。
#   所以这里传 1/2/4/8/16。慢放(<1)没有挡位,一律回落 1x。
SPEED_INT = {1.0: 1, 2.0: 2, 4.0: 4, 8.0: 8, 16.0: 16}

# libtplayer 的 DT_NEEDED 依赖序(叶在前);进程 LD_LIBRARY_PATH 已含 cedar/lib,
# 这里按全路径 RTLD_GLOBAL 预装一遍,避免启动脚本漏设环境时 dlopen 失败。
_PRELOAD = [
    "libcdc_base.so", "libVE.so", "libMemAdapter.so", "libvideoengine.so",
    "libcdx_stream.so", "libcdx_parser.so", "libcdx_common.so",
    "libcdx_playback.so", "libcdx_base.so", "libuapi.so",
    "libvdecoder.so", "libadecoder.so", "libsubdecoder.so", "libxplayer.so",
]


class VideoPicData(C.Structure):
    """inc/tplayer.h 的 VideoPicData。指针字段用 c_void_p:
    c_char_p 会被 ctypes 转成 bytes 且按 \\0 截断(NV21 里 \\0 处处都是)。"""
    _fields_ = [
        ("nPts", C.c_int64),
        ("ePixelFormat", C.c_int),
        ("nWidth", C.c_int),
        ("nHeight", C.c_int),
        ("nLineStride", C.c_int),
        ("nTopOffset", C.c_int),
        ("nLeftOffset", C.c_int),
        ("nBottomOffset", C.c_int),
        ("nRightOffset", C.c_int),
        ("pData0", C.c_void_p),
        ("pData1", C.c_void_p),
        ("pData2", C.c_void_p),
        ("phyYBufAddr", C.c_ulong),
        ("phyCBufAddr", C.c_ulong),
        ("nLbcLossyComMod", C.c_int),
        ("bIsLossy", C.c_uint),
        ("bRcEn", C.c_uint),
    ]


class AudioPcmData(C.Structure):
    """inc/tplayer.h 的 AudioPcmData —— TPLAYER_NOTIFY_AUDIO_FRAME 携带。
    它的 samplerate 是「解码器真实输出率」,用来交叉校 xplayer 传给 ALSA 的值。"""
    _fields_ = [("pData", C.c_void_p),
                ("nSize", C.c_uint),
                ("samplerate", C.c_uint),
                ("channels", C.c_uint),
                ("accuracy", C.c_int)]


class TPlayerCtx(C.Structure):
    """inc/tplayer.h 的 TPlayerContext。**只为诊断读内部句柄**
    (mSoundCtrl → 音频缓存深度;mMediaInfo → 时长/轨道/是否可 seek)。
    字段顺序/对齐按 aarch64 自然对齐算:mMuteFlag@48、mHideSubFlag@49 →
    下一个指针跳到 56。读不出来只会少一条日志,不影响播放。"""
    _fields_ = [
        ("mXPlayer", C.c_void_p),
        ("mPlayerType", C.c_int),
        ("mUserData", C.c_void_p),
        ("mNotifier", C.c_void_p),
        ("mVolume", C.c_int),
        ("mMediaInfo", C.c_void_p),
        ("mMuteFlag", C.c_bool),
        ("mHideSubFlag", C.c_bool),
        ("mSoundCtrl", C.c_void_p),
        ("mLayerCtrl", C.c_void_p),
        ("mDeinterlace", C.c_void_p),
        ("mSubCtrl", C.c_void_p),
        ("mDebugFlag", C.c_bool),
    ]


class MediaInfoR(C.Structure):
    """inc/mediaInfo.h 的 MEDIAINFO 前段(nSubtitleStreamNum 之后就够不着了)。"""
    _fields_ = [
        ("nFileSize", C.c_int64),
        ("nDurationMs", C.c_int64),
        ("nBitrate", C.c_int),
        ("cRotation", C.c_char * 4),
        ("nFirstPts", C.c_int64),
        ("eContainerType", C.c_int),
        ("bSeekable", C.c_int),
        ("nVideoStreamNum", C.c_int),
        ("nAudioStreamNum", C.c_int),
        ("nSubtitleStreamNum", C.c_int),
    ]


# int (*)(void* pUser, int msg, int ext1, void* para)
_NOTIFY = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int, C.c_int, C.c_void_p)


def _load_lib(logger=None):
    """预装依赖 → dlopen libtplayer.so。返回 (lib, path) 或 (None, 原因)。"""
    for name in _PRELOAD:
        p = os.path.join(LIBDIR, name)
        if os.path.exists(p):
            try:
                C.CDLL(p, mode=C.RTLD_GLOBAL)
            except OSError:
                pass
    last = None
    for cand in (os.path.join(LIBDIR, "libtplayer.so"), "libtplayer.so"):
        try:
            lib = C.CDLL(cand)
            if hasattr(lib, "TPlayerCreate"):
                return lib, cand
        except OSError as e:
            last = e
    return None, "libtplayer.so 未找到: %r" % (last,)


class YUVFrame(object):
    """原始 NV21 帧(交给 SDL YUV 纹理在 GPU 转色,不在 CPU 转)。"""
    __slots__ = ("w", "h", "y", "uv", "stride")
    def __init__(self, w, h, y, uv, stride):
        self.w = w; self.h = h; self.y = y; self.uv = uv; self.stride = stride


class TPlayerPlayer:
    """与 LibmpvPlayer 同接口的 TPlayer 后端(app.py 只认这一套方法名)。
    视频帧走 SDL NV21 纹理(YUVFrame → graphic._present 的 NV21 层),音频/时钟全在 TPlayer 内部。"""

    def __init__(self, volume=70, logger=None, hwdec="no"):
        self.log = logger
        self.volume = max(0, min(VOL_USER_MAX, int(volume)))
        self.hwdec_mode = hwdec or "auto"
        self.lib = None
        self._p = None              # TPlayer*
        self.ok = False
        self.err = ""
        # app 主循环节流:mpv 靠 render 自带阻塞,TPlayer 是回调驱动 → 必须主动让出
        self.throttled = False
        self._cb_ref = None         # 保持回调对象不被 GC
        # 装载/状态
        self._src = None
        self._idle = True           # 没有装载源
        self._prepared = False      # PREPARED 已到
        self._playing = False       # 本地播放意图(TPlayerIsPlaying 为准)
        self._want_play = True      # 用户是否要求起播(未起播时 probe 一律报暂停)
        self._completed = False     # 自然播完
        self._error = 0
        self._vsize = (0, 0)
        self._pending_play = True
        self._pending_seek = 0.0
        self._ready = False         # PREPARED 已到、可以 seek/Start
        self._seek_evt = 0
        # 帧槽(回调线程写 / 主线程读)
        self._lock = threading.Lock()
        self._frame = None          # (w, h, stride, y, uv)
        self._grab = True           # 请求回调拷贝下一帧
        self._frames = 0
        self._dropped = 0
        self._last_frame_t = 0.0
        self._warned = {}
        # ---- 诊断(TP_DBG=1 时每 2s 一条 tp-diag;默认关) ----
        self._dbg = os.environ.get("TP_DBG", "0") == "1"
        self._diag_t = 0.0
        self._pos_prev = None
        self._t_prev = 0.0
        self._cb_n = 0          # 视频帧回调到达总数(与拷不拷无关)
        self._cb_t0 = 0.0
        self._cb_last = 0.0
        self._pts_prev = None
        self._dpts = 0          # 相邻两帧 nPts 差(看库自报的帧间隔)
        self._rc = {}           # API → 最后一次 rc
        self._t_load = 0.0
        # ALSA 指针采样:算出硬件真实消费速率与写入速率(frames/s)
        self._hw_prev = None
        self._ap_prev = None
        self._alsa_t = 0.0
        # 音频真实参数(来自 AUDIO_FRAME 回调或 ffprobe)与 SoundCtrlContext 修正记录
        self._a_sr = 0
        self._a_ch = 0
        self._probe_sr = 0
        self._probe_ch = 0
        self._rate_fixed = "-"
        self._sc_after = ""
        self._disp_off = False   # disp 硬件视频层已关(见 _disable_disp_layer)
        self._disp_stub = None   # no-op setEnable 回调(持引用防 GC)

    # ---------- 生命周期 ----------
    def start(self, audio=True):
        if self.ok:
            return True, "already"
        lib, info = _load_lib(self.log)
        if lib is None:
            self.err = info
            return False, info
        self.lib = lib
        self._bind()
        p = lib.TPlayerCreate(C.c_int(0))       # CEDARX_PLAYER
        if not p:
            self.err = ("TPlayerCreate 失败:声卡被占用(dmenu 常驻时会这样)"
                        "或 /etc/cedarx.conf 缺失")
            return False, self.err
        self._p = p
        # 回调必须在 SetNotifyCallback 之前备好(python 侧持有引用)
        self._cb_ref = _NOTIFY(self._on_notify)
        lib.TPlayerSetNotifyCallback(p, self._cb_ref, C.c_void_p(0))
        # 关掉字幕/视频的 disp 硬件叠加层,画面只走 SDL(真正关层见 _disable_disp_layer)
        try:
            lib.TPlayerSetVideoDisplay(p, C.c_bool(False))
            lib.TPlayerSetSubtitleDisplay(p, C.c_bool(False))
        except Exception as e:
            self._warn("vdisp", e)
        # 音量:app 侧是用户刻度 0-100,TPlayer 只吃 0-40(换算见 set_volume)
        # ⚠ 必须先把 ok 置起来:set_volume 内部靠 alive() 判断,放前面会被直接跳过
        self.ok = True
        self._disable_disp_layer()
        self.set_volume(self.volume)
        if self.log:
            self.log.log("TPlayer 就绪 (%s)" % info)
        return True, info

    def _disable_disp_layer(self):
        """关掉 TPlayer 的 disp 硬件视频层(否则它盖在 SDL 上,整层 UI 都看不见)。

        实测(设备 libtplayer.so 反汇编):
          - TPlayerSetVideoDisplay(p,0) → LayerDisplayOnoff 只把 LayerContext+11016
            的标志写 0, 不做任何硬件操作;
          - 每帧 __LayerQueueBuffer→SetLayerParam 仍会调
            mDispOutPort->setEnable(1) (mDispOutPort=LayerContext+16,
            setEnable 指针=+40), 所以那个 API 关不掉层。
        做法(同 __LayerCtrlHideVideo 偷来的路):先真调一次 setEnable(disp,0) 关掉当前层,
        再把这个 DispOutPort 实例的 setEnable 槽位换成 no-op stub → 之后每帧的
        setEnable(1) 落空, 层不会再亮。只改这一个实例的指针, 不动 .so / 别的层。"""
        if getattr(self, "_disp_off", False) or not self.alive():
            return
        try:
            ctx = C.cast(self._p, C.POINTER(TPlayerCtx)).contents
            lc = ctx.mLayerCtrl or 0
            if not lc:
                return
            disp = C.c_void_p.from_address(lc + 16).value      # mDispOutPort
            if not disp or disp < 0x400000:
                return
            slot = C.c_void_p.from_address(disp + 40)           # ->setEnable
            real = slot.value
            if not real or real < 0x400000 or real >> 48 not in (0, 0x7):
                return
            proto = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int)
            try:
                proto(real)(disp, 0)                            # 立即关层
            except Exception:
                pass
            self._disp_slot_addr = disp + 40
            self._disp_real = real
            stub = proto(lambda port, onoff: 0)                 # no-op
            self._disp_stub = stub
            slot.value = C.cast(stub, C.c_void_p).value
            self._disp_off = True
            if self.log:
                self.log.log("TPlayer disp 硬件视频层已关(setEnable@%s -> noop)"
                             % hex(real))
        except Exception as e:
            self._warn("dispoff", e)

    def _restore_disp_layer(self):
        """退出清理前把 setEnable 指针还原成原函数, 让 TPlayerDestroy 走原厂路径。"""
        try:
            if getattr(self, "_disp_off", False) and getattr(self, "_disp_slot_addr", 0):
                C.c_void_p.from_address(self._disp_slot_addr).value = self._disp_real
                self._disp_off = False
                if self.log:
                    self.log.log("TPlayer disp setEnable 已还原(退出清理)")
        except Exception as e:
            self._warn("disprestore", e)

    def _bind(self):
        lib, c = self.lib, C
        VP = c.c_void_p
        lib.TPlayerCreate.restype = VP
        lib.TPlayerCreate.argtypes = [c.c_int]
        lib.TPlayerDestroy.argtypes = [VP]
        lib.TPlayerSetNotifyCallback.argtypes = [VP, c.c_void_p, c.c_void_p]
        lib.TPlayerSetDataSource.argtypes = [VP, c.c_char_p, c.c_void_p]
        lib.TPlayerPrepare.argtypes = [VP]
        lib.TPlayerPrepareAsync.argtypes = [VP]
        lib.TPlayerStart.argtypes = [VP]
        lib.TPlayerPause.argtypes = [VP]
        lib.TPlayerStop.argtypes = [VP]
        lib.TPlayerReset.argtypes = [VP]
        lib.TPlayerSeekTo.argtypes = [VP, c.c_int]
        lib.TPlayerIsPlaying.restype = c.c_bool
        lib.TPlayerIsPlaying.argtypes = [VP]
        lib.TPlayerGetCurrentPosition.argtypes = [VP, c.POINTER(c.c_int)]
        lib.TPlayerGetDuration.argtypes = [VP, c.POINTER(c.c_int)]
        lib.TPlayerSetVolume.argtypes = [VP, c.c_int]
        lib.TPlayerSetSpeed.argtypes = [VP, c.c_int]
        lib.TPlayerSetScaleDownRatio.argtypes = [VP, c.c_int, c.c_int]
        lib.TPlayerSetVideoDisplay.argtypes = [VP, c.c_bool]
        lib.TPlayerSetSubtitleDisplay.argtypes = [VP, c.c_bool]
        lib.TPlayerSetSubDelay.argtypes = [VP, c.c_int]
        lib.TPlayerSetExternalSubUrl.argtypes = [VP, c.c_char_p]
        lib.TPlayerSetLooping.argtypes = [VP, c.c_bool]
        lib.TPlayerGetMediaInfo.restype = VP
        # 诊断用:GetVideoDispFramerate(float*) + 音频侧缓存深度
        lib.TPlayerGetVideoDispFramerate.argtypes = [VP, c.POINTER(c.c_float)]
        lib.TSoundDeviceGetCachedTime.restype = c.c_int
        lib.TSoundDeviceGetCachedTime.argtypes = [VP]
        lib.TSoundDeviceStop.argtypes = [VP]

    def kill(self):
        p, self._p = self._p, None
        self.ok = False
        if not p:
            return
        self._restore_disp_layer()
        # ⚠ TPlayerStop/TPlayerDestroy 偶发卡死: 实测暂停中退出时卡在清理里
        #   (日志停在「已还原」, 进程不退出 → 画面白屏卡住)。放后台线程 + 限时等
        #   1.5s; 超时就不等了, 进程随即退出, 声卡/显存等资源由内核回收。
        def _bye():
            try:
                self.lib.TPlayerStop(p)
            except Exception as e:
                self._warn("stop", e)
            try:
                self.lib.TPlayerDestroy(p)
            except Exception as e:
                if self.log:
                    self.log.error("TPlayerDestroy", e)
        th = threading.Thread(target=_bye, daemon=True)
        th.start()
        th.join(1.5)
        self._cb_ref = None
        self._idle = True
        self._prepared = False

    def alive(self):
        return bool(self.ok and self._p)

    def _warn(self, key, exc):
        if key in self._warned:
            return
        self._warned[key] = True
        if self.log:
            self.log.error("TPlayer %s" % key, exc)

    def _ctl(self, name, rc, extra=""):
        """所有控制调用都过这里:记住 last rc 并留一条日志。
        快放/卡住这类问题,先看哪个 API 吃了负返回值。"""
        self._rc[name] = rc
        if self.log and self._dbg:
            self.log.log("[tp-ctl] %s rc=%s%s" % (
                name, rc, (" " + extra) if extra else ""))

    def _diag(self, force=False):
        """每 2s 一条全量快照。一轮日志要能同时看出:
          rate=位置推进倍率(>1.2 就是快放,<0.8 就是卡)
          cb=回调计数与速率、dpts=相邻帧 nPts 差(库自报帧间隔)
          cached=音频缓冲深度(us,TSoundDeviceGetCachedTime 返的是微秒不是毫秒!)
          dispfps=库认为的显示帧率、mi=MediaInfo(dur/seekable/轨道数)
          rc=每个 API 最后一次返回值
        拿这几个量才能一次定位“没建 av 时钟 / 没 vsync / speed 语义错”。"""
        if not self._dbg or not self.alive():
            return
        now = time.time()
        if not force and now - self._diag_t < 2.0:
            return
        self._diag_t = now
        p = self._p
        pos, dur, fr = C.c_int(0), C.c_int(0), C.c_float(0.0)
        try:
            self.lib.TPlayerGetCurrentPosition(p, C.byref(pos))
            self.lib.TPlayerGetDuration(p, C.byref(dur))
            ispl = bool(self.lib.TPlayerIsPlaying(p))
            self.lib.TPlayerGetVideoDispFramerate(p, C.byref(fr))
        except Exception as e:
            self._warn("diag", e)
            return
        pos = pos.value / 1000.0
        rate = 0.0
        if self._pos_prev is not None and now > self._t_prev:
            rate = (pos - self._pos_prev) / (now - self._t_prev)
        self._pos_prev = pos
        self._t_prev = now
        el = now - self._cb_t0 if self._cb_t0 else 0.0
        cb_rate = self._cb_n / el if el > 0.3 else 0.0
        with self._lock:
            got = self._frames
            drop = self._dropped
        cached, mi, mip = -1, "-", 0
        try:
            ctx = C.cast(p, C.POINTER(TPlayerCtx)).contents
            if ctx.mSoundCtrl:
                cached = self.lib.TSoundDeviceGetCachedTime(
                    C.c_void_p(ctx.mSoundCtrl))
            mip = ctx.mMediaInfo or 0
        except Exception as e:
            self._warn("abi", e)
        # ⚠ 不要调 TPlayerGetMediaInfo()!设备实测:装载后第一次诊断里调它
        #   直接 SIGSEGV(stdio 全缓冲,现场什么都不留,只表现为“自动退出”)。
        #   mMediaInfo 为 0 就宁可日志空着。
        if mip:
            try:
                m = C.cast(mip, C.POINTER(MediaInfoR)).contents
                mi = "ctx dur=%dms seek=%d v=%d a=%d s=%d cont=%d sz=%d" % (
                    m.nDurationMs, m.bSeekable, m.nVideoStreamNum,
                    m.nAudioStreamNum, m.nSubtitleStreamNum, m.eContainerType,
                    m.nFileSize)
            except Exception as e:
                self._warn("mediainfo", e)
        # ⚠ 必须在这里读 ALSA 参数,不能等脚本去采:app 一退声卡就回到
        #   dmenu 手里(44100/2ch),采到的是别人的。“变快变尖”只能靠
        #   这里的 rate/channels/format 与源(48000/2/S16)对比定性。
        alsa = "-"
        try:
            want = ("access", "format", "channels", "rate", "period_size",
                    "buffer_size")
            hk = {}
            proc_rate = 0
            for line in open("/proc/asound/card0/pcm0p/sub0/hw_params"):
                k = line.split(":")[0].strip()
                if k in want:
                    v = line.split(":", 1)[1].strip()
                    hk[k] = v.split("(")[-1].rstrip(")") if k == "rate" else v
            alsa = "/".join("%s=%s" % (k, hk[k]) for k in want if k in hk)
            try:
                # ⚠ /proc 的 rate 行是 `192000 (192000/1)`,上面已经拼成
                #   "192000/1",直接 int() 会 ValueError → 落到 0 →
                #   检测条件 `not in (0, 48000)` 被 0 短路,重修永远不触发。
                proc_rate = int((hk.get("rate", "0") or "0").split("/")[0])
            except (ValueError, AttributeError):
                proc_rate = 0
        except Exception:
            pass
        # ⚠ 决定性一项:hw_ptr/appl_ptr 的增长速率 = ALSA 到底在以多高采样率
        #   消费/我们到底在以多高速率喂。源是 48000frames/s,若这里跳到 ~192000
        #   就是“变快变尖”的铁证(采样率错配),与 avsync 无关。
        hws = aps = 0.0
        try:
            hp = ap = None
            for line in open("/proc/asound/card0/pcm0p/sub0/status"):
                if line.startswith("hw_ptr"):
                    hp = int(line.split(":")[1])
                elif line.startswith("appl_ptr"):
                    ap = int(line.split(":")[1])
            if hp is not None:
                if self._hw_prev is not None and now > self._alsa_t and hp >= self._hw_prev:
                    dt = now - self._alsa_t
                    hws = (hp - self._hw_prev) / dt
                    aps = ((ap - self._ap_prev) / dt) if (ap is not None and
                          self._ap_prev is not None and ap >= self._ap_prev) else 0.0
                self._hw_prev, self._ap_prev, self._alsa_t = hp, ap, now
        except Exception:
            pass
        # (不做任何 ALSA 重配:实测「Start 后对库的 pcm 做 drop/prepare/重配」
        #  这类动作本身很可能就是把 48000 带成 192000 的诱因;只由 diag 观察)

        if hws > 0:
            alsa += " hw=%.0f/s ap=%.0f/s" % (hws, aps)
        # (Start 后的 sc+0x30 回读已改到 _read_sc_after(),在每次 Start 之后调)
        if self.log:
            # FAST/SLOW 直接标在行首,扫日志时不用去比对 rate 数值
            flag = "OK" if 0.8 <= rate <= 1.2 else ("FAST" if rate > 1.2 else
                                                  ("SLOW" if rate < 0.8 else "IDLE"))
            self.log.log(
                "[tp-diag] %s pos=%.2f rate=%.2fx dur=%.2f isplay=%d want=%d "
                "cached=%dus dispfps=%.1f cb=%d(%.1f/s) got=%d drop=%d pts=%d dpts=%d "
                "ready=%d seekok=%d err=%d alsa=%s sr=%d fix=%s after=%s rc=%s | %s" % (
                    flag, pos, rate, dur.value / 1000.0, ispl, self._want_play,
                    cached, fr.value, self._cb_n, cb_rate,
                    got, drop,
                    self._pts_prev or 0, self._dpts,
                    self._ready, self._seek_evt, self._error,
                    alsa,
                    self._a_sr or self._probe_sr, self._rate_fixed,
                    self._sc_after or "-",
                    ",".join("%s:%s" % kv for kv in sorted(self._rc.items())),
                    mi))

    def _probe_audio_rate(self, path):
        """用 ffprobe 拿音频真实 sample_rate/channels。
        ⚠ 必须用 _ffmpeg_env()(只给 fc):进程 LD_LIBRARY_PATH 里含
          cedar/lib,直接继承会把 ffmpeg 子进程带坑里(踩过)。"""
        try:
            import subprocess
            out = subprocess.run(
                ["/usr/bin/ffprobe", "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=sample_rate,channels",
                 "-of", "csv=p=0", path],
                capture_output=True, text=True, timeout=20, env=_ffmpeg_env(),
                stdin=subprocess.DEVNULL)
            parts = (out.stdout or "").strip().splitlines()
            if parts:
                f = parts[0].split(",")
                self._probe_sr = int(f[0]) if f and f[0].isdigit() else 0
                self._probe_ch = int(f[1]) if len(f) > 1 and f[1].isdigit() else 0
        except Exception as e:
            self._warn("ffprobe", e)

    def _target_sr(self):
        """音频真实采样率(优先库回调 AudioPcmData,其次 ffprobe,兜底 48000)。"""
        return int(self._a_sr or self._probe_sr or 48000)

    @staticmethod
    def _proc_rate():
        """读 /proc 里 ALSA pcm 当前落地的采样率;读不到返回 0。"""
        try:
            for _l in open("/proc/asound/card0/pcm0p/sub0/hw_params"):
                if _l.startswith("rate"):
                    return int(_l.split()[1])
        except Exception:
            pass
        return 0

    def _read_sc_after(self):
        """每次 Start 之后:读 sc+0x30 诊断;若 /proc 落地的采样率不是目标值
        (被顶成 192000 = 4x 快放),只记 fix=BAD ...(不再对库的 pcm 做任何重配)。
        ⚠ 库每次 STOP→START 都会重新 hw_params,所以每次 Start 都要检查。"""
        if not self.alive():
            return
        try:
            ctx = C.cast(self._p, C.POINTER(TPlayerCtx)).contents
            sc = ctx.mSoundCtrl or 0
            if not sc:
                return
            v = C.cast(sc, C.POINTER(C.c_int * 160)).contents
            sc_sr = v[12]          # 库此刻的 nSampleRate(sc+0x30)
            if not self._sc_after:
                self._sc_after = "idx12=%d idx13=%d idx16=%d" % (
                    v[12], v[13], v[16])
                if self.log:
                    self.log.log("[tp-after] Start 后 sc+0x30=%s" % self._sc_after)
            handler = C.c_void_p.from_address(sc + 0x20).value   # alsa_handler
            # ⚠ ctypes 的段错误 try 包不住,先做指针合理性检查再调库:
            #   反汇编确认 alsa_handler 就存在 sc+0x20,
            #   合法值是用户空间高地址;读到明显不是指针就直接跳过。
            if not handler or handler < 0x400000 or handler >> 48 not in (0, 0x7):
                if "h" not in self._warned:
                    self._warned["h"] = True
                    if self.log:
                        self.log.log("[tp-fix] handler=%s 不像指针,跳过重配" % (
                            hex(handler or 0),))
                return
            tgt = self._target_sr()
            cur = self._proc_rate()
            if cur not in (0, tgt):
                # 只报告,不动手(不再对库的 pcm 做任何 drop/重配)
                self._rate_fixed = "BAD %d/%d sc=%d" % (cur, tgt, sc_sr)
        except Exception as e:
            self._warn("after", e)

    # ---------- 回调(C 线程) ----------
    def _on_notify(self, user, msg, ext1, para):
        try:
            if msg == NP_VFRAME:
                self._on_vframe(para)
            elif msg == NP_VSIZE or msg == NP_DVSIZE:
                if para:
                    w, h = C.cast(para, C.POINTER(C.c_int))[:2]
                    if w > 0 and h > 0:
                        self._vsize = (w, h)
            elif msg == NP_AFRAME:
                if para:
                    a = C.cast(para, C.POINTER(AudioPcmData)).contents
                    self._a_sr = a.samplerate
                    self._a_ch = a.channels
            elif msg == NP_PREPARED:
                self._prepared = True
            elif msg == NP_COMPLETE:
                self._completed = True
            elif msg == NP_SEEK_COMPLETE:
                self._seek_evt += 1
            elif msg == NP_ERROR:
                self._error = ext1 or 1
                if self.log:
                    self.log.log("TPlayer 错误 ext1=%d" % ext1)
        except Exception as e:
            self._warn("notify", e)
        return 0

    def _on_vframe(self, para):
        """回调一到达就先统计(cb 计数 + nPts 步进),与拷不拷无关 ——
        这是判断「库到底在以多快速率吏帧」的唯一凭据,快放时它必然飙高。"""
        self._cb_n += 1
        now = time.time()
        if self._cb_t0 <= 0:
            self._cb_t0 = now
        self._cb_last = now
        d = C.cast(para, C.POINTER(VideoPicData)).contents
        pts = int(d.nPts)
        if self._pts_prev is not None:
            self._dpts = pts - self._pts_prev
        self._pts_prev = pts
        # ⚠ pts<=0 的帧是解码器还没出真数据时的零帧(Y/UV 全 0,NV21 显示出来是
        #   一片绿) —— 不能交给 UI(小窗「加载后发绿」就是它)。等第一个真帧(pts>0)。
        if self._grab and pts > 0:
            self._copy_frame(d)
        else:
            self._dropped += 1

    def _copy_frame(self, d):
        """⚠ 硬解 350fps 而显示 30fps,没 _grab 开关就是白拷十倍内存。"""
        w, h, stride = d.nWidth, d.nHeight, d.nLineStride
        if stride <= 0:
            # ⚠ 上游 bug:libtplayer 里 LayerCallbackVideoframe 只拷了
            #   宽高/像素格式/数据指针,**没拷 nLineStride**(参考源码
            #   exp/ref_tplayer.c:153 memset 后从未赋值),实测恒为 0
            #   (设备日志 `864x480 stride=0`)。
            #   按 /etc/cedarx.conf 的 gpu_align_bitwidth=32 推行距;
            #   同时把物理地址/偏移打出来,错位时好比对。
            stride = (w + 31) & ~31
            if "stride" not in self._warned:
                self._warned["stride"] = True
                if self.log:
                    self.log.log(
                        "TPlayer nLineStride=0 → 回退 align32(w)=%d | "
                        "phyY=0x%x phyUV=0x%x off LTRB=%d,%d,%d,%d px=%d pts=%d" % (
                            stride, d.phyYBufAddr or 0, d.phyCBufAddr or 0,
                            d.nLeftOffset, d.nTopOffset, d.nRightOffset,
                            d.nBottomOffset, d.ePixelFormat, int(d.nPts)))
        # 校验防野指针:NV21 线性,行距不会比宽度小,也不会离谱地大
        if not (0 < w <= 4096 and 0 < h <= 4096 and w <= stride <= w + 256):
            if "frame" not in self._warned:
                self._warned["frame"] = True
                if self.log:
                    self.log.log("TPlayer 帧参数异常 %dx%d stride=%d" % (w, h, stride))
            return
        if d.ePixelFormat != 5:          # 5 = NV21(见 inc/vdecoder.h PIXEL_FORMAT)
            if "px" not in self._warned:
                self._warned["px"] = True
                if self.log:
                    self.log.log("TPlayer 非 NV21 输出 ePixelFormat=%d,丢弃"
                                 % d.ePixelFormat)
            return
        y = C.string_at(d.pData0, stride * h)
        uv = C.string_at(d.pData1, stride * (h // 2))
        with self._lock:
            if not self._grab:           # 主线程已改主意:不白拷
                self._dropped += 1
                return
            self._frame = (w, h, stride, y, uv)
            self._grab = False
            self._frames += 1
            self._last_frame_t = time.time()

    # ---------- 装载 ----------
    def load(self, path, start_at=None, play=True):
        if not self.alive():
            return False
        p = self._p
        with self._lock:
            self._frame = None
            self._grab = True
        self._completed = False
        self._error = 0
        self._prepared = False
        self._ready = False
        self._playing = False
        self._seek_evt = 0
        self._vsize = (0, 0)
        # 诊断计数重新起算(不然 rate/回调速率被上一片的数据污染)
        self._t_load = time.time()
        self._cb_n = 0
        self._cb_t0 = self._cb_last = 0.0
        self._pts_prev = None
        self._dpts = 0
        self._pos_prev = None
        self._rc = {}
        # 音频率修正重新判定:换片后 xplayer 会再用 SetFormat 把字节率写回来
        self._rate_fixed = "-"
        self._sc_after = ""
        self._a_sr = self._a_ch = 0
        self._probe_sr = self._probe_ch = 0
        # ⚠ ffprobe 探音频参数很慢(设备实测 ~1.9s) —— 必须放后台线程, 不能卡主循环：
        #   卡住=画面冻结在上一帧(粉白主题下看着就是“白屏一会”)。只影响诊断用 _probe_sr。
        threading.Thread(target=self._probe_audio_rate, args=(path,),
                         daemon=True).start()
        try:
            self._ctl("Stop", self.lib.TPlayerStop(p))
            self._ctl("Reset", self.lib.TPlayerReset(p))
        except Exception as e:
            self._warn("reset", e)
        # 硬件缩放:prepare 之前才有效(见 ref_tplayer.c TPlayerSetScaleDownRatio)。
        # ⚠ 独立的 TP_SD 开关(默认 0=原分辨率,画质好):1/2/4/8 = 缩放等级
        sd = int(os.environ.get("TP_SD", "0"))
        if sd in SCALE_DOWN:
            try:
                self._ctl("ScaleDown%d" % sd, self.lib.TPlayerSetScaleDownRatio(
                    p, C.c_int(SCALE_DOWN[sd]), C.c_int(SCALE_DOWN[sd])))
            except Exception as e:
                self._warn("scaledown", e)
        rc = self.lib.TPlayerSetDataSource(p, path.encode("utf-8", "ignore"),
                                           C.c_void_p(0))
        self._ctl("SetDataSource", rc, os.path.basename(path))
        if rc != 0:
            self.err = "SetDataSource rc=%d" % rc
            if self.log:
                self.log.error(self.err)
            self._idle = True
            return False
        self._src = path
        self._idle = False
        # 续播:TPlayer 支持 seek
        self._pending_seek = float(start_at) if start_at and start_at > 1.0 else 0.0
        self._pending_play = bool(play)
        self._want_play = bool(play)
        rc = self.lib.TPlayerPrepareAsync(p)
        self._ctl("PrepareAsync", rc)
        if rc != 0:
            self.err = "PrepareAsync rc=%d" % rc
            if self.log:
                self.log.error(self.err)
            self._idle = True
            return False
        if self.log:
            self.log.log("TPlayer 装载 %s (起播=%s seek=%.1fs)" % (
                os.path.basename(path), play, self._pending_seek))
        return True

    def pump_events(self):
        """主线程轮询:PREPARED 到了才允许 Start/Seek(状态机要求)。"""
        if not self.alive():
            return
        if not self._disp_off:
            self._disable_disp_layer()
        self._diag()
        if not self._prepared or self._idle:
            return
        p = self._p
        self._ready = True
        if self._pending_seek > 0:
            sec, self._pending_seek = self._pending_seek, 0.0
            self.seek_to(sec)
        if self._pending_play:
            self._pending_play = False
            self._want_play = True
            rc = self.lib.TPlayerStart(p)
            self._playing = (rc == 0)
            self._ctl("Start", rc, "(装载即起播)")
            self._read_sc_after()
        else:
            # ⚠ 实测:PrepareAsync 完成后 xplayer 就已经自己跑起来了(位置狂推
            #   5~6x),而此刻它状态还没进 Started —— 直接 Pause 会报
            #   rc=-1(awplayer: "invalid pause operation, player not in started
            #   status"),根本压不住。必须 Start 把状态机推到位再 Pause。
            self._want_play = False
            try:
                self._ctl("Start", self.lib.TPlayerStart(p), "(为了暂停而 Start)")
                self._read_sc_after()
            except Exception as e:
                self._warn("start", e)
            rc = self.lib.TPlayerPause(p)
            self._playing = False
            self._ctl("Pause", rc, "(装载不起播)")
        self._prepared = False      # 只处理一次

    # ---------- 播放控制 ----------
    def set_pause(self, val):
        """⚠ 返回值统一表示「现在是否在播放」(与 LibmpvPlayer.set_pause 约定一致)。"""
        want = bool(val)
        if not self.alive():
            return False
        p = self._p
        if want:
            self._ctl("Pause", self.lib.TPlayerPause(p), "(用户暂停)")
            self._playing = False
            self._want_play = False
        else:
            rc = self.lib.TPlayerStart(p)
            self._playing = (rc == 0)
            self._want_play = True
            self._ctl("Start", rc, "(用户播放)")
            self._read_sc_after()
        return not want

    def toggle(self):
        return self.set_pause(self._playing)

    def stop(self):
        if self.alive():
            try:
                self.lib.TPlayerStop(self._p)
            except Exception as e:
                self._warn("stop", e)
        self._playing = False
        self._idle = True

    def seek_to(self, seconds):
        if not self.alive():
            return
        if self._idle:
            return
        if not self._ready:
            # 还在 Preparing:记下来,pump_events 收到 PREPARED 后补发
            self._pending_seek = max(0.0, float(seconds))
            return
        try:
            ms = int(max(0.0, float(seconds)) * 1000)
            self._ctl("SeekTo", self.lib.TPlayerSeekTo(self._p, ms),
                      "->%dms" % ms)
            # ⚠ seek 会触发 TSoundDevice 重新 Stop→Start→hw_params,
            #   把刚配好的 48000 冲回 192000(实测 200ms 内)。
            #   所以 seek 完立刻再修一次;异步 seek 若再冲一次,
            #   由 diag 的周期检测(1s 节流)兜底。
            self._read_sc_after()
        except Exception as e:
            self._warn("seek", e)

    def seek_rel(self, delta):
        self.seek_to(max(0.0, self._pos() + float(delta)))

    def _pos(self):
        if not self.alive():
            return 0.0
        ms = C.c_int(0)
        try:
            if self.lib.TPlayerGetCurrentPosition(self._p, C.byref(ms)) == 0:
                return ms.value / 1000.0
        except Exception as e:
            self._warn("pos", e)
        return 0.0

    def set_volume(self, v):
        """用户刻度 0-100 → TPlayer 0-40(ref_tplayer.c TPlayerSetVolume 上限 40)。"""
        self.volume = max(0, min(VOL_USER_MAX, int(v)))
        if not self.alive():
            return self.volume
        tp = int(round(self.volume * VOL_TP_MAX / float(VOL_USER_MAX)))
        try:
            self._ctl("SetVolume", self.lib.TPlayerSetVolume(self._p, C.c_int(tp)),
                      "app=%d tp=%d" % (self.volume, tp))
        except Exception as e:
            self._warn("volume", e)
        return self.volume

    def set_speed(self, s):
        """TPlayer 只支持整数倍快进(2/4/8/16x),慢放/非整数倍没有挡位。
        ⚠ 1x 时**干脆不碰这个 API**:设备版 libtplayer 的 TPlayerSetSpeed 参数
          语义与 inc/tplayer.h 的 TplayerPlaySpeedType 对不上(实测传枚举 4 跑出
          3.8x、传 1 反而更乱),保持库默认值最安全。
        ⚠ 另外别在装载阶段调它 —— xplayer 未进 Started 时设速会连带把
          av 时钟带跑(实测位置以 5~6x 推进)。
        """
        want = float(s)
        mul = SPEED_INT.get(want, 1)
        if mul == 1:
            if abs(want - 1.0) > 1e-6 and self.log:
                self.log.log("TPlayer 无 %.2gx 挡位,回落 1x(不调 SetSpeed)" % want)
            self._speed = 1
            return 1
        self._speed = mul
        if self.alive():
            try:
                self._ctl("SetSpeed", self.lib.TPlayerSetSpeed(self._p, C.c_int(mul)),
                          "x=%d" % mul)
            except Exception as e:
                self._warn("speed", e)
        return mul

    def set_hwdec(self, mode):
        """TPlayer 后端固定硬解(全志 libtplayer); 设置页的"解码方式"切对
        它不生效, 只记录下来(要软解请用 MU_TPLAYER=0 走 libmpv)。
        ⚠ 之前没这个方法 → 设置页切"软解"时 AttributeError 把主循环带走(白屏)。"""
        self.hwdec_mode = mode or "auto"
        if self.log:
            self.log.log("TPlayer 固定硬解,忽略 set_hwdec(%s)" % self.hwdec_mode)

    def set_aspect(self, mode, panscan=0.0):
        """画面比例由 UI 渲染端处理(帧走 SDL 纹理,graphic.video_frame 按 mode 缩放),
        TPlayer 这边没有对应 API —— 记下来即可。"""
        self._aspect = mode

    # ---------- 字幕 / 音轨(TPlayer 能力有限,空实现保证不炸) ----------
    def sub_tracks(self):
        return []

    def audio_tracks(self):
        return []

    def cycle_sub(self):
        return None

    def cycle_audio(self):
        return None

    def set_sub(self, tid):
        return -1

    def set_audio(self, tid):
        return -1

    def add_subtitle(self, path):
        if not self.alive():
            return False
        try:
            rc = self.lib.TPlayerSetExternalSubUrl(self._p, path.encode())
            return rc == 0
        except Exception as e:
            self._warn("extsub", e)
            return False

    def set_sub_visible(self, v):
        if self.alive():
            try:
                self.lib.TPlayerSetSubtitleDisplay(self._p, C.c_bool(bool(v)))
            except Exception as e:
                self._warn("subdisp", e)

    def set_sub_scale(self, pct):
        pass                       # TPlayer 无字幕字号 API

    def set_sub_delay(self, sec):
        if self.alive():
            try:
                self.lib.TPlayerSetSubDelay(self._p, C.c_int(int(float(sec) * 1000)))
            except Exception as e:
                self._warn("subdelay", e)

    def set_sub_pos(self, pct):
        pass                       # TPlayer 无字幕位置 API

    # ---------- 状态 ----------
    def probe(self):
        if not self.alive():
            return None
        p = self._p
        pos = C.c_int(0)
        dur = C.c_int(0)
        try:
            self.lib.TPlayerGetCurrentPosition(p, C.byref(pos))
            self.lib.TPlayerGetDuration(p, C.byref(dur))
            playing = bool(self.lib.TPlayerIsPlaying(p))
        except Exception as e:
            self._warn("probe", e)
            return None
        # ⚠ 不拿真实状态回写 self._playing:那是「本地播放意图」,
        #   toggle() 靠它翻转。频繁切换时 IsPlaying 会滞后,回写会让
        #   下一次按的方向反过来(mpv 后端同一个坑,见 set_pause 注释)。
        # ⚠ 未起播时 IsPlaying 仍可能为真(xplayer PREPARED 后自己会跑),
        #   所以 paused 必须与 _want_play 取与,否则 app 会「跟随」成播放。
        return {
            "pos": pos.value / 1000.0,
            "dur": dur.value / 1000.0,
            "paused": (not playing) or (not self._want_play),
            "eof": self._completed,
            "idle": self._idle,
            "cache": 0.0,
        }

    def pump_state(self):
        """兼容位:app 只调 pump_events,这里留空以便将来扩展。"""
        return

    def loaded(self):
        return not self._idle

    def idle(self):
        """空载 = 还没装载源。⚠ SetDataSource 后立即为 False(不能等 PREPARED),
        否则用户按播放会触发重复装载。"""
        return self._idle

    def is_finished(self):
        if self._completed:
            return True, "tplayer-complete"
        return False, ""

    def video_params(self):
        w, h = self._vsize
        if w and h:
            return w, h, float(w) / h
        return 0, 0, 0.0

    def codec_info(self):
        return ("硬解 TPlayer", "—")

    # ---------- 取帧 ----------
    def render_frame(self, w, h, out_mode="RGB"):
        """返回 YUVFrame(NV21 原始帧,交给 SDL 纹理在 GPU 转色)。
        ⚠ 忽略入参 w/h:帧尺寸由解码器决定,缩放是 graphic._present 的事。"""
        if not self.alive() or self._idle:
            return None
        with self._lock:
            f = self._frame
            self._grab = True          # 消费完立刻要下一帧(丢旧帧)
        if f is None:
            return None
        w, h, stride, y, uv = f
        return YUVFrame(w, h, y, uv, stride)

    def stats(self):
        with self._lock:
            return {"frames": self._frames, "dropped": self._dropped,
                    "grab": self._grab}
