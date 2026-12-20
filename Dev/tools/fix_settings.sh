#!/bin/bash
# 清理审计脚本留下的脏配置:睡眠定时器(会导致 90 分钟后"自动退出")、已废弃的 l1r1
python3 - <<'PY'
import json, os
p = "/userdata/mu_music/settings.json"
d = {}
if os.path.exists(p):
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        d = {}
before = dict(d)
d["sleep_idx"] = 0            # 关键:5 = 90 分钟,会到点自动退出
d["hints"] = False
d.pop("l1r1", None)           # 该设置项已删除
d.setdefault("res", "auto")
d.setdefault("res_idx", 0)
d.setdefault("volume", 60)
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
print("before:", json.dumps(before, ensure_ascii=False))
print("after :", json.dumps(d, ensure_ascii=False))
PY
