#!/bin/bash
# 用我们自己的 MpvPlayer 跑一遍真实播放:启动→加载→位置是否前进→暂停/恢复→退出
cd /mnt/mmc/Roms/APPS/mu_music || exit 1
export PYSDL2_DLL_PATH=/usr/lib
python3 - <<'PY'
import glob, os, time
from core import config
from core.player import MpvPlayer

songs = glob.glob("/mnt/mmc/Music/Creation/*.mp3")
if not songs:
    print("!! 没有测试曲目")
    raise SystemExit(1)
path = songs[0]
print("测试曲目:", os.path.basename(path)[:50])

p = MpvPlayer(config.MPV_SOCKET, 60)
ok = p.start()
print("1) mpv 启动:", "OK" if ok else "FAIL", " alive=", p.alive())
if not ok:
    raise SystemExit(1)

p.load(path, play=True)
time.sleep(2.5)
t1 = p.position()
d = p.duration()
time.sleep(2.0)
t2 = p.position()
print("2) 时长=%s  position %.2f -> %.2f" % (d, t1, t2))
print("   播放推进:", "OK" if t2 > t1 + 0.5 else "FAIL(时间不走)")

p.pause()
time.sleep(0.6)
print("3) 暂停生效:", "OK" if p.is_paused() else "FAIL")
p.set_pause(False)
time.sleep(0.6)
print("   恢复生效:", "OK" if not p.is_paused() else "FAIL")

p.set_volume(40)
print("4) 音量设置:", "OK" if p.get_volume() == 40 else "FAIL(%s)" % p.get_volume())
md = p.metadata()
print("5) 元数据:", {k: (v or "")[:14] for k, v in md.items()})

p.kill()
time.sleep(0.6)
print("6) 退出清理:", "OK" if not p.alive() else "FAIL(残留)")
left = [x for x in os.listdir("/proc") if x.isdigit()]
print("   mpv 残留进程:", os.popen("pgrep -c -f mu_mpv.sock 2>/dev/null").read().strip() or "0")
PY
echo "== 结果判定 =="
pgrep -af 'mu_mpv.sock' | head -2 || echo "  无残留 mpv"
