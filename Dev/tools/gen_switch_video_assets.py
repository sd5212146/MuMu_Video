#!/usr/bin/env python3
"""Generate embedded assets for the MuMuVideo Switch (libnx) build.

Reads the shared H700 art and writes raw RGBA into switch/data/:
  <name>.bin = [u32 w][u32 h][w*h * RGBA8888]
The Makefile turns every data/*.bin into a bin2s object, so source code
includes "<name>_bin.h" and reads `logo_bin` / `logo_bin_size`.

Also writes switch/icon.jpg (256x256 JPEG, NACP homebrew icon).

Usage: C:\\python-3.13.3\\python.exe Dev/tools/gen_switch_video_assets.py
"""
import os
import struct
import sys

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "h700")
OUT = os.path.join(ROOT, "switch", "data")
ICON = os.path.join(ROOT, "switch", "icon.jpg")

ITEMS = [
    ("logo.png", "logo", 256),
]


def write_bin(img, path):
    img = img.convert("RGBA")
    w, h = img.size
    with open(path, "wb") as f:
        f.write(struct.pack("<II", w, h))
        f.write(img.tobytes())
    return os.path.getsize(path)


def main():
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    total = 0
    for src_name, out_name, edge in ITEMS:
        src = os.path.join(SRC, src_name)
        if not os.path.isfile(src):
            print("MISSING: %s" % src)
            return 1
        im = Image.open(src).convert("RGBA")
        im.thumbnail((edge, edge), Image.LANCZOS)
        size = write_bin(im, os.path.join(OUT, out_name + ".bin"))
        total += size
        print("%-10s %4dx%-4d %8d bytes" % (out_name, im.width, im.height, size))

    # hbmenu / home-menu icon: drop alpha and resize RGB only -> square icon
    # (same recipe as the MuMuPlayer Switch port; the squircle's transparent
    # corners carry the full-bleed brand blue in RGB).
    logo = Image.open(os.path.join(SRC, "logo.png")).convert("RGB")
    logo = logo.resize((256, 256), Image.LANCZOS)
    logo.save(ICON, "JPEG", quality=92)
    print("icon.jpg   %8d bytes" % os.path.getsize(ICON))
    print("embedded payload total: %d KB" % (total // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
