#!/usr/bin/env python3
# 在设备上运行:生成 App 图标
from PIL import Image, ImageDraw
import os

S = 128
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# 圆角背景
d.rounded_rectangle([2, 2, S - 2, S - 2], radius=24, fill=(10, 15, 30, 255),
                    outline=(0, 179, 255, 255), width=3)
# 黑胶
cx, cy = S // 2, S // 2
d.ellipse([cx - 44, cy - 44, cx + 44, cy + 44], fill=(20, 26, 44, 255),
          outline=(0, 179, 255, 255), width=2)
for r in (34, 26, 18):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 120, 187, 255), width=1)
d.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=(0, 179, 255, 255))
# 音符
d.ellipse([cx + 30, cy - 40, cx + 44, cy - 28], fill=(255, 215, 122, 255))
d.rectangle([cx + 42, cy - 66, cx + 45, cy - 32], fill=(255, 215, 122, 255))
d.polygon([(cx + 45, cy - 66), (cx + 60, cy - 72), (cx + 60, cy - 60), (cx + 45, cy - 56)],
          fill=(255, 215, 122, 255))

for out in ("/mnt/mmc/Roms/APPS/Imgs/icon_mu.png", "/tmp/icon_mu.png"):
    try:
        img.save(out)
        print("saved", out)
    except Exception as e:
        print("fail", out, e)
