#!/bin/bash
# 安全真机测试:停前端 -> 跑 app(限时) -> 无论正常退出/崩溃/SSH 掉线都恢复前端。
# 用法(由 Windows 侧调用,必须 setsid 脱离 SSH 会话):
#   setsid bash /tmp/run_safe.sh 30 >/tmp/mu_safe.log 2>&1 < /dev/null &
TIMEOUT=${1:-30}
APP_DIR=${2:-/userdata/mu_music_test}
LOG=/tmp/mu_music.log
SAFE=/tmp/mu_safe.log

restore() {
  pkill -9 -f mu_music/main.py 2>/dev/null
  pkill -9 -f mu_mpv.sock 2>/dev/null
  /etc/init.d/launcher.sh start >/dev/null 2>&1
  sleep 2
  echo "[$(date +%T)] restored dmenu=$(pgrep -o dmenu.bin)" >> "$SAFE"
}
trap restore EXIT INT TERM

echo "[$(date +%T)] stop launcher, run ${TIMEOUT}s" >> "$SAFE"
/etc/init.d/launcher.sh stop >/dev/null 2>&1
pkill -9 dmenu.bin 2>/dev/null
sleep 1.5
pkill -9 -f mu_music/main.py 2>/dev/null
pkill -9 -f mu_mpv.sock 2>/dev/null
rm -f "$LOG" /tmp/mu_live.png

export PYSDL2_DLL_PATH=/usr/lib
export MU_LIVE_SHOT=1
cd "$APP_DIR" || exit 1
timeout "$TIMEOUT" python3 -u main.py >"$LOG" 2>&1
echo "[$(date +%T)] app exit=$?" >> "$SAFE"
tail -25 "$LOG" >> "$SAFE"
