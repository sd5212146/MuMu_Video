#!/usr/bin/env bash
# Send a debug command to MuMuVideo Switch (dev build, TCP 28500).
# Usage: bash Dev/tools/switch_cmd.sh "DUMP" | "KEY A" | "LOGFILE 40" | "SCAN" | "TAP 480 270"
IP="${SWITCH_IP:-192.168.0.112}"
PORT=28500
msg="$*"
[ -z "$msg" ] && { echo "usage: switch_cmd.sh <command...>"; exit 1; }
exec 3<>"/dev/tcp/$IP/$PORT" || { echo "connect $IP:$PORT failed" >&2; exit 1; }
printf '%s\n' "$msg" >&3
timeout 0.4 cat <&3 >/dev/null 2>&1 || true
exec 3<&-
exec 3>&-
exit 0
