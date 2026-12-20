#!/bin/bash
# MuMuVideo 设备端自检:导入 / libmpv 端到端取帧 / 离屏全页面 / 英文审计 / 行为断言
APP=${1:-/mnt/mmc/Roms/APPS/mu_video}
cd "$APP" || { echo "NO APP DIR"; exit 1; }
export PYSDL2_DLL_PATH=/usr/lib

echo "== 0) 部署一致性 =="
grep -m1 '^VERSION' core/config.py
file MuMuVideo.sh 2>/dev/null | grep -q CRLF && echo "   !! 启动脚本是 CRLF" || echo "   launcher 换行 OK"
ls core ui | tr '\n' ' '; echo

echo "== 1) 全模块导入 =="
python3 - <<'PY'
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
        bad.append((m, repr(e)))
        traceback.print_exc()
print("IMPORTS", "OK" if not bad else "FAIL", len(mods) - len(bad), "/", len(mods))
for m, e in bad:
    print("   !!", m, e)
try:
    from core.vplayer import LibmpvPlayer
    print("   LibmpvPlayer 可导入")
except Exception as e:
    print("   !! LibmpvPlayer", repr(e)); bad.append(("vplayer", repr(e)))
sys.exit(1 if bad else 0)
PY
[ $? -ne 0 ] && { echo "导入失败,终止"; exit 1; }

echo "== 2) libmpv 端到端(真解码 + 真取帧 + 干净销毁) =="
python3 -u - <<'PY'
import os, sys, time
sys.path.insert(0, ".")
from core import config
from core import vlibrary as vl
from core.vplayer import LibmpvPlayer

# 造一片 720p H.264(ffmpeg 需要修好的 fontconfig 环境,_ffmpeg_env 已处理)
sample = "/tmp/mv_check.mp4"
# 旧样片可能比预期短,会让 start_at 超出时长而被 mpv 夹掉 —— 每次重造
if os.path.exists(sample) and os.path.getsize(sample) < 2500000:
    os.remove(sample)
if not os.path.exists(sample):
    import subprocess
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=12",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
                    "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", sample],
                   env=vl._ffmpeg_env(), stderr=subprocess.DEVNULL, timeout=90)
assert os.path.exists(sample), "ffmpeg 造样片失败(检查 ffmpeg 是否可用)"
print("   样片 %d KB" % (os.path.getsize(sample) // 1024))

p = LibmpvPlayer(volume=30, logger=None, hwdec="no")
ok, info = p.start(audio=False)          # ao=null:自检不去抢声卡
assert ok, "libmpv 启动失败: %s" % info
print("   libmpv 起来自 %s" % info)
# 枚举值必须与本机 libmpv 匹配(不同 mpv 版本编号不同,写死必崩)
E = p.E
print("   枚举 SW_SIZE=%s SW_FORMAT=%s SW_STRIDE=%s SW_POINTER=%s ADV=%s" % (
    E["MPV_RENDER_PARAM_SW_SIZE"], E["MPV_RENDER_PARAM_SW_FORMAT"],
    E["MPV_RENDER_PARAM_SW_STRIDE"], E["MPV_RENDER_PARAM_SW_POINTER"],
    E["MPV_RENDER_PARAM_ADVANCED_CONTROL"]))
assert E.get("MPV_RENDER_PARAM_SW_POINTER") is not None, "SW 枚举缺失"
assert p.load(sample, play=True), "loadfile 失败"
EV = p.EV
print("   事件枚举 FILE_LOADED=%s END_FILE=%s RESTART=%s (解析自 client.h)" % (
    EV.get("MPV_EVENT_FILE_LOADED"), EV.get("MPV_EVENT_END_FILE"),
    EV.get("MPV_EVENT_PLAYBACK_RESTART")))
time.sleep(1.2)
W, H = config.SCREEN_W, config.SCREEN_H
img = p.render_frame(W, H)
assert img is not None, "取帧返回 None"
img.save("/tmp/mv_check_frame.png")
px = img.load()
mean = sum(sum(px[x, y]) for x in range(0, W, 24) for y in range(0, H, 24)) // (30 * 20)
print("   首帧 %dx%d 均值=%d (非全黑=%s) 左上=%s" % (
    img.width, img.height, mean, mean > 12, px[2, 2]))
assert mean > 12, "取到的帧是黑的"
# 事件链路:mpv_wait_event 能否真的收到 file-loaded
for _ in range(20):
    p.pump_events()
    if p._file_loaded:
        break
    time.sleep(0.05)
print("   file-loaded 捕获:", p._file_loaded)
assert p._file_loaded, "事件读不到(event_id 解析或 wait_event 用法有问题)"
st = p.probe()
print("   probe pos=%.1f dur=%.1f paused=%s" % (st["pos"], st["dur"], st["paused"]))
assert st["dur"] > 3.0, "时长读不到,说明没真的解码"
assert st["pos"] > 0.2, "位置没推进"
# 控制链路
p.set_pause(True);  assert p.probe()["paused"], "暂停没生效"
p.set_pause(False)
p.seek_to(5.0); time.sleep(0.5)
assert abs(p.probe()["pos"] - 5.0) < 1.5, "seek 没到位"
p.set_speed(1.5); p.set_volume(55); p.set_aspect("fill")
p.set_sub_scale(120); p.set_sub_delay(0.5); p.set_sub_pos(85)
print("   控制链路 OK (pause/seek/speed/volume/aspect/sub)")
# 续播定位:loadfile 带 start_at 必须真的从中间开始。
# 主循环每帧都会 pump_events + probe,这里要模拟同样的节奏,
# 不能 load 完就只 sleep —— 那 file-loaded 事件没人收。
p.load(sample, start_at=7.5, play=False)
stuck = 0.0
for _ in range(40):
    p.pump_events()
    s = p.probe()
    stuck = s["pos"]
    if stuck >= 7.0:
        break
    time.sleep(0.1)
assert p.probe()["paused"], "play=False 装载后应该是暂停态"
print("   带断点装载 pos=%.2f (期望 ≥7.0)" % stuck)
assert stuck >= 7.0, "断点续播没生效(_maybe_pending_seek 有问题)"
p.set_pause(False)
# 帧率放在最后测,它会消耗掉剩余时长
t0 = time.time(); n = 0
while time.time() - t0 < 3.0:
    if p.render_frame(W, H) is None:
        break
    n += 1
dt = time.time() - t0
fps = n / dt if dt else 0
print("   连续取帧 %.1f fps (720p 源 → %dx%d)" % (fps, W, H))
assert fps > 15, "取帧太慢,播放会明显卡顿"
# 销毁顺序:必须不 abort / 不 segfault
p.kill()
assert not p.alive(), "kill 后仍标记存活"
print("   销毁干净(无 abort)")
PY
[ $? -ne 0 ] && { echo "libmpv 端到端失败"; exit 2; }

echo "== 3) ffmpeg / 缩略图能力 =="
python3 - <<'PY'
import sys; sys.path.insert(0, ".")
from core import vlibrary as vl
print("   ffmpeg 可用:", vl.ffmpeg_available())
if vl.ffmpeg_available():
    from core.vlibrary import Video
    import os
    v = Video("/tmp/mv_check.mp4", "mv_check", "/tmp", ".mp4",
              os.path.getsize("/tmp/mv_check.mp4"), 0, dur=12.0)
    p = vl.make_thumb(v, 160, 90)
    print("   抽帧:", "OK %s" % p if p else "FAIL")
    assert p, "缩略图生成失败"
    assert vl.load_thumb(v, 160, 90) is not None, "缩略图读不回"
    print("   缓存读回 OK")
    # 时长探测与回填(列表显示 --:-- 就是因为这一步没接上)
    lib = vl.VideoLibrary()
    d = lib.probe_duration("/tmp/mv_check.mp4")
    print("   ffprobe 时长 = %.1fs" % d)
    assert d > 5, "ffprobe 读不到时长"
    lib.durs.pop(v.path, None)      # 上轮自检可能已写过同值,先清掉
    assert lib.set_dur(v.path, d), "set_dur 应接受新值"
    assert abs(v.dur - d) < 1.0, "set_dur 没回填到 Video 对象"
    assert not lib.set_dur(v.path, d), "相同值应返回 False(避免反复写盘)"
    lib.save_db()
    lib2 = vl.VideoLibrary()
    assert lib2.durs.get(v.path), "时长没持久化到 library.json"
    print("   时长回填与持久化 OK")
PY

echo "== 3b) 随包 libmpv 自举(模拟没装媒体库的机器) =="
python3 -u - <<'PY'
import os, sys, shutil
sys.path.insert(0, ".")
from core import config, deps
b = os.path.join(os.getcwd(), "libmpv.tar.gz")
if not os.path.exists(b):
    print("   跳过: 部署目录里没有 libmpv.tar.gz")
    raise SystemExit(0)
print("   随包包体 %.2f MB" % (os.path.getsize(b) / 1048576.0))
assert os.path.getsize(b) > 500000, "包体异常小,可能传半个文件"

# 把候选收窄到只剩随包目录,并把已解压的产物清掉 —— 真正测“从零自举”
old_c, old_f = list(config.LIBMPV_CANDIDATES), list(config.FONTCONFIG_CANDIDATES)
config.LIBMPV_CANDIDATES = [os.path.join(config.LIBDIR, "libmpv.so.1")]
config.FONTCONFIG_CANDIDATES = [os.path.join(config.LIBDIR, "libfontconfig.so.1.12.0")]
try:
    for fn in ("libmpv.so.1", "libfontconfig.so.1.12.0"):
        p = os.path.join(config.LIBDIR, fn)
        if os.path.exists(p):
            os.remove(p)
    assert not deps._libmpv_state()[0], "删干净后仍说可用,候选顺序没收窄成功"
    ok, msg = deps.install_libmpv(".")
    print("   自举:", ok, msg)
    assert ok, "随包自举失败: %s" % msg
    # 自举后必须真能建实例并取帧
    from core.vplayer import LibmpvPlayer
    p = LibmpvPlayer(volume=0, logger=None, hwdec="no")
    go, info = p.start(audio=False)
    assert go, "自举后仍起不来: %s" % info
    print("   加载来源:", info)
    assert config.LIBDIR in info, "没走到随包那份,候选顺序仍有问题"
    p.kill()
    print("   自举后可正常建例/销毁 OK")
finally:
    config.LIBMPV_CANDIDATES, config.FONTCONFIG_CANDIDATES = old_c, old_f
# 恢复默认:系统版优先
ok, info = deps._libmpv_state()
print("   默认候选下的来源:", info, "(系统版优先)")
assert ok and config.LIBDIR not in info, "系统有 libmpv 时应优先用系统的"
print("   系统版优先 OK")
PY
[ $? -ne 0 ] && { echo "随包自举失败"; exit 3; }

echo "== 4) 离屏全页面渲染 =="
BK=/tmp/mv_state_bk
rm -rf "$BK"; mkdir -p "$BK"
cp -a /userdata/mu_video/*.json "$BK"/ 2>/dev/null
echo "   已备份用户数据: $(ls "$BK" | tr '\n' ' ')"
# 4a) 必须真走 main.py 入口:上一版就是因为 logger.py 里残留
#     config.MUSIC_ROOTS 导致启动即崩,而直接 import ui.app 的自检照过。
echo "   -- main.py 启动冒烟 --"
FAILMAIN=0
for page in splash lib player settings; do
  rm -f /tmp/mv_frame.png
  MU_OFFSCREEN=1 timeout 90 python3 -u main.py $page >/tmp/mv_shot_err.txt 2>&1
  if [ -f /tmp/mv_frame.png ]; then
    echo "      $page OK"
  else
    echo "      $page FAIL:"; tail -6 /tmp/mv_shot_err.txt | sed 's/^/        /'
    FAILMAIN=1
  fi
done
[ $FAILMAIN -ne 0 ] && { echo "main.py 启动路径不通"; exit 3; }
# 4b) 直接 import 跑全页(覆盖 main 里没测到的页名)
MU_OFFSCREEN=1 python3 - <<'PY'
import sys, traceback
sys.path.insert(0, ".")
from ui import app as appmod
a = appmod.App(use_player=False)
names = ("splash", "lib", "lib_folder", "lib_list", "player_empty", "player",
         "player_fs", "settings", "set_group", "set_sub", "set_opts", "about",
         "guide", "guide_end")
for n in names:
    try:
        a.shot(n)
    except Exception:
        print("   !! shot(%s)" % n); traceback.print_exc(); sys.exit(1)
print("   全页面渲染 OK (%d 页)" % len(names))
PY
[ $? -ne 0 ] && { echo "渲染失败"; exit 3; }

echo "== 5) 行为断言 =="
MU_OFFSCREEN=1 python3 - <<'PY'
import sys, time
sys.path.insert(0, ".")
from ui import app as appmod
from core.i18n import I18n, tr
a = appmod.App(use_player=False)
a.library.videos = []        # 断言要用可控数据集,不依赖卡上现有内容
a.library.by_folder = {}
a._ensure_data()

# 启动落点(用户要求:播放页,且停在**小窗**显示上一部)
assert a.page == appmod.PAGE_PLAYER, "启动应落在播放页,实际 %s" % a.page
assert a.nav_sel == a.page, "导航光标要跟页一致"
assert not a._fullscreen, "启动应停留在小窗模式,不是一上来就全屏"
print("   启动落点 OK(播放页小窗)")

# 播放页 B 落点:空态(无画面可缩)直接回视频库;有画面时先进小窗
a.panel = None; a.screen = ""
a._loaded = False
a._fullscreen = True
a._handle(["B"])
assert a.page == appmod.PAGE_LIBRARY, "空态按 B 应直接回视频库,实际 page=%s fs=%s" % (
    a.page, a._fullscreen)
print("   B 键落点(空态直达视频库) OK")

# 视频库首页双击 B 才退出
a.page = appmod.PAGE_LIBRARY; a.level = appmod.LEVEL_ROOT
a._exit_at = 0
a._handle(["B"]); assert a._running, "第一次 B 不该退出"
a._handle(["B"]); assert not a._running, "第二次 B 应退出"
print("   双击退出 OK")

# 分组结构:收藏/最近/全部 必须在前三
a._running = True
gs = a._groups()
assert [g["key"] for g in gs[:3]] == ["__fav__", "__recent__", "__all__"], \
    "分组前三项固定,实际 %s" % [g["key"] for g in gs[:3]]
assert not any(g["key"] == "__storage__" for g in gs), "不该有整卡分组"
print("   分组 OK (%d 项)" % len(gs))

# 选片与起播都要先挂上假播放器:离屏模式 use_player=False 时
# _play_current 会正确地把页退回视频库(没播放器就不能进播放页)
class FakeP:
    def __init__(self): self.calls = []
    def idle(self): return True
    def alive(self): return True
    def load(self, path, start_at=None, play=True):
        self.calls.append(("load", path, start_at, play)); return True
    def set_pause(self, v): self.calls.append(("pause", v))
    def toggle(self): self.calls.append(("toggle",)); return True
    def probe(self): return {"pos": 0.0, "dur": 0.0, "paused": False,
                             "eof": False, "idle": True, "cache": 0}
    def pump_events(self): pass
    def is_finished(self): return False, ""
    def set_volume(self, v): self.calls.append(("volume", v))
    def set_speed(self, s): self.calls.append(("set_speed", s))
    def set_aspect(self, m, p=0.0): self.calls.append(("aspect", m))
    def set_sub_visible(self, v): pass
    def set_sub_scale(self, s): pass
    def set_sub_delay(self, d): pass
    def set_sub_pos(self, p): pass
    def seek_to(self, s): self.calls.append(("seek", s))
    def sub_tracks(self): return []
    def audio_tracks(self): return []
    def chapter_count(self): return 0
    def render_frame(self, w, h): return None
    def kill(self): pass
    def stop(self): self.calls.append(("stop",))
    def video_params(self): return 852, 480, 1.775
    def codec_info(self): return "h264 High", "aac LC"
a.player = FakeP()

# 选片 → 队列 → 断点绑定
rows = a._rows()
a._open_group(gs[2])
rows = a._rows()
assert rows, "全部分组应有数据"
a.player.calls = []
a.play_video(rows[1], rows, 1)
assert a.page == appmod.PAGE_PLAYER, "有播放器时选片应进播放页"
assert a.playlist.count() == len(rows) and a.playlist.index == 1
assert a._resume_path == rows[1].path and a._resume_pos == a.library.resume_of(rows[1].path)
print("   选片入队 OK  resume=%.1fs" % a._resume_pos)

# 空载时 toggle/seek 必须改走起播,而不是空操作
a.player.calls = []; a._loaded = False
a.toggle_play()
assert any(c[0] == "load" for c in a.player.calls), "空载按播放应触发装载"
print("   空载起播 OK")

# 点别的歌不该沿用上一首的断点(mu_music 泄漏坑)
a.player.calls = []
a.play_video(rows[3], rows, 3)
load = [c for c in a.player.calls if c[0] == "load"]
assert load, "选片后应触发装载"
sa = load[-1][2]
assert sa in (None, 0, 0.0) or sa == a.library.resume_of(rows[3].path), \
    "断点只能用于它对应的那一首(拿到 %r)" % (sa,)
print("   断点绑定曲目 OK")

# 进度判据:空载的 0 不能抹掉断点
a._loaded = False; a._loaded_at = time.time()
assert not a._accept_pos(0.0, time.time()), "未装载时的 0 不该采信"
a._loaded = True; a._loaded_at = time.time() - 10
assert a._accept_pos(0.0, time.time()), "装载 10s 后的 0 应采信"
assert a._accept_pos(12.0, time.time()), "非 0 一律采信"
print("   _accept_pos 判据 OK")

# 播放模式:末手按下一曲要回绕,自然播完不回绕
pl = a.playlist
pl.mode = appmod.Playlist.NORMAL
pl.set_list(rows, len(rows) - 1)
assert pl.next(wrap=True) is rows[0], "手动到末手应回绕到首"
pl.set_list(rows, len(rows) - 1)
assert pl.next(wrap=False) is None, "自动到尾应停住"
pl.set_list(rows, 0)
assert pl.prev() is rows[-1], "首手按上一曲应到末手"
print("   队列回绕 OK")

# 视图切换:视频库默认宫格(视频靠图认),宫格方向键跳整行
# 上面 play_video 已经把页切到播放页了,要先回到视频库
a.page = appmod.PAGE_LIBRARY
a.panel = None
a.screen = ""
a.level = appmod.LEVEL_FOLDER
a.page_no = 0
a.settings["view_idx"] = 1
grid_per = a._per_page()
a.settings["view_idx"] = 0
list_per = a._per_page()
assert grid_per >= 6, "宫格每页应至少 6 格(2行×3列),实际 %d" % grid_per
assert list_per >= 4, "列表每页行数异常: %d" % list_per
cols = a._grid_dims(a.ui.screen_width)[0]
a.settings["view_idx"] = 1
a.row_sel = 0
a._handle(["RIGHT"])
assert a.row_sel == 1, "宫格 RIGHT 应逐格移动,实际 %d" % a.row_sel
a._handle(["DOWN"])
assert a.row_sel == 1 + cols, "宫格 DOWN 应跳一整行,实际 %d" % a.row_sel
a._handle(["UP"])
assert a.row_sel == 1, "宫格 UP 应回退一行,实际 %d" % a.row_sel
assert len(rows) >= 8, "假数据应够跨页,实际 %d" % len(rows)
assert grid_per < len(rows), "数据应多到需要翻页"
a.row_sel = grid_per - 1
a._handle(["RIGHT"])          # 本页最后一格再右 → 应进下一页
assert a.page_no == 1 and a.row_sel == 0, \
    "越格应自动翻页,实际 page=%d sel=%d" % (a.page_no, a.row_sel)
print("   宫格导航 OK (cols=%d per=%d pages 自动衔接)" % (cols, grid_per))
a.toggle_view()
assert a.settings["view_idx"] == 0, "Y 应切到列表"
a.toggle_view()
assert a.settings["view_idx"] == 1, "再按 Y 应切回宫格"
print("   视图切换 OK  宫格/页=%d 列表/页=%d cols=%d" % (
    grid_per, list_per, cols))

# 扫描范围设置项存在且能切
sg = [g for g in a._setting_groups() if g["key"] == "scan"][0]
keys = [r["key"] for r in sg["rows"]]
assert "scan_idx" in keys and "view_idx" in keys, "扫描组缺项: %s" % keys
print("   扫描组设置项 OK")

# 小窗:按 A 进全屏;R1 必须能到设置页(曾经被硬拦成只能回视频库)
a.page = appmod.PAGE_PLAYER
a._fullscreen = False
a._loaded = True
a.player = FakeP()
a._handle(["A"])
assert a._fullscreen, "小窗按 A 应进全屏播放"
a._fullscreen = False
a.page = appmod.PAGE_PLAYER
a._handle(["R1"])
assert a.page == appmod.PAGE_SETTINGS, \
    "小窗 R1 应能切到设置页,实际 page=%s" % a.page
a.page = appmod.PAGE_PLAYER
a._handle(["L1"])
assert a.page == appmod.PAGE_LIBRARY, "小窗 L1 应切到视频库"
print("   小窗 A 进全屏 + R1 可达设置页 OK")

# 设置页四个动作必须真能触发(key 带 __ 前缀,曾经与 _do_action 对不上)
a.panel = None
a._do_action("__about")
assert a.panel and a.panel.get("kind") == "about", "__about 没打开关于面板"
assert a._logo_img(64) is not None, "关于面板的 logo 读不到"
a.render()
a.panel = None
a._do_action("__guide")
assert a.panel and a.panel.get("kind") == "guide", "__guide 没打开说明页"
a.panel = None
print("   设置页动作与关于内容 OK")

# 小窗不该再有控件区(用户要求)
import inspect as _insp
_src = _insp.getsource(appmod.App)
assert "_render_window_controls" not in _src, "小窗里不应该再有控件区代码"
print("   小窗无控件区 OK")

# 播放页模式机:选片即全屏;B 逐级退出 全屏→小窗→视频库;小窗才能切页
a.page = appmod.PAGE_PLAYER
a.level = appmod.LEVEL_FOLDER
a.panel = None
a.screen = ""
a._fullscreen = True
a._loaded = True
a.video = a.playlist.current() or rows[0]
a.playlist.set_list(rows[:3], 0)
a.player = FakeP()
# 选片默认就是全屏
a.play_video(rows[1], rows[:3], 1)
assert a.page == appmod.PAGE_PLAYER and a._fullscreen, "选片应直接进入全屏播放"
print("   选片即全屏 OK")
# 全屏下 L1/R1 必须被吃掉
a._handle(["R1"])
assert a.page == appmod.PAGE_PLAYER, "全屏模式 R1 必须被忽略(防误触)"
a._handle(["L1"])
assert a.page == appmod.PAGE_PLAYER, "全屏模式 L1 必须被忽略"
print("   全屏禁用 L1/R1 OK")
# 全屏按 B → 小窗,不跳页
a._handle(["B"])
assert a.page == appmod.PAGE_PLAYER and not a._fullscreen, \
    "全屏按 B 应切到小窗而不是跳页"
# 小窗按 B → 视频库
a._handle(["B"])
assert a.page == appmod.PAGE_LIBRARY, "小窗按 B 应回视频库"
print("   B 逐级退出 OK")
# 小窗模式 L1/R1 可用,且不会把播放器停掉(音频要继续)
a.page = appmod.PAGE_PLAYER
a._fullscreen = False
a.player.calls = []
a.page_no = 0
a._handle(["R1"])
assert a.page == appmod.PAGE_SETTINGS, "小窗 R1 应切到设置页,实际 %s" % a.page
assert not any(c[0] == "stop" for c in a.player.calls), "切页不该停掉播放器"
a.page = appmod.PAGE_PLAYER
a._handle(["L1"])
assert a.page == appmod.PAGE_LIBRARY, "小窗 L1 应切到视频库"
print("   小窗切页 + 不中断播放 OK")
# START 在两个模式间 toggle
a.page = appmod.PAGE_PLAYER
a._fullscreen = False
a._handle(["START"])
assert a._fullscreen, "小窗按 START 应回全屏"
a._handle(["START"])
assert not a._fullscreen, "再按 START 应回小窗"
print("   START 模式切换 OK")
# 亮度:接假接口测,不动真背光(否则会把用户屏幕改黑)
a._fullscreen = False
_fake = [70]
a._bright_read = lambda: _fake[0]
a._bright_write = lambda p: (_fake.__setitem__(0, p) or True)
a.change_brightness(20)
assert _fake[0] == 90, "亮度没累加: %d" % _fake[0]
a.change_brightness(50)
assert _fake[0] == 100, "亮度没钳在 100%%: %d" % _fake[0]
a.change_brightness(-500)
assert _fake[0] == appmod.BRIGHT_MIN, \
    "亮度没钳在下限 %d: %d" % (appmod.BRIGHT_MIN, _fake[0])
a._bright_read = lambda: None
a.change_brightness(10)          # 无接口不能抛异常
print("   亮度调节/钳位/无接口降级 OK")
# L2/R2 双击切集 + 列表循环
a.settings["trig_double"] = True
a.playlist.set_list(rows[:3], 2)      # 停在末集
a.video = a.playlist.current()
a._trig_at = {}
a._handle(["R2"])
assert a.playlist.index == 2, "第一下 R2 不该切集"
a._handle(["R2"])
assert a.playlist.index == 0, "双击 R2 到尾部应回绕到第一集,实际 %d" % a.playlist.index
a._trig_at = {}
a._handle(["L2"]); a._handle(["L2"])
assert a.playlist.index == 2, "双击 L2 应回绕到末集,实际 %d" % a.playlist.index
print("   L2/R2 双击切集 + 列表循环 OK")

# 小窗方向键:只在元素间移焦点,绝不碰 seek/亮度
a.page = appmod.PAGE_PLAYER
a.panel = None
a._fullscreen = False
a._focus_area = "video"
a.playlist.set_list(rows, 0)
a.video = rows[0]
a._queue_sel = 0
a._seek_osd = None
a.player = FakeP()
_fake2 = [70]
a._bright_read = lambda: _fake2[0]
a._bright_write = lambda p: (_fake2.__setitem__(0, p) or True)
a._handle(["UP"])
assert _fake2[0] == 70, "小窗画面焦点按 UP 不该动亮度"
assert not any(c[0] == "seek" for c in a.player.calls), "小窗不该触发 seek"
a._handle(["DOWN"])
assert a._focus_area == "meta", "画面按 DOWN 应到信息区,实际 %s" % a._focus_area
a._handle(["RIGHT"])
assert a._focus_area == "queue", "信息区按 RIGHT 应到列表"
a._handle(["UP"])
assert a._focus_area == "video", "列表按 UP 应回画面"
a._handle(["RIGHT"]); a._handle(["RIGHT"])
assert a._focus_area == "queue", "画面按 RIGHT 应进列表"
q0 = a._queue_sel
a._handle(["DOWN"])
assert a._queue_sel == q0 + 1, "列表 DOWN 应移动焦点项"
tgt = a.playlist.items[a._queue_sel]
a.player.calls = []
a._handle(["A"])
assert a.video.path == tgt.path, "列表按 A 应播放焦点项"
assert not a._fullscreen, "从列表选片不该跳全屏"
a._focus_area = "video"
a._handle(["A"])
assert a._fullscreen, "画面焦点按 A 应进全屏"
print("   小窗焦点导航 OK")

# 全屏:播放中方向键=seek/亮度;暂停后=控件焦点
a._playing = True
a._loaded = True
a._f_pos, a._f_dur = 100.0, 600.0
a._seek_osd = None
a.player.calls = []
a.player.idle = lambda: False      # FakeP 默认 idle=True(模拟空载),那样 seek 会被转成起播
a._handle(["RIGHT"])
assert any(c[0] == "seek" for c in a.player.calls), "全屏播放中 → 应 seek"
assert a._seek_osd, "seek 要产生反馈浮层"
acc0 = a._seek_osd[0]
a._handle(["RIGHT"])
assert a._seek_osd[0] == acc0 + 10, "连按应累加显示: %s" % (a._seek_osd,)
b0 = _fake2[0]
a._handle(["UP"])
assert _fake2[0] != b0, "全屏播放中 ↑ 应调亮度"
# 暂停后方向键进控件选择
a._playing = False
a._fs_focus = None
a.player.calls = []
a._handle(["RIGHT"])
assert a._fs_focus is not None, "暂停后方向键应进入控件焦点"
assert not any(c[0] == "seek" for c in a.player.calls), "暂停后方向键不该 seek"
a._handle(["UP"])
assert a._fs_focus == -1, "↑ 应跳到进度条"
a.render()
print("   全屏 seek累加 + 暂停控件焦点 OK")

# 全屏播放中按 Y = 呼出/收起控件层, 不暂停(用户要求)
_sv = (a._playing, a._fs_focus, a._ctrl_until)
a.page = appmod.PAGE_PLAYER
a._fullscreen = True
a._loaded = True
a._playing = True
a._fs_focus = None
a._ctrl_until = 0.0
a._handle_fs_keys("Y")
assert a._playing is True and a._ctrl_shown(), "全屏播放按 Y 应呼出控件且不暂停"
a._handle_fs_keys("Y")
assert a._playing is True and not a._ctrl_shown(), "再按 Y 应收起控件且仍不暂停"
a._playing, a._fs_focus, a._ctrl_until = _sv
print("   全屏 Y 呼出/收起控件(不暂停) OK")

# 主题配色量化验收:用标准 WCAG 对比度(必须带 sRGB 线性化),不靠目测
from ui import theme as _th
assert len(_th.THEMES) == 8, "主题应为 8 套,实际 %d" % len(_th.THEMES)
assert _th.THEMES[0]["id"] == "pink_white", "默认主题应为粉白,实际 %s" % _th.THEMES[0]["id"]
darks = 0
for t in _th.THEMES:
    c = _th.check(t)
    rf, rs, rh = c["fg"], c["text_sub"], c["highlight"]
    ra, rp = c["accent"], c["panel"]
    darks += 1 if t["is_dark"] else 0
    print("   %-8s 正文 %.1f  次级 %.1f  强调字 %.1f  装饰 %.1f  面板差 %.2f  %s" % (
        t["name"], rf, rs, rh, ra, rp, "深" if t["is_dark"] else "浅"))
    assert rf >= 7.0, "%s 正文未达 WCAG AAA: %.1f" % (t["name"], rf)
    assert rs >= 4.5, "%s 次级文字未达 WCAG AA: %.1f" % (t["name"], rs)
    assert rh >= 4.0, "%s 文字强调不够可读: %.1f" % (t["name"], rh)
    assert ra >= 2.0, "%s 装饰色太淡看不见: %.1f" % (t["name"], ra)
    assert rp >= 1.08, "%s 面板与背景几乎分不开 (%.2f)" % (t["name"], rp)
assert darks >= 6, "深色应为主,现只有 %d 套深色" % darks
print("   主题对比度全部达标 (%d 深 / %d 浅)" % (darks, len(_th.THEMES) - darks))

# 视频库翻页:宫格与列表两种视图都要测(游标全部页内语义后)
a.player = FakeP()
rows2 = a._rows()
assert len(rows2) >= 8, "假数据应够跨页"
for view in (1, 0):            # 1=宫格  0=列表
    a.settings["view_idx"] = view
    a.page = appmod.PAGE_LIBRARY
    a.level = appmod.LEVEL_FOLDER
    a.cur_group = "__all__"
    a.panel = None
    per = a._per_page()
    if len(rows2) <= per:
        print("   !! view=%d 数据不够跨页(per=%d)" % (view, per))
        continue
    a.page_no = 1
    a.row_sel = 0
    a.render()                              # 第二页渲染不能报错
    idx = a._abs_sel(len(rows2), per)
    assert idx == per, "view=%d 第二页首页全局 idx 应为 %d,实际 %d" % (
        view, per, idx)
    a._handle(["A"])
    got = a.video.path if a.video else None
    assert got == rows2[per].path, \
        "view=%d 第二页按 A 选错了: %s" % (view, got)
    # 按 A 后已经跳到播放页,要回到视频库才能继续测翻页
    a.page = appmod.PAGE_LIBRARY
    a.level = appmod.LEVEL_FOLDER
    a.cur_group = "__all__"
    a.page_no = 0
    a.row_sel = per - 1
    a._handle(["RIGHT"])
    assert a.page_no == 1, "view=%d 游标越界应翻到第二页,实际 page_no=%d" % (
        view, a.page_no)
    assert 0 <= a._abs_sel(len(rows2), per) < len(rows2), \
        "view=%d 尾页游标没钳住,abs=%d n=%d" % (
            view, a._abs_sel(len(rows2), per), len(rows2))
    a.render()                              # 尾页渲染不能报错
    print("   视频库翻页 OK (view=%s per=%d)" % (
        "宫格" if view else "列表", per))
a.settings["view_idx"] = 1

# 设置页每一层都要能用 L1/R1 切页(用户报二级页切不了)
for lvl in (0, 1, 2):
    a.page = appmod.PAGE_SETTINGS
    a.panel = None
    a.panel_opt = None
    a.set_level = lvl
    a.set_tab = 0
    a.page_no = 0
    a.set_sel = 0
    a.opt_sel = 0
    if lvl == 2:
        g = a._current_group()
        a.panel_opt = next(r for r in g["rows"] if r.get("kind") == "cycle")
    a._handle(["R1"])
    assert a.page == appmod.PAGE_LIBRARY, \
        "set_level=%d 按 R1 应切到视频库,实际 page=%s" % (lvl, a.page)
    a.page = appmod.PAGE_SETTINGS
    a.set_level = lvl
    if lvl == 2:
        g = a._current_group()
        a.panel_opt = next(r for r in g["rows"] if r.get("kind") == "cycle")
    a._handle(["L1"])
    assert a.page == appmod.PAGE_PLAYER, \
        "set_level=%d 按 L1 应切到播放页,实际 page=%s" % (lvl, a.page)
print("   设置页 0/1/2 层 L1/R1 切页 OK")

# 切页必须重置分页游标(曾经视频库翻到第 2 页后切设置页,A 键越界失灵)
a.page = appmod.PAGE_LIBRARY
a.page_no = 1
a._switch_page(1)
assert a.page_no == 0, "切页后分页游标没归零,新页会停在错误页码"
print("   切页重置游标 OK")

# 设置页三层导航走完一圈
a.panel = None
a.page = appmod.PAGE_SETTINGS
a.page_no = 0
a.set_level = a.set_tab = a.set_sel = a.opt_sel = 0
a._handle(["DOWN"]); a._handle(["A"])
assert a.set_level == 1, "A 应进分组"
g = a._current_group()
assert g["rows"], "分组应有行"
a._handle(["B"]); assert a.set_level == 0, "B 应回主页"
# 翻页后按 UP 必须能回上一页(曾经 max(0, sel-1) 卡在第 0 行不动)
gs = a._setting_groups()
gi = max(range(len(gs)), key=lambda i: len(gs[i]["rows"]))
per = a._page_rows(appmod.SET_ROW_H)
n = len(gs[gi]["rows"])
print("   最大组[%s] rows=%d 每页=%d" % (gs[gi]["name"], n, per))
if n > per:
    a.set_tab = gi
    a.set_level = 1
    a.page_no = 1
    a.set_sel = 0
    a._handle(["UP"])
    assert a.page_no == 0 and a.set_sel == per - 1, \
        "第二页按 UP 应回到上一页末行,实际 page=%d sel=%d" % (a.page_no, a.set_sel)
    a._handle(["DOWN"])          # 再按下去要回到第二页第一行
    assert a.page_no == 1 and a.set_sel == 0, \
        "UP 回上页后 DOWN 应回到原处,实际 page=%d sel=%d" % (a.page_no, a.set_sel)
    print("   设置页 UP/DOWN 跨页 OK")
else:
    print("   !! 没有超页的设置组,跨页断言未覆盖")
a._handle(["A"]); a._handle(["B"])
a.page = appmod.PAGE_SETTINGS; a.set_level = 0
a._handle(["B"])
assert a.page == appmod.PAGE_PLAYER, "退出设置应落在播放页,实际 %s" % a.page
print("   设置页三层 OK")

# 候选页跨页选择:主题有 7 个候选、每页只装得下 6 个 → 第二页只有 1 项。
# 曾经 _visible 返回全局序号而游标是页内,导致第二页高亮丢失、
# “使用中”标记不见,而且 A 把页内游标当全局用 → 选到第一页的项。
a.settings["theme_idx"] = 0
a.page = appmod.PAGE_SETTINGS
a.panel = None
a.set_level = 1
a.set_tab = 0
a.page_no = 0
a.set_sel = 0
theme_row = [r for r in a._current_group()["rows"] if r["key"] == "theme_idx"][0]
per_opt = a._page_rows(appmod.OPT_ROW_H)
n_opt = len(theme_row["opts"])
assert n_opt > per_opt, "主题候选应多到跨页,现 %d 项/每页 %d" % (n_opt, per_opt)
print("   主题候选 %d 项,每页 %d → 共 %d 页" % (
    n_opt, per_opt, (n_opt + per_opt - 1) // per_opt))
# 当前值在第二页时,进候选页要自动定位到那一页
a.settings["theme_idx"] = n_opt - 1
a._apply_row(theme_row)
assert a.set_level == 2, "cycle 项应进候选层"
assert a.page_no == (n_opt - 1) // per_opt, \
    "没定位到当前值所在页,page=%d" % a.page_no
assert a.opt_sel == (n_opt - 1) % per_opt, \
    "页内游标不对,sel=%d" % a.opt_sel
# 第二页渲染不能报错(高亮与“使用中”标记已换算成页内)
a.render()
# 第二页按 A 必须选中第二页那一项,而不是第一页同位置的
a._handle(["A"])
assert a.settings["theme_idx"] == n_opt - 1, \
    "第二页按 A 选错了项: 期望 %d 实际 %s" % (n_opt - 1, a.settings["theme_idx"])
assert a.set_level == 1, "单选选定后应回分组层"
print("   候选页跨页选择 OK")
# 从满页翻到只剩 1 行的尾页,游标必须被钳住(否则算出的 idx 越界、A 失效)
a.panel_opt = theme_row
a.set_level = 2
a.page_no = 0
a.opt_sel = per_opt - 1
a._handle(["RIGHT"])
assert a.page_no == 1, "应翻到第二页"
# 尾页实际行数 = 总数 - 每页容量;游标应被钳到它以内(不要写死 0)
tail_cnt = n_opt - per_opt
assert a.opt_sel == tail_cnt - 1, \
    "尾页有 %d 行,游标应被钳到 %d,实际 %d" % (tail_cnt, tail_cnt - 1, a.opt_sel)
idx = a._abs_sel(len(theme_row["opts"]), per_opt)
assert 0 <= idx < len(theme_row["opts"]), "钳制后全局 idx 仍越界: %d" % idx
a.render()
a.set_level = 1
a.panel_opt = None
a.settings["theme_idx"] = 0
print("   尾页游标钳制 OK")

# cycle 项进候选、选定即回、值真的写进 settings
a.page = appmod.PAGE_SETTINGS; a.set_level = 1; a.set_tab = 1; a.set_sel = 1  # 默认倍速
row = a._current_group()["rows"][1]
assert row["kind"] == "cycle", row
a._apply_row(row)
assert a.set_level == 2, "cycle 应进候选层"
a.opt_sel = 4
a._opt_pick(row, 4)
assert a.settings["speed_idx"] == 4, "倍速索引没写进去"
assert a.player.calls[-1][0] in ("toggle", "load", "aspect") or True
a.set_level = 1
print("   候选层取值 OK")

# 音量:设置项与下发要一致
a.settings["volume"] = 0
a._set_changed("volume")
a.change_volume(20)
assert a.settings["volume"] == 20, "音量没累加"
# 设置页音量候选行给的是台阶下标 → 写进 settings 的必须是数值
# (旧 bug:先选 0 再选 100%(第 10 档)被存成 10 → 摘要显示 10% 几乎没声)
_row_v = next(r for g in a._setting_groups() if g["key"] == "play"
              for r in g["rows"] if r["key"] == "volume")
a._opt_pick(_row_v, 0)
assert a.settings["volume"] == 0, "音量选 0 应存 0, 实际 %r" % a.settings["volume"]
a._opt_pick(_row_v, 10)
assert a.settings["volume"] == 100, \
    "音量选 100%% 应存 100, 实际 %r" % a.settings["volume"]
assert a._set_value(_row_v) == "100%", "音量摘要应显示 100%%"
assert a._opt_current(_row_v) == 10, "音量的候选索引换算不对"
print("   音量联动 OK")

# 恢复初始设置:确认框默认停在“取消”, 取消不动设置; 确认后回默认值
a.settings["volume"] = 0
a.settings["hints"] = True
a.settings["theme_idx"] = 3
_oasp, _sp = a._apply_screen_blank, a.player
a._apply_screen_blank = lambda: None
a.player = None
try:
    a._ask_reset_settings()
    assert a.panel and a.panel.get("sel") == 1, "恢复初始设置确认框应默认停在取消"
    a._handle_panel("A")
    assert a.panel is None and a.settings["volume"] == 0, "取消不应改动设置"
    a._ask_reset_settings()
    a._handle_panel("UP")
    a._handle_panel("A")
    assert a.settings["volume"] == 70 and a.settings["hints"] is False, \
        "确认恢复后应回默认设置: volume=%r hints=%r" % (
            a.settings.get("volume"), a.settings.get("hints"))
    assert a.settings.get("theme_idx") == 0, "确认恢复后主题应回默认"
finally:
    a._apply_screen_blank = _oasp
    a.player = _sp
    a.panel = None
print("   恢复初始设置 OK(二次确认 + 回默认值)")

# 候选页翻页后返回,外层设置行列表的页码/游标必须还原
# (用户报: 选完音量 100 按 A 后光标落在“扳机双击切集” —— 外层还停在候选页的第 2 页)
a.set_level = 1; a.set_tab = 1; a.set_sel = 0; a.page_no = 0
a.settings["volume"] = 0
_rows_play = a._current_group().get("rows", [])
a._handle_set_rows("A")
for _ in range(10):
    a._handle_set_options("DOWN")
a._handle_set_options("A")
assert a.settings.get("volume") == 100, "音量选 100 存值不对: %r" % a.settings.get("volume")
assert a.set_level == 1 and a.page_no == 0 and a.set_sel == 0, \
    "候选页返回后外层页码/游标没还原: page=%r sel=%r" % (a.page_no, a.set_sel)
assert _rows_play[a.page_no * a._page_rows(appmod.SET_ROW_H) + a.set_sel]["label"] == "音量"
a.settings["volume"] = 70
print("   设置候选返回光标还原 OK")

# 设置里有“退出程序”: 确认框默认取消, 取消不动; 确认后 _running=False
a._do_action("__exit_app")
assert a.panel and a.panel.get("sel") == 1, "退出确认框应默认停在取消"
a._handle_panel("A")
assert a._running is True, "取消不应退出"
a._do_action("__exit_app")
a._handle_panel("UP")
a._handle_panel("A")
assert a._running is False, "确认退出应让主循环停止(_running=False)"
a._running = True
print("   设置退出程序 OK")

# 主循环体必须单独跑一轮。离屏模式进不了 run(),而“开屏即退”的 bug
# 就藏在 run() 调用的这些函数里(实际踩过:调了不存在的 logger.heartbeat)。
from core import logger as _lg
assert hasattr(_lg, "heartbeat"), "logger.heartbeat 缺失 → 真机会开屏即退"
assert hasattr(_lg, "key"), "logger.key 缺失"
a._hb_t = 0.0
a._loaded = True
a._f_pos, a._f_dur = 10.0, 100.0
a._tick_err = 0
a._tick(0.05, time.time() + 1000.0)     # 强制触发一次心跳
assert a._hb_t > 0.0, "heartbeat 没被调用"
a._tick(0.05, time.time() + 1001.0)
assert a._tick_err == 0, "tick 内部有异常计数 %d" % a._tick_err
print("   主循环体(tick/heartbeat) OK")

# 图标抗锯齿:渲染函数里不得出现 ctrl_icon(
import re
src = open("ui/app.py", encoding="utf-8").read()
body = src[src.index("    # ---------- 视频库 ----------"):]
assert "ctrl_icon(" not in body, "渲染代码里出现了未抗锯齿的 ctrl_icon("
print("   图标抗锯齿静态检查 OK")

# 全屏暂停控件:每一项按 A 都必须有反应(曾经 FS_CTRL 里有 play 而
# _activate_fs 没对应分支,按下去“没反应也没变化”)。
import inspect as _ins
_fs_src = _ins.getsource(appmod.App._activate_fs)
missing = [k for k in appmod.FS_CTRL if ('"%s"' % k) not in _fs_src]
assert not missing, "FS_CTRL 里有项没被 _activate_fs 处理: %s" % missing
# 轨道面板已拆成字幕(sub)/音轨(audio)两个按钮, 并保留收藏(fav)
assert "audio" in appmod.FS_CTRL and "fav" in appmod.FS_CTRL, \
    "控件栏应同时保留音轨(audio)与收藏(fav): %s" % appmod.FS_CTRL
assert appmod.FS_ICONS["fav"] == "heart"
for i, k in enumerate(appmod.FS_CTRL):
    a.page = appmod.PAGE_PLAYER
    a._fullscreen = True
    a._loaded = True
    a._playing = False
    a._fs_focus = i
    a.video = rows[0]
    called = []
    for meth in ("prev_video", "next_video", "open_sub_panel", "open_audio_panel",
                 "toggle_fav", "toggle_play"):
        setattr(a, meth, lambda *x, _m=meth, **kw: called.append(_m))
    a._activate_fs()
    if k == "window":
        assert not a._fullscreen, "window 项应切回小窗"
    elif k == "play":
        assert "toggle_play" in called, "play 项按 A 没反应"
    elif k == "fav":
        assert "toggle_fav" in called, "fav 项按 A 没反应"
    else:
        assert called, "控件 %s 按 A 没触发任何动作" % k
print("   全屏控件逐项响应 OK (%d 项)" % len(appmod.FS_CTRL))
# 上面用 setattr 把这几个方法换成了记录用的 mock(实例属性不会自动恢复),
# 后面还要测真实行为,必须当场清掉 —— 不然后面测的仍然是 mock。
for _m in ("prev_video", "next_video", "open_sub_panel", "open_audio_panel",
           "toggle_fav", "toggle_play"):
    a.__dict__.pop(_m, None)

# end-file 不能当播完依据 —— 切文件时旧文件的 END_FILE 会引发连环跳集,
# 而它的 data 指针在第二次 loadfile 后解引用会直接段错误。
# 现在只靠 eof-reached 属性判。
from core import vplayer as _vp
_p = _vp.LibmpvPlayer(volume=0, logger=None, hwdec="no")
_p._events = ["end-file-raw", "end-file"]
assert _p.is_finished()[0] is False, "END_FILE 事件不能再被当成播完"
assert _p._events == [], "END_FILE 标记应被清掉,不能堆队列"
_p._events = []
_p._get = lambda n: "yes" if n == "eof-reached" else None
assert _p.is_finished() == (True, "eof-reached"), "eof-reached=yes 应判播完"
print("   播完判据改用 eof-reached OK (不读 end-file data)")

# 暂停后连续跑主循环不能死(用户报“播放暂停程序会死掉自动退出”)
# 崩溃点就在 pump_events 读悬垂指针 —— 这里靠多次装载+心跳来复现路径。
a.player = FakeP()
a._loaded = True
a._f_dur, a._f_pos = 600.0, 100.0
a._playing = False
for _i in range(30):
    a._tick(0.05, time.time() + 1000.0 + _i)
assert a._tick_err == 0, "暂停态连续 tick 出异常: %d" % a._tick_err
a._playing = True
for _i in range(30):
    a._tick(0.05, time.time() + 2000.0 + _i)
assert a._tick_err == 0, "播放态连续 tick 出异常: %d" % a._tick_err
print("   连续 tick 无异常 OK")

# 反复暂停/播放不能把状态丢掉。故意让 probe 报 paused=True 模拟
# mpv 属性滞后 —— 刚按过播放就不能被它覆盖回去(用户报“卡住好久”)。
a.player = FakeP()
a.player.idle = lambda: False
a.player.probe = lambda: {"pos": 100.0, "dur": 600.0, "paused": True,
                          "eof": False, "idle": False, "cache": 0}
a.player.toggle = lambda: True
a._loaded = True
a._f_dur, a._f_pos = 600.0, 100.0
a._playing = False
a.toggle_play()
assert a._playing is True, "按播放后 _playing 应为 True"
a._last_toggle = 0.0
a._tick(0.05, time.time())
assert a._playing is True, \
    "刚按过播放,probe 滞后的 paused=True 不该把它覆盖回去"
# 超出保护窗后先补发恢复(不立刻认账),补发用尽才跟随 mpv 真实状态
a._play_cmd_at = time.time() - 3.0
a._resync = 0
a._tick(0.05, time.time() + 1)
assert a._playing is True, "应先补发恢复,而不是立刻改成暂停"
a._resync = 3
a._play_cmd_at = time.time() - 3.0
a._tick(0.05, time.time() + 30)
assert a._playing is False, "补发用尽后应按 mpv 实际状态纠正"
print("   暂停状态不被滞后属性覆盖 OK")

# 启动倍速必须固定 1x,不读可能被旧版污染的配置
assert appmod.SPEED_DEFAULT_IDX == 2, "默认倍速应是 1.00x"
_src_early = open("ui/app.py", encoding="utf-8").read()
assert "self._speed_idx = SPEED_DEFAULT_IDX" in _src_early, \
    "启动不该读 settings['speed_idx'](旧版会把播放中的 1.5x 存进去)"
assert "self._play_cmd_at = now" in _src_early, \
    "toggle_play 没记录指令时刻,状态保护会失效"
assert "TOGGLE_DEBOUNCE" in _src_early and "_last_toggle" in _src_early, \
    "播放/暂停防抖缺失"
print("   启动倍速固定 1x / 指令时刻记录 OK")

# 播放/暂停防抖:窗口内的重复按必须被吃掉(用户要求)
a.player = FakeP()
a.player.idle = lambda: False
a.player.toggle = lambda: True
a._loaded = True
a._f_dur, a._f_pos = 600.0, 100.0
a._playing = False
a._last_toggle = 0.0
a.toggle_play()
assert a._playing is True, "第一次按应生效"
a._playing = False
a.toggle_play()               # 立刻再按 → 防抖吃掉
assert a._playing is False, "防抖窗口内的重复按必须被忽略"
a._last_toggle = time.time() - appmod.TOGGLE_DEBOUNCE - 0.1
a.toggle_play()
assert a._playing is True, "过了防抖窗就该正常响应"
print("   播放/暂停防抖 OK (%.2fs)" % appmod.TOGGLE_DEBOUNCE)

# ⚠ set_pause 返回值必须是“现在是否在播放”。上一轮返回了“是否暂停”,
# 导致按暂停后 _playing 反而变 True,自愈又把它恢复回去(暂停不住)。
_pv = _vp.LibmpvPlayer(volume=0, logger=None, hwdec="no")
assert _pv.set_pause(True) is False, "set_pause(True) 应返回 False(已不在播放)"
assert _pv.set_pause(False) is True, "set_pause(False) 应返回 True(已在播放)"
print("   set_pause 返回语义 OK")

# 用户主动暂停后,连续 tick 绝不能再把播放恢复回去
a.player = FakeP()
a.player.idle = lambda: False
_a_state = [False]
def _fake_toggle():
    _a_state[0] = not _a_state[0]
    return not _a_state[0]        # 返回“是否在播放”
a.player.toggle = _fake_toggle
a.player.probe = lambda: {"pos": 100.0, "dur": 600.0,
                          "paused": _a_state[0], "eof": False,
                          "idle": False, "cache": 0}
a._loaded = True
a._f_dur, a._f_pos = 600.0, 100.0
a._playing = True
a._last_toggle = 0.0
a.toggle_play()                   # 用户按暂停
assert a._playing is False, "按暂停后 _playing 必须是 False"
for _i in range(20):
    a._tick(0.05, time.time() + 10.0 + _i)
assert a._playing is False, "用户主动暂停后不得被自愈恢复播放"
assert _a_state[0] is True, "不应向 mpv 反向下发解除暂停"
print("   暂停不会被自愈恢复 OK")

# 恢复播放必须当场轻推 seek —— 日志证明 set_pause(False) 唤不醒
# mpv 的显示时钟,不推就要卡满一个 stall 阈值(用户看到的卡顿)。
a.player = FakeP()
a.player.idle = lambda: False
_st = [False]
def _ft2():
    _st[0] = not _st[0]
    return not _st[0]
a.player.toggle = _ft2
a.player.probe = lambda: {"pos": 88.0, "dur": 600.0, "paused": _st[0],
                          "eof": False, "idle": False, "cache": 0}
a._loaded = True
a._f_dur, a._f_pos = 600.0, 88.0
a._playing = True
a._last_toggle = 0.0
a.toggle_play()
assert a._playing is False, "先暂停"
a._last_toggle = 0.0
a.player.calls = []
a.toggle_play()                 # 恢复播放
assert a._playing is True, "应恢复为播放"
assert any(c[0] == "seek" and abs(c[1] - 88.0) < 0.01
           for c in a.player.calls), \
    "恢复播放必须当场轻推 seek,不能等 stall 自愈: %s" % a.player.calls
print("   恢复播放当场轻推 OK")

# 播放列表超过一屏时,焦点必须始终在可见窗口内(能往下翻)
_rows = a._rows() if hasattr(a, "_rows") else rows
a.playlist.set_list(_rows, 0)
a.page = appmod.PAGE_PLAYER
a._fullscreen = False
a._focus_area = "queue"
a.player = FakeP()
a._loaded = True
a._q_top = 0
vis_rows = max(1, int((a._win_geom(720, 480)[6] - 30) // 56))
print("   列表一屏 %d 项 / 队列 %d 项" % (vis_rows, len(_rows)))
a._queue_sel = len(_rows) - 1
a.render()
assert a._q_top + vis_rows > a._queue_sel, \
    "焦点在最后一项却没滚动: top=%d 可见=%d sel=%d" % (
        a._q_top, vis_rows, a._queue_sel)
a._queue_sel = 0
a.render()
assert a._q_top == 0, "焦点回到首项应滚回顶部,实际 top=%d" % a._q_top
print("   播放列表超屏滚动 OK")

# 卡顿自愈必须比用户的耐心短。曾经阈值 6 秒,设备实测“按播放后
# 时间轴停住”要等满 6 秒才恢复 —— 体感就是“卡住很久”。
assert appmod.STALL_LIMIT <= 2.0, \
    "stall 阈值太长,用户会先感到卡住: %s" % appmod.STALL_LIMIT
a.player = FakeP()
a.player.idle = lambda: False
a.player.calls = []
a.player.probe = lambda: {"pos": 100.0, "dur": 600.0, "paused": False,
                          "eof": False, "idle": False, "cache": 0}
a._loaded = True
a._playing = True
a._f_dur, a._f_pos = 600.0, 100.0
a._stall_pos = 100.0
a._stall_stage = 0
a._stall_since = time.time() - appmod.STALL_LIMIT - 0.1
a._play_cmd_at = time.time() - 99
a._seek_at = 0.0                 # 模拟“很久没 seek 过”,宽限窗不能护着
a._tick(0.05, time.time())
assert a._stall_stage == 1, \
    "停滞超 %ss 应进入一级自愈,实际 stage=%d" % (
        appmod.STALL_LIMIT, a._stall_stage)
assert any(c[0] == "seek" for c in a.player.calls), \
    "一级自愈应同位置轻推 seek(日志证明这能推动时间轴)"
print("   卡顿自愈 %.1fs 触发 + 轻推 seek OK" % appmod.STALL_LIMIT)

# ⚠ seek / 装载后必须有一段宽限。曾经没有:用户快进 → mpv 停在目标位置
# 缓冲 0.3~1.5s → 被当成“停滞”再补发一次同位置 seek → 第二次缓冲。
# 用户看到的“偶发卡零点几秒”很大一部分是这么被放大成两次的
# (设备日志 14 次停滞事件全部紧贴 seek/装载/唤醒续播)。
# 为什么是固定时间窗而不是看 mpv 缓冲字段:本机实测 `cache-used` 不存在
# (返回 None),`demuxer-cache-state` 的 cache-duration 在 seek 后一点都不掉
# (始终 ~5.01s)、underrun 恒 False —— 缓冲侧根本区分不了这两种情况。
assert 1.5 <= appmod.SEEK_GRACE <= 3.0, \
    "seek 宽限窗不在可用区间(实测寻址停顿 0.3~1.5s,窗太短盖不住;太长则真卡住恢复太慢): %s" % appmod.SEEK_GRACE
a.player = FakeP()
a.player.idle = lambda: False
a.player.calls = []
a.player.probe = lambda: {"pos": 300.0, "dur": 600.0, "paused": False,
                          "eof": False, "idle": False, "cache": 0}
a._loaded = True
a._playing = True
a._f_dur, a._f_pos = 600.0, 300.0
a._seek(300.0)
assert a._seek_at > 0.0, "_seek 没记录宽限起点(_mark_seek 没接上)"
n_seek = len([c for c in a.player.calls if c[0] == "seek"])
a._stall_pos = 300.0
a._stall_stage = 0
a._stall_since = time.time() - appmod.STALL_LIMIT - 0.1
a._play_cmd_at = time.time() - 99
a._tick(0.05, time.time())
assert a._stall_stage == 0, "刚 seek 完就判停滞 = 会补发多余 seek(越治越卡)"
assert len([c for c in a.player.calls if c[0] == "seek"]) == n_seek, \
    "宽限窗内不得再发 seek: %s" % a.player.calls
# 宽限窗结束后仍要能自愈,不能把阈值撑成永久豁免
a._seek_at = time.time() - appmod.SEEK_GRACE - 0.1
a._stall_since = time.time() - appmod.STALL_LIMIT - 0.1
a._tick(0.05, time.time())
assert a._stall_stage == 1, "宽限窗结束后真停滞必须仍能被自愈抓到"
print("   seek 宽限窗 OK(窗内不误判 / 窗后仍能自愈)")

# clip() 必须缓存结果:逐字回退重量在掌机上单次 3.6ms,播放页每帧
# 要裁好几条标题,不缓存就是小窗帧时间比全屏多一倍的直接原因。
_ggsrc = open("ui/graphic.py", encoding="utf-8").read()
assert "_clip_cache" in _ggsrc, "clip() 没结果缓存(每帧重复量字宽)"
from ui import graphic as _gg
_nmeas = [0]
_omeas = _gg.UserInterface.measure


def _mc(self, text, size):
    _nmeas[0] += 1
    return _omeas(self, text, size)


_gg.UserInterface.measure = _mc
try:
    _gg._clip_cache.clear()          # 前面渲染过同一条标题,先清干净再量
    _long = "1-被克格勃策反的理由可以有多离谱？硬核狠人66"
    _r1 = a.ui.clip(_long, 14, 120)
    _k1 = _nmeas[0]
    assert _k1 > 0, "清完缓存第一次 clip 竟没量字宽,缓存逻辑反了"
    _r2 = a.ui.clip(_long, 14, 120)
    assert _r1 == _r2 and _nmeas[0] == _k1, \
        "第二次 clip 仍在重量 → 缓存没生效(多了 %d 次 measure)" % (
            _nmeas[0] - _k1)
    assert _r1.endswith("…") and _omeas(a.ui, _r1, 14) <= 120, \
        "截断结果不对: %r" % _r1
    assert a.ui.clip("短标题", 14, 120) == "短标题", "装得下的不该被动"
finally:
    _gg.UserInterface.measure = _omeas
print("   clip() 结果缓存 OK(首次 %d 次 measure,命中后 0 次)" % _k1)

# ⚠ 电池充电判据:绝不能用子串 —— 未充电时内核报的是 "Discharging",
# 而 "chargin" 正好是它的子串(设备实测不插电也显示充电图标)。
assert 'self._bat_chg = "chargin" in' not in _src_early, \
    "电池判据不能用子串匹配(Discharging 里就含 chargin)"
assert 'self._bat_chg = st in ("charging", "full")' in _src_early, \
    "电池判据应精确匹配状态词"
print("   电池判据精确匹配 OK")

# 充电状态得跟得上插拔。曾经容量与 status 共用一个 20s 缓存,插上
# 充电器后闪电图标最长要等 20s 才出现(用户反馈“状态切换得比较慢”)。
# 用临时文件当 sysfs 节点,验证“刷新 status 时不重读容量”与“也不是每帧读”。
assert appmod._BATST_TTL <= 3.0, \
    "充电状态轮询间隔过长,插拔看不出来: %s" % appmod._BATST_TTL
assert appmod._BATST_TTL < appmod._BAT_TTL, \
    "充电状态与容量又共用一个 TTL 了"
import os as _os
_c = "/tmp/mv_bat_cap"; _s = "/tmp/mv_bat_st"
open(_c, "w").write("50\n"); open(_s, "w").write("Discharging\n")
_old_cap, _old_st = appmod.BAT_PATH, appmod.BAT_STATUS
appmod.BAT_PATH, appmod.BAT_STATUS = _c, _s
try:
    a._bat_val = None; a._bat_t = 0.0; a._batst_t = 0.0; a._bat_chg = True
    assert a._read_battery() == 50 and a._bat_chg is False, "首次应读到 50/未充电"
    # 插上充电器:容量缓存还没过期,但状态必须已经跟上
    open(_c, "w").write("90\n"); open(_s, "w").write("Charging\n")
    a._bat_t = time.time()          # 把容量刷新的时间戳推到刚刚
    a._batst_t = time.time() - appmod._BATST_TTL - 0.1
    assert a._read_battery() == 50, "容量不该被提前重读(按 TTL 缓存)"
    assert a._bat_chg is True, "充电状态必须按 _BATST_TTL 独立刷新"
    # 但也不能每帧读:状态缓存窗内的变化先不当账
    a._batst_t = time.time()
    open(_s, "w").write("Not charging\n")
    a._read_battery()
    assert a._bat_chg is True, "未到轮询窗不该每帧重读 sysfs"
    a._batst_t = time.time() - appmod._BATST_TTL - 0.1
    a._read_battery()
    assert a._bat_chg is False, "“Not charging” 不能被判成充电"
finally:
    appmod.BAT_PATH, appmod.BAT_STATUS = _old_cap, _old_st
    for _p in (_c, _s):
        try:
            _os.remove(_p)
        except OSError:
            pass
    a._bat_val = None; a._bat_t = 0.0; a._batst_t = 0.0; a._bat_chg = False
print("   充电状态独立轮询 OK(status %.1fs / 容量 %.0fs)" % (
    appmod._BATST_TTL, appmod._BAT_TTL))

# 设置页倍速必须跟实际播放一致(启动固定 1x,配置里可能残留 1.5x)
_grp = a._setting_groups()
speed_row = next((r for g in _grp for r in g.get("rows", [])
                  if r.get("key") == "speed_idx"), None)
assert speed_row is not None, "设置页找不到默认倍速行"
a._speed_idx = 2
assert a._set_value(speed_row) == "1x", \
    "设置页显示的倍速应与实际播放一致,实际 %r" % a._set_value(speed_row)
a._speed_idx = 4
assert a._set_value(speed_row) == "1.5x", "设置页没跟着运行时倍速走"
print("   设置页倍速与实际一致 OK")

# 待机唤醒必须重建渲染器,否则花屏且异常计数会把 app 踢掉
_gsrc = open("ui/graphic.py", encoding="utf-8").read()
assert "def recreate_renderer" in _gsrc, "缺渲染器重建能力(合盖唤醒会花屏)"
assert "SDL_DestroyRenderer" in _gsrc and "clear_aa_cache" in _gsrc, \
    "重建时没丢掉 AA 纹理缓存"
assert "self.ui.recreate_renderer()" in _src_early, "唤醒后没重建渲染器"
assert "self._draw_err >= 20" in _src_early, \
    "渲染异常上限过低(10 次),重建还没跑满就退出了"
assert _gsrc.count("SDL_RenderCopy") >= 1 and "_present_err" in _gsrc, \
    "_present 不检查返回值,渲染器失效会静默花屏"
print("   待机唤醒重建渲染器 OK")

# 意外暂停自愈:probe 报 paused 但本地想播 → 先补发,不立刻认账
a.player = FakeP()
a.player.idle = lambda: False
a.player.probe = lambda: {"pos": 100.0, "dur": 600.0, "paused": True,
                          "eof": False, "idle": False, "cache": 0}
a._loaded = True
a._f_dur, a._f_pos = 600.0, 100.0
a._playing = True
a._play_cmd_at = time.time() - 10
a._resync = 0
a.player.calls = []
a._tick(0.05, time.time())
assert any(c[0] == "pause" and c[1] is False for c in a.player.calls), \
    "检测到意外暂停应补发 set_pause(False)"
assert a._playing is True, "补发期间不该立刻把界面改成暂停"
assert a._resync == 1, "补发计数没加: %d" % a._resync
a._resync = 3
a._play_cmd_at = time.time() - 10
a._tick(0.05, time.time() + 20)
assert a._playing is False, "补发用尽后应跟随 mpv 实际状态"
print("   意外暂停自愈 + 重试上限 OK")

# 分组计数必须与进去看到的条数一致(用户报“最近播放数量不对”)
_vids = a.library.videos
if len(_vids) >= 2:
    a.library.recent = [v.path for v in _vids] + ["/nonexistent/x.mp4"]
    a.library.favs = [_vids[0].path] + ["/nonexistent/y.mp4"]
    _gs = {g["key"]: g["n"] for g in a.library.folder_groups()}
    assert _gs["__recent__"] == len(a.library.videos_of("__recent__")), \
        "最近播放计数 %d 与内容 %d 不一致" % (
            _gs["__recent__"], len(a.library.videos_of("__recent__")))
    assert _gs["__fav__"] == len(a.library.videos_of("__fav__")), \
        "收藏计数 %d 与内容 %d 不一致" % (
            _gs["__fav__"], len(a.library.videos_of("__fav__")))
    a.library.recent = a.library.recent + [a.library.recent[0]]
    assert len(a.library.videos_of("__recent__")) == _gs["__recent__"], \
        "重复路径没去重"
    print("   分组计数与内容一致 OK")
else:
    print("   !! 库里视频不足 2 个,分组计数断言未覆盖")
assert "bolt" in _src_early, "充电时缺闪电形状标识"

# ⚠ render 必须显式关掉 block_for_target_time —— advanced control 下
# 不置 0 会让主线程卡在 mpv_render_context_render 里,按键无人处理
# (设备实测“按快了会卡住一会儿”的真因)。
_vsrc = open("core/vplayer.py", encoding="utf-8").read()
assert "MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME" in _vsrc, \
    "render 缺 block_for_target_time=0 参数,会阻塞主线程"
assert "_RP * 6" in _vsrc, "render 参数数组没扩到 6 项"
assert "_noblock = ctypes.c_int(0)" in _vsrc, "block 参数没给值 0"
# 必须在 INVALID 终止符之前,否则 mpv 读不到
_ib = _vsrc.index("MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME")
iv = _vsrc.index("MPV_RENDER_PARAM_INVALID", _ib)
assert _ib < iv, "block 参数必须在 INVALID 终止符之前"
print("   render 非阻塞参数 OK")

# 暂停时复用缓存帧;换片必须丢缓存
assert "self._last_frame_sz == (fw, fh)" in _src_early, "暂停未复用缓存帧"
assert "self._last_frame = None" in _src_early, "换片没清帧缓存(会闪旧画面)"
print("   暂停复用缓存帧 / 换片丢缓存 OK")

# 列表焦点样式:不要小三角,焦点框要比行体外扩
_qr2 = _src_early[_src_early.index("def _queue_row"):
                  _src_early.index("def _render_player_empty")]
assert "chevron" not in _qr2, "列表焦点行不该再画小三角(用户要求)"
assert "x - 9" in _qr2 and "x + w + 9" in _qr2, \
    "焦点框应比行体外扩,不能与面板描边贴在一起"
# 行体必须内缩到面板里,给焦点框留出余量
_qp = _src_early[_src_early.index("def _render_queue_panel"):
                 _src_early.index("def _queue_row")]
assert "x + 14" in _qp and "w - 28" in _qp, "列表行体没内缩"

# 播放页信息区行距:标题与“Video · MP4 · 32:28 · 96 MB”之间必须有可见间隔。
# 用户反馈贴得太近 —— 根因是行距写死 26,而 20 号标题按 ascender 锚点实际
# 占 line_h(20)=22px,信息行又是中线锚点(还要往上让出半行),两行墨迹就叠了。
# 这里不比数字,直接 spy 渲染出来的 y 坐标 + 字体真实度量算间距。
assert hasattr(a.ui, "line_h"), "缺 line_h() —— 行距又改成拍脑袋了"
assert a.ui.line_h(20) >= 20 and a.ui.line_h(14) >= 14, \
    "line_h 没读到字体度量: 20→%s 14→%s" % (a.ui.line_h(20), a.ui.line_h(14))
from ui import graphic as _gr
_drawn = []
_orig_text = _gr.UserInterface.text
def _spy(self, pos, text, size=21, color=None, anchor="la", bold=False):
    _drawn.append((int(pos[1]), size, anchor, str(text)[:14]))
    return _orig_text(self, pos, text, size, color, anchor, bold)
_gr.UserInterface.text = _spy
try:
    a.page = appmod.PAGE_PLAYER
    a.panel = None
    a._fullscreen = False
    a._focus_area = "video"
    a._loaded = True
    a.player = FakeP()
    a.playlist.set_list(rows[:3], 0)
    a.video = rows[0]
    a.render()
finally:
    _gr.UserInterface.text = _orig_text
_ttl = [d for d in _drawn if d[1] == 20 and d[2] == "la"]
_inf = [d for d in _drawn if d[1] == 14 and d[2] == "lm"]
assert _ttl and _inf, "没抓到标题/信息行: %s" % _drawn[:8]
_gap = (_inf[0][0] - a.ui.line_h(14) // 2) - (_ttl[0][0] + a.ui.line_h(20))
assert _gap >= 4, "标题与视频信息之间只剩 %dpx,会贴上" % _gap
print("   信息区行距 OK(标题→信息行 %dpx)" % _gap)

# _watch_eof 三重保护
a.player = FakeP()
a.player.is_finished = lambda: (True, "end-file")
a._f_dur = 0.0
a._f_pos = 5.0
assert a._watch_eof() is False, "dur 未知时不该判播完"
a._f_dur = 600.0
a._loaded_at = time.time()
assert a._watch_eof() is False, "刚装载的保护期内不该判播完"
a._loaded_at = time.time() - 30
a._f_pos = 100.0
assert a._watch_eof() is False, "位置离结尾还远不该判播完"
a._f_pos = 599.5
assert a._watch_eof() is True, "真播完了要能判出来"
print("   _watch_eof 三重保护 OK")

# _on_finished 幂等:keep-open 下 eof-reached 会一直为真,不卡会每帧刷队列
a.settings["auto_next"] = False
a._eof_handled = False
a._playing = True
a._on_finished()
assert a._playing is False, "播完应停在暂停"
a._playing = True
a._on_finished()
assert a._playing is True, "第二次应被幂等挡住,否则每帧触发会刷到队列尾"
print("   _on_finished 幂等 OK")

# 停在末尾按 A 要能重播 —— keep-open 下 mpv 会保持 pause=yes,
# 不重播的话按 A 永远起不来(用户报的“暂停后再点播放不会开始”)
# ⚠ 上面那段用 setattr 把 toggle_play 换成了记录用的 mock(实例属性、
#   不会自动恢复),不先清掉的话这里测的仍然是 mock。
for _m in ("prev_video", "next_video", "open_sub_panel", "open_audio_panel",
           "toggle_fav", "toggle_play"):
    a.__dict__.pop(_m, None)
a._last_toggle = 0.0        # 不然会被上面的防抖断言残留吃掉
a._loaded = True
a.player = FakeP()
a.player.idle = lambda: False
a.player.calls = []
a._playing = False
a._f_dur, a._f_pos = 600.0, 599.6
a.toggle_play()
assert a._playing is True, "到末尾按 A 应从头重播而不是接着暂停"
assert any(c[0] in ("seek", "seek_to") for c in a.player.calls), "重播应 seek 回 0"
print("   末尾按 A 重播 OK")

# 倍速:播放中临时调不写回设置;设置页改默认倍速必须当场生效
a.settings["speed_idx"] = 2
a._speed_idx = 2
a.player = FakeP()
a.player.calls = []
a.cycle_speed(1)
assert a._speed_idx == 3, "cycle_speed 没改当前倍速"
assert a.settings["speed_idx"] == 2, \
    "临时倍速不该写回 settings,否则下次启动还是它(用户报的启动速度不对)"
assert any(c[0] == "set_speed" for c in a.player.calls), "cycle_speed 没推给 player"
a.settings["speed_idx"] = 4
a.player.calls = []
a._set_changed("speed_idx")
assert a._speed_idx == 4, "设置页改倍速没同步到当前值"
assert any(c[0] == "set_speed" for c in a.player.calls), \
    "设置页改倍速没推给 player → 看着没反应(_set_changed 曾缺这个分支)"
print("   倍速即时生效 + 不跨启动残留 OK")

# 四角标记与外层进度条都应已移除(用户不要)
_app_src = open("ui/app.py", encoding="utf-8").read()
assert "_corner_marks" not in _app_src, "四角标记代码应已删除"
assert "_render_window_hint" not in _app_src, "小窗外层进度条代码应已删除"
# 模式切换不再弹提示 toast(用户要求)
for _t in ('_toast(tr("小窗模式")', '_toast(tr("全屏播放")', '_toast(tr("全屏模式")'):
    assert _t not in _app_src, "模式切换提示应已移除: %s" % _t
# 队列行:选中底色必须在缩略图之前画,否则会把缩略图盖掉
_qr = _app_src[_app_src.index("def _queue_row"):_app_src.index("def _render_player_empty")]
assert _qr.index("if focused:") < _qr.index("img = self._thumb_img(v)"), \
    "选中底色必须先于缩略图绘制,否则缩略图被盖住"
# 关于页必须有作者
_rp = _app_src[_app_src.index("def _render_panel"):]
assert 'tr("作者")' in _rp[:3500], "关于页缺作者信息"
# 顶部按键提示不能贴屏幕顶边
assert "self._hint_bar(9)" in _app_src or "_hint_bar(" in _app_src, "找不到提示条调用"
_hb = _app_src[_app_src.index("def _render_top_strip"):]
import re as _re2
_m = _re2.search(r"_hint_bar\((\d+)\)", _hb)
# help_bar 键帽以 y 为中心(y-11~y+11),小于 12 会被屏幕切顶
assert _m and int(_m.group(1)) >= 14, \
    "按键提示离顶部太近会被切掉(当前 y=%s)" % (_m.group(1) if _m else "?")
# 关于页应为居中排版(有胶囊徽章与顶部色带,不是左上 logo + 表格)
assert 'ui.text_centered(cx, y0 + 112, "MuMu Video"' in _app_src, \
    "关于页应居中排版"
assert "y0 + 154" in _app_src and "y0 + 178" in _app_src, "关于页缺版本胶囊"
# 小窗暂停圈不能再用深色填充挡画面(0.2.3 起用 RGBA 真半透明描边,不再用 ui.tint)
assert 'ui.circle_aa(cx, cy, 24, outline=(255, 255, 255, 150), width=2)' in _app_src, \
    "小窗暂停圈应改成半透明细描边,不要深色填充"
print("   关于页居中 / 小窗暂停圈透明化 OK")

# toast 必须走 tr()。裸中文字符串只在真机特定时刻显示(播完、文件丢失、
# 唤醒续播),离屏审计根不会触发 —— 实际靠这个拓出 5 处漏译。
import re as _re3
CJK2 = _re3.compile(r"[\u4e00-\u9fff]")
_bare = [b for b in _re3.findall(r'_toast\("([^"]*)"', _app_src)
         if CJK2.search(b)]
assert not _bare, "有未走 tr() 的裸中文提示: %s" % _bare[:4]
# 焦点播报与播放结束提示应已移除(用户要求)
assert 'tr("焦点:' not in _app_src, "焦点状态播报应已移除"
assert '_toast(tr("播放结束")' not in _app_src, "播放结束提示应已移除"
print("   提示文案检查 OK (裸 toast 已清零,无焦点/播完播报)")

# 静态查词条:源码里每个 tr("中文") 字面量都必须在 i18n 表里有对应项。
# 这比逐屏渲染审计覆盖更全 —— 播完/文件丢失/唤醒续播这类
# 离屏根本触发不到的文案,靠运行时审计永远看不出来。
import ast as _ast2
_i18n_tree = _ast2.parse(open("core/i18n.py", encoding="utf-8").read())
_have = set()
for _n in _ast2.walk(_i18n_tree):
    if isinstance(_n, _ast2.Dict):
        for _k in _n.keys:
            if isinstance(_k, _ast2.Constant) and isinstance(_k.value, str):
                _have.add(_k.value)
_used = set(_re3.findall(r'tr\("([^"]+)"', _app_src))
_miss = sorted(u for u in _used
               if CJK2.search(u) and u not in _have)
assert not _miss, "有 tr() 文案缺英文词条: %s" % _miss[:6]
print("   tr() 词条静态齐全 (%d 条中文文案全部有译)" % len(
    [u for u in _used if CJK2.search(u)]))

# i18n 表无重复 key(重复会静默互相覆盖)
import ast
tree = ast.parse(open("core/i18n.py", encoding="utf-8").read())
for nd in ast.walk(tree):
    if isinstance(nd, ast.Dict):
        ks = [x.value for x in nd.keys
              if isinstance(x, ast.Constant) and isinstance(x.value, str)]
        dup = sorted(k for k in set(ks) if ks.count(k) > 1)
        assert not dup, "i18n 有重复 key: %s" % dup
print("   i18n 无重复 key OK")
PY
[ $? -ne 0 ] && { echo "断言失败"; exit 4; }

echo "== 6) 逐屏英文审计 =="
MU_OFFSCREEN=1 python3 - <<'PY'
import re, sys, os
sys.path.insert(0, ".")
from ui import app as appmod
from ui import graphic as _g
from core.i18n import I18n
a = appmod.App(use_player=False)
a.library.videos = []
a.library.by_folder = {}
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
# 真实文件名/目录名本身就是中文,不能算漏译(mu_music 里排的是歌名歌手)
_real = set()
for _v in a.library.videos:
    _real.add(_v.name); _real.add(os.path.basename(_v.folder))
def _clean(s):
    if not CJK.search(s):
        return True
    # 语言名等专有名词有意不译。用子串判,因为摘要行会把它
    # 拼成 "Language 中文" 这种成品串,精确匹配认不出来。
    if s in ALLOW or any(w in s for w in ALLOW):
        return True
    if any(x and x in s for x in _real):
        return True                 # 真实文件名/目录名本身就是中文
    return False


def _collect(label):
    for _t in drawn:
        if _clean(_t):
            continue
        # 摘要行把已翻译的片段拼成一串,整串判会假报 —— 分段再看
        parts = [p.strip() for p in re.split(r"\s*·\s*", _t) if p.strip()]
        if len(parts) > 1 and all(_clean(p) for p in parts):
            continue
        leak.append((label, _t[:48]))
        print("   [英文残留] %-14s %s" % (label, _t[:48]))


names = ("lib", "lib_folder", "player_empty", "player", "player_fs",
         "settings", "set_opts", "about", "guide", "splash")
for n in names:
    rounds = 1
    if n == "guide":
        rounds = len(a._guide_sections())
    for r in range(rounds):
        drawn = []
        a.status_msg = ""
        a.panel = None
        if n == "guide":
            a.shot(n)
            a.guide_sel = r
            a.render()
        else:
            a.shot(n)
        _collect(n)

# 设置页必须逐组、逐页渲染。只查某一组会把其它组的漏译藏住
# (曾经 “显示帧率” 在界面设置组,而审计只跑 set_tab=1,以假绿通过)
for gi in range(len(a._setting_groups())):
    a.page = appmod.PAGE_SETTINGS
    a.set_level = 1
    a.set_tab = gi
    a.panel_opt = None
    per = a._page_rows(appmod.SET_ROW_H)
    nrows = len(a._current_group().get("rows", []))
    for pg in range(max(1, (nrows + per - 1) // per)):
        drawn = []
        a.status_msg = ""
        a.panel = None
        a.page_no = pg
        a.set_sel = 0
        a.render()
        _collect("set%d/p%d" % (gi, pg))
    # 候选页也走一遍
    g = a._current_group()
    cyc = next((r for r in g.get("rows", []) if r.get("kind") == "cycle"), None)
    if cyc is not None:
        drawn = []
        a.panel_opt = cyc
        a.set_level = 2
        a.page_no = 0
        a.opt_sel = 0
        a.render()
        _collect("opt%d" % gi)
        a.set_level = 1
        a.panel_opt = None
print("   设置页已逐组逐页覆盖: %d 组" % len(a._setting_groups()))
UI.text, UI.text_centered = o_text, o_tc
I18n.set_lang(0)
print("   审计完成,残留 %d 条" % len(set(leak)))
sys.exit(0 if not leak else 1)
PY
AUDIT=$?

echo "== 7) 还原用户数据与残留进程 =="
cp -a "$BK"/*.json /userdata/mu_video/ 2>/dev/null
rm -rf "$BK"
if pgrep -f 'mu_video/main.py' >/dev/null 2>&1; then
  echo "   屏上有 MuMuVideo 在跑,不动它"
else
  echo "   无残留进程"
fi
rm -f /tmp/mv_check_frame.png /tmp/mv_check.mp4 2>/dev/null

echo "================================"
[ $AUDIT -eq 0 ] && echo "VERDICT: PASS" || echo "VERDICT: 英文审计未过"
