#!/usr/bin/env bash
# Read the live log stream from the MuMuVideo Switch port's TCP 28500 server.
# Usage: bash Dev/tools/switch_log.sh [seconds=5] [tail_lines=100]
IP="${SWITCH_IP:-192.168.0.112}"
SECS="${1:-5}"
LINES="${2:-100}"
timeout "$SECS" cat < /dev/tcp/$IP/28500 2>/dev/null | tail -n "$LINES"
