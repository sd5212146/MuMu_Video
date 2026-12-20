#!/bin/bash
# 把设备上残留的旧默认值刷新为新默认(按键提示关闭)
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
