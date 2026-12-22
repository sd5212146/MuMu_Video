#!/bin/sh
# MuMuVideo MIYOO 版设备自检:导入 / libmpv 端到端取帧 / 时长回退 /
# 离屏全页面 / 行为断言 / 逐屏英文审计。目标:最后一行 VERDICT: PASS
#
# 三条 MIYOO 硬约束(踩过的坑,脚本里都有对应断言):
#   · LD_LIBRARY_PATH 必须随包目录在前,否则系统旧库导致
#     libopenmpt → undefined symbol: mpg123_param2 → 段错误
#   · busybox tar 没有 gzip,解包只能用 Python tarfile
#   · SD 卡 vfat 不支持符号链接,依赖包必须解引用平铺
APP=${1:-/mnt/sdcard/App/MuMuVideo}
PY=/mnt/sdcard/pyui/bin/python3
cd "$APP" || { echo "NO APP DIR"; exit 1; }
export PYSDL2_DLL_PATH=/usr/lib
LIBDIR=$($PY -c "import sys;sys.path.insert(0,'.');from core import config;print(config.LIBDIR)")
export LD_LIBRARY_PATH="$LIBDIR:/usr/lib:$LD_LIBRARY_PATH"
VID=/mnt/sdcard/video/mvtest.mp4

echo "== 0) 环境 =="
$PY -c "import sys;print('python', sys.version.split()[0])"
$PY -c "import sys;sys.path.insert(0,'.');from core import config;print('VERSION', config.VERSION, '| SCREEN', str(config.SCREEN_W)+'x'+str(config.SCREEN_H), '| RUNTIME', config.RUNTIME_DIR)"
echo "   LIBDIR=$LIBDIR ($(ls "$LIBDIR" 2>/dev/null | wc -l) 个文件)"
echo "   LD_LIBRARY_PATH 首段=${LD_LIBRARY_PATH%%:*}"

echo "== 1) 全模块导入 =="
$PY - <<'PY'
import sys, traceback
sys.path.insert(0, ".")
mods = ["core.config", "core.deps", "core.logger", "core.i18n",
        "core.vlibrary", "core.vplayer", "ui.app", "ui.graphic",
        "ui.theme", "ui.input"]
bad = []
for m in mods:
    try:
        __import__(m)
    except Exception as e:
        bad.append((m, repr(e))); traceback.print_exc()
print("IMPORTS", "OK" if not bad else "FAIL", len(mods) - len(bad), "/", len(mods))
for m, e in bad:
    print("   !!", m, e)
sys.exit(1 if bad else 0)
PY
[ $? -ne 0 ] && { echo "导入失败,终止"; exit 1; }

echo "== 2) libmpv 端到端(真解码 + 真取帧 + 干净销毁) =="
$PY -u - <<'PY'
import os, sys, time
sys.path.insert(0, ".")
from core import config, deps
from core.vplayer import LibmpvPlayer

ok, info = deps._libmpv_state()
print("   libmpv 来源:", info)
if not ok:
    ok2, msg = deps.install_libmpv(".")
    print("   自举:", ok2, msg)
    ok, info = deps._libmpv_state()
assert ok, "libmpv 仍不可用: %s" % info

vid = os.environ.get("MV_TEST_VID") or "/mnt/sdcard/video/mvtest.mp4"
if not os.path.exists(vid):
    for root, _d, fs in os.walk("/mnt/sdcard/video"):
        got = [f for f in fs if f.lower().endswith((".mp4", ".mkv"))]
        if got:
            vid = os.path.join(root, got[0]); break
print("   样片:", vid)
W, H = config.SCREEN_W, config.SCREEN_H
p = LibmpvPlayer(volume=0, logger=None, hwdec="no")
go, why = p.start(audio=False)
assert go, "start 失败: %s" % why
print("   枚举 SW_SIZE=%s SW_POINTER=%s ADV=%s" % (
    p.E.get("MPV_RENDER_PARAM_SW_SIZE"), p.E.get("MPV_RENDER_PARAM_SW_POINTER"),
    p.E.get("MPV_RENDER_PARAM_ADVANCED_CONTROL")))
assert p.load(vid, play=True), "loadfile 失败"
loaded = False
for _ in range(60):
    p.pump_events()
    if p._file_loaded:
        loaded = True; break
    time.sleep(0.05)
assert loaded, "没收到 file-loaded 事件(枚举或 pump 有问题)"
img = p.render_frame(W, H)
assert img is not None, "render_frame 返回 None"


def brightness(im):
    q = im.load()
    return sum(sum(q[x, y]) for x in range(0, W, 24) for y in range(0, H, 24)) \
        // ((W // 24 + 1) * (H // 24 + 1))


# file-loaded 只说明容器解开了,解码器可能还没吐出一帧(实测立刻取会全黑),
# 所以给 2s 重试窗口。
mean = 0
for _ in range(40):
    p.pump_events()
    img = p.render_frame(W, H)
    if img is not None:
        mean = brightness(img)
        if mean > 12:
            break
    time.sleep(0.05)
print("   首帧 %dx%d 均值=%d" % (img.width, img.height, mean))
assert mean > 12, "取到的帧是黑的"
st = p.probe()
print("   pos=%.1f dur=%.1f" % (st["pos"], st["dur"]))
assert st["dur"] > 3.0, "时长读不到"
t0 = time.time(); n = 0
while time.time() - t0 < 3.0:
    if p.render_frame(W, H) is None:
        break
    n += 1
fps = n / max(0.001, time.time() - t0)
print("   连续取帧 %.1f fps" % fps)
assert fps > 12, "取帧太慢,播放会明显卡顿"
p.kill()
assert not p.alive(), "kill 后仍标记存活"
print("   销毁干净 OK")
PY
[ $? -ne 0 ] && { echo "libmpv 端到端失败"; exit 2; }

echo "== 3) 时长探测回退(本机无 ffmpeg,应走 libmpv) =="
$PY -u - <<'PY'
import os, sys, time
sys.path.insert(0, ".")
from core import vlibrary as vl
print("   ffmpeg_available =", vl.ffmpeg_available())
vids = []
for root, _d, fs in os.walk("/mnt/sdcard/video"):
    for f in fs:
        if f.lower().endswith((".mp4", ".mkv")):
            vids.append(os.path.join(root, f))
    if len(vids) >= 4:
        break
assert vids, "卡上没有视频,无法验时长回退"
lib = vl.VideoLibrary()
seen, t0 = {}, time.time()
for v in vids[:4]:
    d = lib.probe_duration(v, timeout=8.0)
    print("   %-46s %.1fs" % (os.path.basename(v)[:44], d))
    assert d > 1.0, "时长探测失败: %s" % v
    seen[round(d, 1)] = seen.get(round(d, 1), 0) + 1
print("   4 个用时 %.1fs" % (time.time() - t0))
# 复用同一实例时必须等 file-loaded,否则会把上一个文件的时长抄过来
# (实测连测两个不同片子都回 523.0s)。全相等的概率极低,但两个不同片子
# 时长完全一样要提示出来。
if len(vids[:4]) >= 3 and len(seen) == 1:
    print("   !! 多个不同片子时长完全相同 → 疑似读到上一个文件的值")
    sys.exit(1)
print("   时长回退 OK")
PY
[ $? -ne 0 ] && { echo "时长回退失败"; exit 3; }

echo "== 4) 离屏全页面渲染 =="
BK=/tmp/mv_state_bk
rm -rf "$BK"; mkdir -p "$BK"
cp -a /mnt/sdcard/Saves/mu_video/*.json "$BK"/ 2>/dev/null
MU_OFFSCREEN=1 $PY - <<'PY'
import sys, traceback
sys.path.insert(0, ".")
from ui import app as appmod
a = appmod.App(use_player=False)
names = ("splash", "lib", "lib_folder", "lib_list", "player_empty", "player",
         "player_fs", "settings", "set_group", "set_opts", "about", "guide")
for n in names:
    try:
        a.shot(n)
    except Exception:
        print("   !! shot(%s)" % n); traceback.print_exc(); sys.exit(1)
print("   全页面渲染 OK (%d 页)" % len(names))
PY
[ $? -ne 0 ] && { echo "渲染失败"; exit 4; }

echo "== 5) 行为断言 =="
MU_OFFSCREEN=1 $PY - <<'PY'
import sys, time
sys.path.insert(0, ".")
from ui import app as appmod
from core import config

def must(cond, msg):
    if not cond:
        print("   !!", msg); sys.exit(1)

a = appmod.App(use_player=False)
a.library.videos = []
a.library.by_folder = {}
a._ensure_data()

# 机型基本盘
must(config.SCREEN_W == 640 and config.SCREEN_H == 480,
     "屏幕应是 640x480,实际 %dx%d" % (config.SCREEN_W, config.SCREEN_H))
must(config.RUNTIME_DIR.startswith("/mnt/sdcard"),
     "MIYOO 运行数据应在 SD 卡 Saves 下: %s" % config.RUNTIME_DIR)
must(appmod.PWR_LOCK == "/tmp/stay_awake",
     "防休眠应写 keymon 的 /tmp/stay_awake,实际 %s" % appmod.PWR_LOCK)
must("/hallvalue" in appmod.HALL_NODE, "霍尔节点应是 hall-mh248/hallvalue")
must("/battery/" in appmod.BAT_PATH, "电池节点应是 /sys/class/power_supply/battery/")
must(appmod.PWR_SCRIPT == "", "MIYOO 无厂商待机脚本,应为空(交给 keymon)")
must(config.LIBMPV_BUNDLE.endswith("libmpv-rkmpp-miyoo.tar.gz"),
     "随包依赖应是 rkmpp 硬解包 libmpv-rkmpp-miyoo.tar.gz: %s" % config.LIBMPV_BUNDLE)
# MIYOO 无 ffmpeg,但缩略图走进程内 libmpv 抽帧 → 默认可开宫格
must(config.DEFAULT_SETTINGS["thumb"] is True,
     "MIYOO 缩略图(libmpv 抽帧)默认应开")
must(config.DEFAULT_SETTINGS["view_idx"] == 1,
     "MIYOO 默认应是宫格视图")

# 小窗几何在 640x480 下必须装得下(4:3 与 H700 的 3:2 不同)
wx, wy, ww, wh, qx, qw, qh, my, mh = a._win_geom(640, 480)
print("   小窗几何: 视频窗 %dx%d @(%d,%d) 信息区 y=%d h=%d 队列 w=%d" % (
    ww, wh, wx, wy, my, mh, qw))
must(mh >= 90, "信息区太矮(%d),标题+信息+标签+收藏四行装不下" % mh)
# 内容底边不得压到导航栏(_win_geom 里 mh = qh - wh - 8,所以等号成立即可)
must(my + mh <= 480 - appmod.NAV_H - 10,
     "小窗纵向溢出屏幕: 内容底=%d 屏可用=%d" % (
         my + mh, 480 - appmod.NAV_H - 10))
must(wx + ww + 10 <= qx, "视频窗与队列面板横向重叠")
must(qx + qw <= 640, "队列面板超出屏幕右边界")
# 行距必须按字体度量算(视频侧坑 48)
must(hasattr(a.ui, "line_h") and a.ui.line_h(20) >= 20,
     "缺 line_h() —— 行距又改成拍脑袋了")
_src = open("ui/app.py", encoding="utf-8").read()
seg = _src[_src.index("def _render_video_meta"):_src.index("def _render_queue_panel")]
must("ui.line_h(20)" in seg and "ui.line_h(14)" in seg,
     "信息区行距没按 line_h 算(会重新出现标题与信息行贴在一起)")
# 充电状态独立轮询 + seek 宽限窗(与 H700 同步的两处修复)
must(appmod._BATST_TTL <= 3.0 < appmod._BAT_TTL,
     "充电状态与容量又共用一个 TTL: %s/%s" % (appmod._BATST_TTL, appmod._BAT_TTL))
must(1.5 <= appmod.SEEK_GRACE <= 3.0,
     "SEEK_GRACE 不在可用区间: %s" % appmod.SEEK_GRACE)
print("   机型常量 / 小窗几何 / 行距 / 充电与停滞修复 OK")

# 音量键设备:find_vol_device 必须返 /dev/input/eventN(可 open 的 evdev 字符设备)。
# 曾经返回 /sys/class/input/event0(sysfs 目录),_run_vol 读到 EISDIR 死循环 →
# 播放时按音量键无提示、设置页数值不同步(2026-12-20 实机定位)。
import os as _os, stat as _stat
from ui import input as _inp
_vp = _inp.find_vol_device()
must(_vp is not None and _vp.startswith("/dev/input/event"),
     "find_vol_device 应返 /dev/input/eventN, 实际 %r" % (_vp,))
_fd = _os.open(_vp, _os.O_RDONLY | getattr(_os, "O_NONBLOCK", 0))
try:
    must(_stat.S_ISCHR(_os.fstat(_fd).st_mode),
         "%s 不是 evdev 字符设备(可能是 sysfs 目录)" % _vp)
finally:
    _os.close(_fd)
_im = _inp.InputManager(enabled=True)
must(_im._vol_thread is not None and _im._vol_thread.is_alive(),
     "音量键读取线程 _run_vol 没启动 (vol_path=%r)" % (_im.vol_path,))
_im.stop()
print("   音量键设备 OK (%s)" % _vp)

# 启动落点 + B 键逐级退出(与 H700 同规则)
must(a.page == appmod.PAGE_PLAYER, "启动应落在播放页")
must(not a._fullscreen, "启动应停在小窗")
a._loaded = False; a._fullscreen = True; a.panel = None; a.screen = ""
a._handle(["B"])
must(a.page == appmod.PAGE_LIBRARY, "空态按 B 应直接回视频库")
print("   启动落点 / B 键落点 OK")
PY
[ $? -ne 0 ] && { echo "断言失败"; exit 5; }

# 0 档耳机电流声对策(照 Dev/notes/tips-miyoo-0档耳机电流声.md 的自测建议)。
echo "== 5b) 0 档通路对策 =="
MU_OFFSCREEN=1 $PY - <<'PY'
import sys, time
sys.path.insert(0, ".")
from ui import app as appmod

def must(cond, msg):
    if not cond:
        print("   !!", msg); sys.exit(1)

class FakePlayer:
    def __init__(self, mute_ok=True):
        self.mute = None
        self.calls = []
        self.mute_ok = mute_ok
    def alive(self):
        return True
    def set_mute(self, v):
        self.calls.append(("mute", v))
        if self.mute_ok:
            self.mute = v
        return self.mute_ok

a = appmod.App(use_player=False)
a.library.videos = []; a.library.by_folder = {}
a._ensure_data()
a.use_player = True             # 绕开“没播放器就什么都不做”的门
a._save_settings = lambda: None
writes = []
a._amixer_set = lambda name, value: (writes.append((name, value)), True)[1]

# 真机事实:检测脚节点、当前通路读数(只读不写)
must(a._hpdet_node and a._hpdet_node.startswith("/sys/class/gpio/gpio"),
     "耳机检测脚节点没找到: %r" % (a._hpdet_node,))
must(appmod._hp_det_in(a._hpdet_node) in (True, False),
     "检测脚读不出电平(应 0=插着 / 1=拔出): %r" % (appmod._hp_det_in(a._hpdet_node),))
path = a._read_playback_path()
must(path is not None and 0 <= path <= 10, "读 Playback Path 异常: %r" % (path,))
print("   通路读数 OK (%s;检测脚 %s=%s)" % (
    path, a._hpdet_node, appmod._hp_det_in(a._hpdet_node)))

# 挂接点必须齐全(离屏跑不到主循环,所以静态校源码)
_src = open("ui/app.py", encoding="utf-8").read()
_seg = _src[_src.index("def _tick("):_src.index("def _heartbeat(")]
must("self._watch_output(now)" in _seg,
     "_tick 里没挂 _watch_output → 0 档只能等按音量键后才被接住")
must(set(("_path_t", "_path_due")) <= set(appmod.App._SHIFT_T),
     "_SHIFT_T 没包含通路计时 → 待机醒来会把旧时刻当成已过期")
a.settings["volume"] = 50; a.player = None; a._path_due = 0.0
a.change_volume(5)
must(a.settings["volume"] == 55 and a._path_due > time.time(),
     "change_volume 没安排按键后的延迟核对(volume=%s due=%s)" % (
         a.settings["volume"], a._path_due))
print("   挂接点 OK (_tick / _SHIFT_T / change_volume)")

_orig = appmod._hp_det_in
try:
    # 1 插着耳机 + 通路 OFF → 先静音再写回 HP(3)
    appmod._hp_det_in = lambda node: True
    p = FakePlayer(); a.player = p; a._zero_fix = False
    a._fix_zero_output(appmod.App.PATH_OFF)
    must(a._zero_fix is True and p.mute is True,
         "插着耳机+OFF 应接管并静音(zero_fix=%s mute=%s)" % (a._zero_fix, p.mute))
    must(writes[-1] == ("Playback Path", 3), "应写回 HP(3),实际 %r" % (writes[-1:],))
    must(p.calls[0] == ("mute", True), "顺序必须是先静音再开通路: %r" % (p.calls,))
    # 2 没插耳机 + OFF → 什么都不写、不静音
    w0 = len(writes); q = FakePlayer(); a.player = q; a._zero_fix = False
    appmod._hp_det_in = lambda node: False
    a._fix_zero_output(appmod.App.PATH_OFF)
    must(len(writes) == w0 and q.mute is None and a._zero_fix is False,
         "没插耳机时不该接管: writes=%r mute=%r" % (writes[w0:], q.mute))
    # 3 没插耳机但上一轮接管过(刚拔掉)→ 写回 OFF 并解除静音
    q2 = FakePlayer(); q2.mute = True; a.player = q2; a._zero_fix = True
    a._fix_zero_output(appmod.App.PATH_OFF)
    must(writes[-1] == ("Playback Path", 0), "应把通路交回 OFF,实际 %r" % (writes[-1],))
    must(a._zero_fix is False and q2.mute is False, "交回系统后应解除静音")
    # 4 静音写不进去 → 不许动通路(否则漏音)
    w1 = len(writes); r = FakePlayer(mute_ok=False)
    r.set_mute = lambda v: False
    appmod._hp_det_in = lambda node: True
    a.player = r; a._zero_fix = False
    a._fix_zero_output(appmod.App.PATH_OFF)
    must(len(writes) == w1 and a._zero_fix is False,
         "静音失败时不得写通路: writes=%r" % (writes[w1:],))
    # 5 通路已被系统恢复 → 解除上一轮的静音
    s = FakePlayer(); s.mute = True; a.player = s; a._zero_fix = True
    a._fix_zero_output(3)
    must(a._zero_fix is False and s.mute is False, "通路恢复后应解除静音")
    # 6 检测脚读不到 → 不敢乱开通路
    u = FakePlayer(); a.player = u; a._zero_fix = False; w2 = len(writes)
    appmod._hp_det_in = lambda node: None
    a._fix_zero_output(appmod.App.PATH_OFF)
    must(len(writes) == w2 and a._zero_fix is False and u.mute is None,
         "读不到检测脚时应该什么都不做")
finally:
    appmod._hp_det_in = _orig
    a.player = None
print("   0 档通路对策 6 组断言 OK")
PY
[ $? -ne 0 ] && { echo "0 档对策断言失败"; exit 5; }

echo "== 6) 逐屏英文审计 =="
MU_OFFSCREEN=1 $PY - <<'PY'
import re, sys
sys.path.insert(0, ".")
from ui import app as appmod
from ui import graphic as _g
from core.i18n import I18n
a = appmod.App(use_player=False)
a.library.videos = []; a.library.by_folder = {}
a._ensure_data()
CJK = re.compile(r"[\u4e00-\u9fff]")
ALLOW = {"中文", "沐木"}
drawn = []
UI = _g.UserInterface
o_text, o_tc = UI.text, UI.text_centered
def w_text(self, pos, text, *x, **k):
    drawn.append(str(text)); return o_text(self, pos, text, *x, **k)
def w_tc(self, cx, cy, text, *x, **k):
    drawn.append(str(text)); return o_tc(self, cx, cy, text, *x, **k)
UI.text, UI.text_centered = w_text, w_tc
I18n.set_lang(1)
leak = []
_real = set()
for _v in a.library.videos:
    _real.add(_v.name); _real.add(__import__("os").path.basename(_v.folder))
def clean(s):
    if not CJK.search(s):
        return True
    if s in ALLOW or any(w and w in s for w in ALLOW):
        return True
    # 列表/顶栏会把长标题 clip() 截断加省略号,拿完整名做子串匹配会假报
    # (实测演示数据“第2集 大约…”被截成“第2集 大…”),所以双向比。
    s0 = s.rstrip("\u2026 ").strip()
    if any(x and (x in s or (s0 and len(s0) >= 4 and x.startswith(s0)))
           for x in _real):
        return True
    return False
for n in ("lib", "lib_folder", "lib_list", "player_empty", "player", "player_fs",
          "settings", "set_group", "set_opts", "about", "guide", "splash"):
    drawn = []
    a.status_msg = ""; a.panel = None
    a.shot(n)
    for t in drawn:
        if clean(t):
            continue
        parts = [p.strip() for p in re.split(r"\s*·\s*", t) if p.strip()]
        if len(parts) > 1 and all(clean(p) for p in parts):
            continue
        leak.append((n, t[:48]))
        print("   [英文残留] %-12s %s" % (n, t[:48]))
UI.text, UI.text_centered = o_text, o_tc
I18n.set_lang(0)
print("   审计完成,残留 %d 条" % len(set(leak)))
sys.exit(0 if not leak else 1)
PY
AUDIT=$?

echo "== 7) 还原用户数据 =="
cp -a "$BK"/*.json /mnt/sdcard/Saves/mu_video/ 2>/dev/null
rm -rf "$BK"
if pgrep -f 'MuMuVideo/main.py' >/dev/null 2>&1; then
  echo "   屏上有 MuMuVideo 在跑,不动它"
else
  echo "   无残留进程"
fi

echo "================================"
[ $AUDIT -eq 0 ] && echo "VERDICT: PASS" || echo "VERDICT: 英文审计未过"
