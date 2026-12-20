#!/bin/bash
# 设备现场快照:前端/我们的 app/mpv/日志/按键事件
echo "NOW: $(date +%H:%M:%S)  UPTIME: $(cut -d' ' -f1 /proc/uptime)s"
echo "DMENU: $(pgrep -o dmenu.bin)"
echo "MUOS : $(pgrep -o muos.bin)"
echo "APP  : $(pgrep -f main.py | grep -v $$ | tr '\n' ' ')"
echo "MPV  : $(pgrep -d, mpv)"
echo "LOAD : $(cut -d' ' -f1-3 /proc/loadavg)"
echo "== mu_music.log =="
tail -15 /tmp/mu_music.log 2>/dev/null
echo "== heartbeat =="
tail -5 /tmp/mu_heartbeat.log 2>/dev/null
echo "== live/frame png =="
ls -l --time-style=+%H:%M:%S /tmp/mu_live.png /tmp/mu_frame.png 2>/dev/null
echo "== boot.log =="
cat /tmp/mu_boot.log 2>/dev/null
