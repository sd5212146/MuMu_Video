#!/usr/bin/env bash
# Build the MuMuVideo Switch (libnx) port.
# Usage: bash Dev/tools/build_switch.sh [clean]
#   clean = wipe the object cache first (default is an incremental build)
# Output: switch/MuMuVideo.nro
set -u
export DEVKITPRO=/opt/devkitpro
export DEVKITARM=/opt/devkitpro/devkitARM
export DEVKITPPC=/opt/devkitpro/devkitPPC
export PATH=/opt/devkitpro/tools/bin:/opt/devkitpro/devkitA64/bin:$PATH

ROOT=/mnt/e/Program/MuMuVideo-Open
SRC=$ROOT/switch
BUILD=$SRC/build

cd "$SRC" || exit 1
mkdir -p data include

if [ "${1:-}" = "clean" ]; then
    rm -rf "$SRC/build"
    echo "== clean build =="
fi

# normalize line endings and recipe indentation (see MuMuTV build_ns.sh)
sed -i 's/\r$//' Makefile
for f in source/*.c source/*.h; do [ -f "$f" ] && sed -i 's/\r$//' "$f"; done
sed -i 's/^    @/\t@/' Makefile

# binary assets: regenerate logo.bin when missing (needs Windows python + Pillow)
if [ ! -f data/logo.bin ]; then
    PY=/mnt/c/python-3.13.3/python.exe
    if [ -x "$PY" ]; then
        "$PY" "$ROOT/Dev/tools/gen_switch_video_assets.py"
    else
        echo "data/logo.bin missing and no python to generate it"; exit 1
    fi
fi

# generated headers in include/ first (avoids -j4 race on *_bin.h)
for b in data/*.bin; do
    [ -f "$b" ] || continue
    name=$(basename "$b" .bin)
    /opt/devkitpro/tools/bin/bin2s -a 8 -H "include/${name}_bin.h" "$b" > /dev/null
done

echo "== make =="
make -j4 ${MAKE_EXTRA:-} > /tmp/sw_build.log 2>&1
rc=$?
if [ $rc -ne 0 ]; then
    echo "MAKE FAILED rc=$rc"
    grep -nE "error|Error|undefined reference|No such file" /tmp/sw_build.log | head -n 40
    echo "--- last 30 lines ---"
    tail -n 30 /tmp/sw_build.log
    exit $rc
fi
grep -nE "warning" /tmp/sw_build.log | head -n 20
echo "== artifacts =="
ls -la "$SRC/MuMuVideo.nro" 2>/dev/null || echo "NO NRO BUILT"
tail -n 3 /tmp/sw_build.log
