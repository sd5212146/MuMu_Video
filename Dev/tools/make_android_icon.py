#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 h700/logo.png 生成安卓启动图标(各密度 mipmap/drawable + 自适应图标)。

为什么现在改用自适应图标(前景/背景两层):
  旧版只给一张"四角真透明"的圆角 PNG,想着"启动器自己会再加遮罩"。
  实测安卓 8+ 的启动器对**非自适应图标**会先垫一块白色圆角底板再做遮罩
  (icon normalization),那块白底板就是用户看到的"图标白框"。
  给了 mipmap-anydpi-v26/ic_launcher.xml 之后启动器直接用我们的两层,
  白框消失,而且圆形/方角/水滴各种遮罩都由系统裁,比我们自己圆角更贴合。

两层为什么要按"窗口"反推,而不是各画各的(0.3.3a 图标两台机器长不一样的根因):
  启动器画自适应图标时,画布是 108dp 但**只露出居中 72dp**(overscan = 1.5),
  外围 1/3 永远被裁掉。旧脚本把背景做成"四角采样的双线性渐变"、前景按
  FG_FILL=0.58 缩,合成出来图形只占可见区 0.68,而传统整图是 0.85 ——
  于是走 adaptive 的启动器(安卓 13 Launcher3)图标显小、底板还发灰发脏,
  走 legacy 整图的启动器(安卓 12 那台)却是另一副样子。
  现在两层都由 legacy 观感反推:
    zoom = overscan × (1 - 2×留边) = 1.38   画布跨过的源图比例
    背景 = 源图抠掉白色图形后拟合的渐变,按 zoom 居中采样(边缘钳位)
    前景 = 白色图形缩到 mark_frac / zoom,居中
  这样可见窗口里合成出的就是 legacy 那张图,两条路径不再打架。

三套产物各司其职:
  mipmap-<dpi>/ic_launcher.png        传统图标(安卓 8 以下、以及不吃 adaptive
                                      的启动器兜底)。**必须整幅不透明** —— 只要
                                      留透明,老启动器同样会垫白。
  mipmap-<dpi>/ic_brand.png           与 ic_launcher.png 同图。启动页要 drawBitmap,
                                      而 ic_launcher 在 API 26+ 会被 adaptive XML
                                      接管(BitmapFactory 解出 null),所以单存一份。
  mipmap-<dpi>/ic_launcher_round.png  传统圆形图标(要求 roundIcon 的启动器)。
  drawable-<dpi>/ic_launcher_{background,foreground}.png
                                      自适应图标的两层,画布 108dp,见上。
  drawable-nodpi/ic_splash.png        启动页用的 512px 大图。
"""
import os

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))   # Dev/tools
DEV = os.path.dirname(HERE)                         # Dev
ROOT = os.path.dirname(DEV)                         # 仓库根(h700 / android 所在)
SRC = os.path.join(ROOT, "h700", "logo.png")
# h700/logo.png 现在是圆角 RGBA(四角透明)——方形层(legacy/自适应背景/白图形)
# 另用满幅方图源(1536),否则取四角会采到透明黑、legacy 也会漏透明角。
SQUARE_SRC = os.path.join(HERE, "MUMUVIDEO.png")
DST = os.path.join(ROOT, "android", "app", "src", "main", "res")

# 传统图标边长(px):自适应层画布是 108dp,同一批密度下边长 = 108 × dpi/160
LEGACY = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
ADAPTIVE = {
    "drawable-mdpi": 108,
    "drawable-hdpi": 162,
    "drawable-xhdpi": 216,
    "drawable-xxhdpi": 324,
    "drawable-xxxhdpi": 432,
}

RADIUS = 0.18            # LOGO 圆角半径占边长比例(全项目统一,见 make_logo.py)
LEG_PAD = 0.04           # 传统图标留边
OVERSCAN = 108.0 / 72.0  # 自适应画布 / 可见窗口
PLATE_GRID = 16          # 底板渐变拟合的分格数(越大越贴,但越容易被图形残影带偏)
FILL_AA = 0.006          # 抠图形时向外多留的比例,保住抗锯齿外缘不被裁掉

# 桌面图标样式备选:不同启动器对 adaptive 的缩放/遮罩不一致(实测同一 APK 在
# 安卓 12 与 13 上大小差一截),与其赌兼容,不如把几种画法都烘出来,
# 让用户在「设置 → 界面设置 → 桌面图标」里自己挑(对应 activity-alias)。
# (资源名, 图形占可见窗口的比例);ratio = None 表示不出 adaptive,只给整幅位图。
STYLES = [
    ("ic_style_compact", 0.70),   # 小图形:给遮罩留更多余量
    ("ic_style_flat", None),      # 整图:非自适应位图,LOGO 原样(不吃 adaptive 的启动器)
]


def rounded_mask(side, radius=RADIUS):
    """源图的"设计区"掩码。方图源的四角是补色补出来的,可能补到白色笔画,
    抠图形/拟合底板都必须先按圆角形状把外面那圈排除掉。"""
    m = Image.new("L", (side, side), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        [0, 0, side - 1, side - 1], radius=int(round(side * radius)), fill=255)
    return np.asarray(m) > 127


def mark_coverage(rgb, inside):
    """白色图形覆盖率(0..1)。判据用 min(绿,蓝):红底(215,17,20)这两个通道都很低,
    白图形(253,253,255)很高,梯度落在中间的是抗锯齿边 —— 线性映射成半透明才不带毛刺。"""
    v = np.minimum(rgb[:, :, 1], rgb[:, :, 2]).astype(np.float32)
    cov = np.clip((v - 46.0) * 255.0 / 110.0, 0.0, 255.0) / 255.0
    return cov * inside


def robust_bbox(solid, min_frac=0.02):
    """按"每行/每列至少有多少点"取包围盒。直接 getbbox() 会被零星噪点带偏:
    实测源图圆角补色留下的白点把盒子从 0.787 撑到 0.895,图形因此被缩小并整体下移。
    圆环顶/底那几行横跨约 35% 宽,所以 2% 的阈值不会误伤抗锯齿边缘。"""
    h, w = solid.shape
    rows = np.where(solid.sum(1) >= max(2, w * min_frac))[0]
    cols = np.where(solid.sum(0) >= max(2, h * min_frac))[0]
    return int(rows[0]), int(rows[-1]), int(cols[0]), int(cols[-1])


def plate_fit(rgb, weight, grid=PLATE_GRID):
    """归一化卷积拟合底板:分格求"非图形区"均色,再双三次铺回满幅。

    比旧的 corner_gradient(只取四角)准得多 —— 四角采样会把渐变端点取到 LOGO
    的暗角/补色区,合成出来左下角发灰(实测与 legacy 整图背景区 MAE≈30);
    按格加权能跟着真实渐变走(MAE≈3)。
    """
    h, w = weight.shape
    ys = np.linspace(0, h, grid + 1).astype(int)
    xs = np.linspace(0, w, grid + 1).astype(int)
    tiny = np.zeros((grid, grid, 3), np.float64)
    ok = np.zeros((grid, grid), bool)
    for i in range(grid):
        for j in range(grid):
            cw = weight[ys[i]:ys[i + 1], xs[j]:xs[j + 1]]
            cc = rgb[ys[i]:ys[i + 1], xs[j]:xs[j + 1]]
            s = float(cw.sum())
            if s > 1e-3:
                tiny[i, j] = (cc * cw[:, :, None]).reshape(-1, 3).sum(0) / s
                ok[i, j] = True
    if not ok.all():                     # 整格都在图形/圆角外 -> 用邻格漫填
        filled = tiny.copy()
        valid = ok.copy()
        while not valid.all():
            nxt = valid.copy()
            for i in range(grid):
                for j in range(grid):
                    if valid[i, j]:
                        continue
                    acc = []
                    for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        a, b = i + di, j + dj
                        if 0 <= a < grid and 0 <= b < grid and valid[a, b]:
                            acc.append(filled[a, b])
                    if acc:
                        tiny[i, j] = np.mean(acc, 0)
                        nxt[i, j] = True
            if nxt.sum() == valid.sum():  # 没进展,兜底用全局均值
                tiny[~nxt] = filled[valid].mean(0)
                nxt[:] = True
            valid = nxt
    im = Image.fromarray(np.clip(tiny, 0, 255).astype(np.uint8), "RGB")
    return np.asarray(im.resize((w, h), Image.BICUBIC), np.float32)


def sample_zoom(img, frac, out):
    """从 img(源图尺寸)居中采样 out×out,跨度 frac(>1 即往外扩,边缘钳位)。"""
    n = img.shape[0]
    c = np.linspace(0.0, 1.0, out)
    s = np.clip(0.5 + (c - 0.5) * frac, 0.0, 1.0) * (n - 1)
    si = s.astype(int)
    return img[np.ix_(si, si)]


ADAPTIVE_XML = """<?xml version="1.0" encoding="utf-8"?>
<!-- 由 Dev/tools/make_android_icon.py 生成,勿手改。背景层复用 ic_launcher_background。 -->
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@drawable/ic_launcher_background" />
    <foreground android:drawable="@drawable/__NAME___foreground" />
    <monochrome android:drawable="@drawable/__NAME___foreground" />
</adaptive-icon>
"""


def main():
    # 方形层(legacy/自适应背景/白图形)用满幅方图源
    src = Image.open(SQUARE_SRC).convert("RGB")
    side = src.width
    rgb = np.asarray(src, np.float32)
    inside = rounded_mask(side)
    cov_raw = mark_coverage(rgb, inside)
    r0, r1, c0, c1 = robust_bbox(cov_raw > 0.5)
    # 画布跨过的源图比例:可见窗口要对齐 legacy 整图(含留边),画布再乘 overscan
    zoom = OVERSCAN * (1.0 - 2.0 * LEG_PAD)
    plate = plate_fit(rgb, inside * (1.0 - cov_raw))
    mark_rgba = Image.fromarray(np.dstack(
        [np.full((side, side), 255, np.uint8)] * 3 +
        [np.clip(cov_raw, 0.0, 1.0)[:, :, None] * 255]).astype(np.uint8), "RGBA")
    aa = int(round(side * FILL_AA))
    # 正方形裁剪框(图形包围盒 + 抗锯齿余量),避免长宽各裁各的导致 0.3% 拉伸
    half = (max(r1 - r0, c1 - c0) + 1) / 2.0 + aa
    ccx = (c0 + c1 + 1) / 2.0
    ccy = (r0 + r1 + 1) / 2.0
    bx0, by0 = int(round(ccx - half)), int(round(ccy - half))
    bx1, by1 = int(round(ccx + half)), int(round(ccy + half))
    bx0, by0 = max(0, bx0), max(0, by0)
    bx1, by1 = min(side, bx1), min(side, by1)
    mark_crop = mark_rgba.crop((bx0, by0, bx1, by1))
    span = bx1 - bx0
    print("MARK bbox %.4f of source, center=(%.4f,%.4f); fg/canvas %.4f"
          % ((max(r1 - r0, c1 - c0) + 1) / float(side), ccx / side, ccy / side,
             (span / float(side)) / zoom))

    # 传统图标留一点点边,贴到启动器格子里不会顶满;但**不透明**
    lp = int(side * LEG_PAD)
    legacy_base = src.crop((lp, lp, side - lp, side - lp)).convert("RGB")

    for folder, size in LEGACY.items():
        out_dir = os.path.join(DST, folder)
        os.makedirs(out_dir, exist_ok=True)
        icon = legacy_base.resize((size * 4, size * 4), Image.LANCZOS).resize(
            (size, size), Image.LANCZOS)
        p = os.path.join(out_dir, "ic_launcher.png")
        icon.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d (opaque)" % (p, size, size))
        # 启动页要拿这张图 drawBitmap,但 ic_launcher 在 API 26+ 会被
        # mipmap-anydpi-v26 的 adaptive XML 抢走,BitmapFactory 解出来是 null。
        # 所以同图再存一份不带图标语义的名字给代码用。
        pb = os.path.join(out_dir, "ic_brand.png")
        icon.save(pb, "PNG", optimize=True)
        print("WROTE %s  %dx%d (splash logo)" % (pb, size, size))

        rnd = icon.convert("RGBA")
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        rnd.putalpha(mask)
        p2 = os.path.join(out_dir, "ic_launcher_round.png")
        rnd.save(p2, "PNG", optimize=True)
        print("WROTE %s  %dx%d (round)" % (p2, size, size))

    for folder, size in ADAPTIVE.items():
        out_dir = os.path.join(DST, folder)
        os.makedirs(out_dir, exist_ok=True)
        bg = Image.fromarray(
            np.clip(sample_zoom(plate, zoom, size), 0, 255).astype(np.uint8), "RGB")
        p = os.path.join(out_dir, "ic_launcher_background.png")
        bg.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d (adaptive bg, plate fit)" % (p, size, size))
        # 图形在画布里的占比 = (span/side) / zoom,落到 72dp 窗口正好等于 legacy 观感
        tw = int(round(size * (span / float(side)) / zoom))
        m = mark_crop.resize((tw, tw), Image.LANCZOS)
        fg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        fg.paste(m, ((size - tw) // 2, (size - tw) // 2), m)
        p = os.path.join(out_dir, "ic_launcher_foreground.png")
        fg.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d (adaptive fg, mark %.3f of canvas)" % (
            p, size, size, tw / float(size)))

    # ---- 其它桌面图标样式(设置里可切) ----
    # 默认那套就是 ic_launcher(图形占窗口 = legacy 观感),这里只补差异项。
    base_ratio = ((max(r1 - r0, c1 - c0) + 1) / float(side)) / (1.0 - 2.0 * LEG_PAD)
    xml_dir = os.path.join(DST, "mipmap-anydpi-v26")
    os.makedirs(xml_dir, exist_ok=True)
    for name, ratio in STYLES:
        if ratio is None:      # 整图:只出 PNG,不建 anydpi XML → 启动器当普通位图处理
            for folder, size in LEGACY.items():
                out_dir = os.path.join(DST, folder)
                p = os.path.join(out_dir, "%s.png" % name)
                Image.open(os.path.join(DST, folder, "ic_launcher.png")).save(
                    p, "PNG", optimize=True)
                print("WROTE %s  %dx%d (flat logo)" % (p, size, size))
            continue
        for folder, size in ADAPTIVE.items():
            tw = int(round(size * (span / float(side)) / zoom * (ratio / base_ratio)))
            m = mark_crop.resize((tw, tw), Image.LANCZOS)
            fg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            fg.paste(m, ((size - tw) // 2, (size - tw) // 2), m)
            p = os.path.join(DST, folder, "%s_foreground.png" % name)
            fg.save(p, "PNG", optimize=True)
            print("WROTE %s  %dx%d (mark %.3f of window)" % (p, size, size, ratio))
        # API<26 没 adaptive 也能解析到这个名字 → 拿 legacy 整图兜底
        for folder, size in LEGACY.items():
            p = os.path.join(DST, folder, "%s.png" % name)
            Image.open(os.path.join(DST, folder, "ic_launcher.png")).save(
                p, "PNG", optimize=True)
        with open(os.path.join(xml_dir, "%s.xml" % name), "w", encoding="utf-8") as f:
            f.write(ADAPTIVE_XML.replace("__NAME__", name))
        print("WROTE %s" % os.path.join(xml_dir, "%s.xml" % name))

    # 启动页 logo:按密度分桶的 ic_brand 在低密度屏上只有 72px(hdpi),
    # 启动页要画 200 虚拟像素(如 720@240dpi → 300 物理像素),放大就糊。
    # 另存一份 nodpi 的 512px 大图专给启动页用(R.drawable.ic_splash)。
    splash_dir = os.path.join(DST, "drawable-nodpi")
    os.makedirs(splash_dir, exist_ok=True)
    # 启动页 logo:用 h700/logo.png 的圆角 RGBA(四角透明,直接透出启动页渐变)
    p = os.path.join(splash_dir, "ic_splash.png")
    Image.open(SRC).convert("RGBA").resize((512, 512), Image.LANCZOS).save(
        p, "PNG", optimize=True)
    print("WROTE %s  512x512 (splash logo, nodpi, rounded RGBA)" % p)


if __name__ == "__main__":
    main()
