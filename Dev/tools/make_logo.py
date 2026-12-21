#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从高清源图生成三端 LOGO 与启动器预览图。

源图优先级:高清原始下载图 `1 (8).png`(用户给的素材,不入库)→ 没有就用仓库里的
满幅方图源 `MUMUVIDEO.png`。两者都是 1536²,圆角规范(全项目统一):
半径 = 边长 × 18%,四角透明,保留 alpha 通道。

产物:
  Dev/tools/MUMUVIDEO.png       1536² 不透明方图 —— 安卓传统图标 / 自适应背景 /
                                抠白色图形都要满幅方图,透明角会漏黑或被启动器
                                垫白底板,所以先把透明角按邻域颜色补满。
  h700/logo.png                 1024² RGBA 圆角 —— H700 启动页 / 关于页
  miyoo/logo.png                1024² RGBA 圆角 —— MIYOO 同款
  Dev/tools/imgs/MuMuVideo.png  512²  RGBA 圆角 —— H700 启动器预览图
  miyoo/icon.png                 72²  RGBA 圆角 —— MIYOO 启动器图标

启动器预览图为什么是 512 而不是 128:dmenu.bin 把 Imgs/*.png 画成约 290×290 屏幕
像素(实测照片量得),128 的源会被放大 2.3 倍,白色笔画边缘被插值糊掉 —— 这就是
「H700 上看红色 LOGO 很模糊、MuMuPlayer 的却清晰」的全部原因(那张是 1165²,是缩小)。
必须让源边长 > 显示框,留足余量取 512。

安卓各密度 mipmap/drawable 由 make_android_icon.py 负责,先跑本脚本再跑它。
用法: py -3 Dev/tools/make_logo.py
"""
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))     # Dev/tools
DEV = os.path.dirname(HERE)                           # Dev
ROOT = os.path.dirname(DEV)                           # 仓库根

SRC_RAW = os.path.join(HERE, "1 (8).png")             # 高清源图(用户给的原始文件,不入库)
SQUARE = os.path.join(HERE, "MUMUVIDEO.png")          # 满幅方图源(入库)
OUTS = [
    (os.path.join(ROOT, "h700", "logo.png"), 1024),
    (os.path.join(ROOT, "miyoo", "logo.png"), 1024),
    (os.path.join(HERE, "imgs", "MuMuVideo.png"), 512),
    (os.path.join(ROOT, "miyoo", "icon.png"), 72),
]

RADIUS = 0.18        # 圆角半径占边长比例
SS = 4               # 圆角 mask 超采样倍数,降采样后边缘才有平滑抗锯齿


def _fill_dir(mask, rgb, axis, reverse):
    """沿一个方向取"最近的不透明像素颜色",返回 (颜色, 是否取到)。

    透明区只在四个圆角外面,底图是平滑红渐变,所以沿行/沿列的边缘钳位色
    就是最自然的补法;四个方向取平均还能消掉单方向的拉丝。
    """
    if axis == 1:
        m, c = mask, rgb
    else:                                   # 按列处理:转置成按行
        m, c = mask.T, rgb.transpose(1, 0, 2)
    if reverse:
        m, c = m[:, ::-1], c[:, ::-1]
    h, w = m.shape
    idx = np.where(m, np.arange(w)[None, :], -1)
    idx = np.maximum.accumulate(idx, axis=1)          # 左边最近的不透明列
    valid = idx >= 0
    out = c[np.arange(h)[:, None], np.maximum(idx, 0)]
    if reverse:
        out, valid = out[:, ::-1], valid[:, ::-1]
    if axis == 1:
        return out, valid
    return out.transpose(1, 0, 2), valid.T


def square_from_rounded(img):
    """把圆角透明图补成满幅不透明方图(透明角用四向邻域颜色的均值填充)。"""
    arr = np.asarray(img).astype(np.int16)
    mask = arr[:, :, 3] > 127
    rgb = arr[:, :, :3].astype(np.float64)
    acc = np.zeros_like(rgb)
    cnt = np.zeros(rgb.shape[:2], dtype=np.float64)
    for axis in (1, 0):
        for reverse in (False, True):
            fill, valid = _fill_dir(mask, rgb, axis, reverse)
            acc[valid] += fill[valid]
            cnt[valid] += 1
    filled = np.where(mask[:, :, None], rgb, acc / np.maximum(cnt, 1)[:, :, None])
    out = np.dstack([filled.astype(np.uint8), np.full(rgb.shape[:2], 255, np.uint8)])
    return Image.fromarray(out, "RGBA")


def rounded(img, side):
    """缩到 side 并套 18% 圆角 mask(超采样抗锯齿),返回 RGBA。"""
    src = img.resize((side, side), Image.LANCZOS)
    big = side * SS
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, big - 1, big - 1], radius=int(round(big * RADIUS)), fill=255)
    mask = mask.resize((side, side), Image.LANCZOS)
    # 源图已是满幅不透明方图,这里 multiply 只是保险(以后传圆角图进来也不会把角填实)
    src.putalpha(ImageChops.multiply(src.split()[3], mask))
    return src


def main():
    if os.path.exists(SRC_RAW):
        raw = Image.open(SRC_RAW).convert("RGBA")
        print("SRC  %s  %dx%d  alpha=%s" % (SRC_RAW, raw.width, raw.height,
                                            raw.split()[3].getextrema()))
        sq = square_from_rounded(raw)
        sq.save(SQUARE, "PNG", optimize=True)
        print("WROTE %s  %dx%d (opaque square)" % (SQUARE, sq.width, sq.height))
    else:
        # 没有原始下载图(仓库里不入库)时,直接拿已入库的方图源重缩
        sq = Image.open(SQUARE).convert("RGBA")
        print("SRC  %s (no raw download found, reusing square master)" % SQUARE)
    for path, side in OUTS:
        img = rounded(sq, side)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img.save(path, "PNG", optimize=True)
        print("WROTE %s  %dx%d (18%% rounded RGBA)" % (path, side, side))


if __name__ == "__main__":
    main()
