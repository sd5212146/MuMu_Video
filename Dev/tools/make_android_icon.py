#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 h700/logo.png 生成安卓启动图标(各密度 mipmap)。

不用自适应图标(前景/背景两层 XML):掌机启动器五花八门,
有的根本不按 adaptive 规则裁,给一张实心圆角 PNG 反而最稳。
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))   # Dev/tools
DEV = os.path.dirname(HERE)                         # Dev
ROOT = os.path.dirname(DEV)                         # 仓库根(h700 / android 所在)
SRC = os.path.join(ROOT, "h700", "logo.png")
DST = os.path.join(ROOT, "android", "app", "src", "main", "res")

SIZES = {  # 目录 -> 边长(px)
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}


def rounded(img, ratio=0.18):
    """把方图裁成圆角,四角真透明(启动器自己会再加遮罩)。"""
    side = img.width
    r = int(side * ratio)
    mask = Image.new("L", (side, side), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, side - 1, side - 1], radius=r, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def main():
    src = Image.open(SRC).convert("RGBA")
    # logo 四周留一点边,贴到启动器格子里不会顶满
    box = int(src.width * 0.06)
    inner = src.crop((box, box, src.width - box, src.height - box))
    for folder, side in SIZES.items():
        out_dir = os.path.join(DST, folder)
        os.makedirs(out_dir, exist_ok=True)
        # 先按 4 倍超采样画圆角再缩,小尺寸下边缘才不毛
        big = inner.resize((side * 4, side * 4), Image.LANCZOS)
        big = rounded(big)
        icon = big.resize((side, side), Image.LANCZOS)
        p = os.path.join(out_dir, "ic_launcher.png")
        icon.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d" % (p, side, side))


if __name__ == "__main__":
    main()
