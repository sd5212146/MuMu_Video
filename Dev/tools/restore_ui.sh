#!/bin/bash
# 恢复设备前端(带校验:最多重试 3 次)
for i in 1 2 3; do
  P=$(pgrep -o dmenu.bin)
  if [ -n "$P" ]; then
    echo "OK: dmenu already running pid=$P"
    exit 0
  fi
  echo "attempt $i: starting launcher"
  /etc/init.d/launcher.sh start >/dev/null 2>&1
  sleep 5
done
P=$(pgrep -o dmenu.bin)
[ -n "$P" ] && echo "OK: dmenu pid=$P" || echo "FAIL: dmenu 未启动,需要 reboot"
pgrep -a muos.bin
ls -l /dev/tty 2>/dev/null
