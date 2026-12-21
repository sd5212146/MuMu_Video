#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 h700/logo.png 生成安卓启动图标(各密度 mipmap/drawable + 自适应图标)。

为什么现在改用自适应图标(前景/背景两层):
  旧版只给一张"四角真透明"的圆角 PNG,想着"启动器自己会再加遮罩"。
  实测安卓 8+ 的启动器对**非自适应图标**会先垫一块白色圆角底板再做遮罩
  (icon normalization),那块白底板就是用户看到的"图标白框"。
  给了 mipmap-anydpi-v26/ic_launcher.xml 之后启动器直接用我们的两层,
  白框消失,而且圆形/方角/水滴各种遮罩都由系统裁,比我们自己圆角更贴合。

三套产物各司其职:
  mipmap-<dpi>/ic_launcher.png        传统图标(安卓 8 以下、以及不吃 adaptive
                                      的启动器兜底)。**必须整幅不透明** —— 只要
                                      留透明,老启动器同样会垫白。
  mipmap-<dpi>/ic_brand.png           与 ic_launcher.png 同图。启动页要 drawBitmap,
                                      而 ic_launcher 在 API 26+ 会被 adaptive XML
                                      接管(BitmapFactory 解出 null),所以单存一份。
  mipmap-<dpi>/ic_launcher_round.png  传统圆形图标(要求 roundIcon 的启动器)。
  drawable-<dpi>/ic_launcher_{background,foreground}.png
                                      自适应图标的两层,画布 108dp。
                                      背景 = logo 的红渐变满幅;前景 = 抠掉红底
                                      只留白色图形,缩进 66dp 安全区(超出部分
                                      会被各种遮罩裁掉,所以不能顶满)。
  drawable-nodpi/ic_splash.png        启动页用的 512px 大图。不按密度分桶——
                                      启动页要画 200 虚拟像素,分桶的 ic_brand
                                      在低密度屏上只有 72px(hdpi),放大就糊。
"""
import os

from PIL import Image, ImageChops, ImageDraw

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

# 自适应前景内容占画布的比例:安全区直径 66dp / 画布 108dp ≈ 0.61,
# 留一点余量到 0.58,免得遮罩偏一点就把图形边缘削掉。
FG_FILL = 0.58


def corner_gradient(img, side):
    """取 logo 四角颜色做双线性渐变,当自适应图标的满幅红底。

    不直接把 logo 缩放开:那样白色图形会在背景层里留一份残影,和前景层叠起来
    就成了重影。四角采样出来的渐变和原图的红几乎看不出差别。
    """
    px = img.load()
    w, h = img.size
    pts = [px[3, 3], px[w - 4, 3], px[3, h - 4], px[w - 4, h - 4]]
    tiny = Image.new("RGB", (2, 2))
    tiny.putdata([pts[0], pts[1], pts[2], pts[3]])
    # 2×2 直接 BICUBIC 会过冲(边角出现亮/暗晕),先放大一档再线性铺
    mid = tiny.resize((32, 32), Image.BICUBIC)
    return mid.resize((side, side), Image.BILINEAR)


def white_mark(img):
    """抠掉红底只留白色图形,返回 RGBA(图形=不透明白,其余=透明)。

    判据用 min(绿,蓝):红底(215,17,20)这两个通道都很低,白图形(253,253,255)
    很高,梯度落在中间的是抗锯齿边 —— 按线性映射成半透明,边缘才不会带毛刺。
    """
    src = img.convert("RGB")
    _, g, b = src.split()
    dark = ImageChops.darker(g, b)
    alpha = dark.point(lambda v: 0 if v <= 46 else min(255, int((v - 46) * 255 / 110)))
    white = Image.new("RGB", src.size, (255, 255, 255))
    return Image.merge("RGBA", (*white.split(), alpha))


def scaled_into(mark, side, fill):
    """把图形缩到画布的 fill 比例并居中,四周保持透明。"""
    bbox = mark.getbbox()
    if not bbox:
        return Image.new("RGBA", (side, side), (0, 0, 0, 0))
    m = mark.crop(bbox)
    target = int(side * fill)
    r = target / float(max(m.size))
    m = m.resize((max(1, int(m.width * r)), max(1, int(m.height * r))), Image.LANCZOS)
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(m, ((side - m.width) // 2, (side - m.height) // 2), m)
    return out


def main():
    # 方形层(legacy/自适应背景/白图形)用满幅方图源
    src = Image.open(SQUARE_SRC).convert("RGB")
    # 传统图标留一点点边,贴到启动器格子里不会顶满;但**不透明**
    box = int(src.width * 0.04)
    legacy_base = src.crop((box, box, src.width - box, src.height - box)).convert("RGB")

    for folder, side in LEGACY.items():
        out_dir = os.path.join(DST, folder)
        os.makedirs(out_dir, exist_ok=True)
        icon = legacy_base.resize((side * 4, side * 4), Image.LANCZOS).resize(
            (side, side), Image.LANCZOS)
        p = os.path.join(out_dir, "ic_launcher.png")
        icon.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d (opaque)" % (p, side, side))
        # 启动页要拿这张图 drawBitmap,但 ic_launcher 在 API 26+ 会被
        # mipmap-anydpi-v26 的 adaptive XML 抢走,BitmapFactory 解出来是 null。
        # 所以同图再存一份不带图标语义的名字给代码用。
        pb = os.path.join(out_dir, "ic_brand.png")
        icon.save(pb, "PNG", optimize=True)
        print("WROTE %s  %dx%d (splash logo)" % (pb, side, side))

        rnd = icon.convert("RGBA")
        mask = Image.new("L", (side, side), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, side - 1, side - 1], fill=255)
        rnd.putalpha(mask)
        p2 = os.path.join(out_dir, "ic_launcher_round.png")
        rnd.save(p2, "PNG", optimize=True)
        print("WROTE %s  %dx%d (round)" % (p2, side, side))

    mark = white_mark(src)
    bg_base = corner_gradient(src, 64)
    for folder, side in ADAPTIVE.items():
        out_dir = os.path.join(DST, folder)
        os.makedirs(out_dir, exist_ok=True)
        bg = bg_base.resize((side, side), Image.BILINEAR).convert("RGB")
        p = os.path.join(out_dir, "ic_launcher_background.png")
        bg.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d" % (p, side, side))
        fg = scaled_into(mark, side, FG_FILL)
        p = os.path.join(out_dir, "ic_launcher_foreground.png")
        fg.save(p, "PNG", optimize=True)
        print("WROTE %s  %dx%d" % (p, side, side))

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
