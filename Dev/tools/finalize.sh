#!/bin/bash
# 收尾:停掉正在跑的旧版 app -> 刷新设置默认值 -> 恢复启动器
pkill -9 -f mu_music/main.py 2>/dev/null
pkill -9 -f mu_music_test/main.py 2>/dev/null
pkill -9 -f mu_mpv.sock 2>/dev/null
sleep 2
echo "app 残留: $(pgrep -f main.py | tr '\n' ' ')"

python3 - <<'PY'
import json, os
p = "/userdata/mu_music/settings.json"
d = {}
if os.path.exists(p):
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        d = {}
d["hints"] = False
d.setdefault("speed_idx", 2)
d.setdefault("theme", 0)
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
print("settings.json ->", d)
PY

/etc/init.d/launcher.sh start >/dev/null 2>&1
sleep 4
echo "DMENU=$(pgrep -o dmenu.bin)"
