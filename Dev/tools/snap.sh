#!/bin/bash
# 抓设备真实屏幕:读 /dev/fb0 -> PNG。不依赖我们的 App 是否活着。
OUT=${1:-/tmp/mu_snap.png}
IFS=, read -r W H < /sys/class/graphics/fb0/virtual_size
BPP=$(cat /sys/class/graphics/fb0/bits_per_pixel)
echo "fb0 = ${W}x${H} @ ${BPP}bpp"
echo "modes: $(cat /sys/class/graphics/fb0/modes 2>/dev/null) / cur: $(cat /sys/class/graphics/fb0/mode 2>/dev/null)"
BYTES=$((W * H * BPP / 8))
dd if=/dev/fb0 of=/tmp/mu_snap.raw bs=$BYTES count=1 2>/dev/null
if [ ! -s /tmp/mu_snap.raw ]; then
  echo "FB0 DUMP FAILED"
  exit 1
fi
python3 - "$W" "$H" "$BPP" "$OUT" <<'PY'
import sys
from PIL import Image
w, h, bpp, out = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
raw = open("/tmp/mu_snap.raw", "rb").read()
print("read", len(raw), "bytes, expect", w * h * bpp // 8)
if bpp == 16:
    img = Image.frombytes("RGB", (w, h), raw, "raw", "BGR;16")
elif bpp == 32:
    img = Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA").convert("RGB")
else:
    img = Image.frombytes("RGB", (w, h), raw)
img.save(out)
print("SAVED", out, img.size)
PY
