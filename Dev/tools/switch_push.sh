#!/usr/bin/env bash
# Wait for the Switch hbmenu netloader (port 28280) and push MuMuVideo.nro.
# Usage: bash Dev/tools/switch_push.sh [max_wait_seconds]
# The Switch must sit on the hbmenu "Waiting for nxlink connection" screen
# (press Y in hbmenu). No port probing: a probe would consume the single
# netloader wait slot (MuMuTV nxpush_now.sh), so we retry nxlink itself.
export PATH="$PATH:/opt/devkitpro/tools/bin"
IP="${SWITCH_IP:-192.168.0.112}"
NRO=/mnt/e/Program/MuMuVideo-Open/switch/MuMuVideo.nro
WAIT="${1:-180}"
OUT=/tmp/nxpush.out

[ -f "$NRO" ] || { echo "NRO missing: $NRO"; exit 1; }

echo "waiting for netloader at $IP:28280 (up to ${WAIT}s)..."
elapsed=0
while [ "$elapsed" -lt "$WAIT" ]; do
    timeout 30 nxlink -a "$IP" "$NRO" > "$OUT" 2>&1
    rc=$?
    if [ $rc -eq 0 ]; then
        echo "== pushed MuMuVideo.nro after ${elapsed}s =="
        tail -n 10 "$OUT"
        exit 0
    fi
    sleep 2
    elapsed=$((elapsed + 2))
done
echo "TIMEOUT: netloader not reachable at $IP:28280"
tail -n 5 "$OUT"
exit 2
