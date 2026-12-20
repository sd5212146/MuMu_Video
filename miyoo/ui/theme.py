#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主题系统:深色优先的七套配色。

为什么不以浅色为主:这是视频播放器。浅色底意味着屏幕大面积发白,
和暗场景的视频内容抢对比度,看久了眼睛累;缩略图/宫格在纯白底上也
"抬不起来"。所以六套深色 + 一套浅色(留给户外强光下看)。

配色遵循几条硬规则:
  1. 背景不用纯黑 #000 —— OLED 上纯黑配近白文字会有光晕(halation),
     读字幕时更明显。用带一点冷/暖倾向的深灰。
  2. panel 比 bg 亮一档(材质设计的 elevation),卡片才"浮"得出来。
  3. 前景不用纯白,用 #DDE~#E9 区间,压一点对比度。
  4. 强调色在深底上要够饱和但不刺眼,且与品牌红/橙协调。
  5. 每套都手调,不用公式从背景派生 —— 派生出来的次级色在深底上
     常常灰成一团分不清层级。

字段与 graphic.UserInterface / theme.apply 一一对应,改名要同时改 apply()。
"""


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _blend(fg_hex, bg_hex, alpha):
    f = _rgb(fg_hex)
    b = _rgb(bg_hex)
    return _hex(tuple(f[i] * alpha + b[i] * (1 - alpha) for i in range(3)))


def _darken(h, f=0.80):
    return _hex(tuple(int(x * f) for x in _rgb(h)))


def _lighten(h, f=0.18):
    """往白方向提亮,用于选中态描边等。"""
    return _blend(h, "#FFFFFF", f)


# 每套直接给全套色值(不靠公式派生),便于逐套调准
_RAW = [
    {
        # 仿 wiliwili / B 站浅色。⚠ 品牌粉 #FB7299 在白底上对比度只有 2.4,
        # 它本来就不是拿来读字的(B 站自己的浅色模式也这样),所以:
        # accent 只做描边/进度条填充/选中底,文字强调走深一档的 highlight。
        # 粉比 B 站原色淡了一档(#F4819F)—— 大面积用时不那么刺眼。
        "id": "pink_white", "name": "粉白", "name_en": "Pink White",
        "bg": "#EFF1F5", "panel": "#FFFFFF", "panel_d": "#F5F6F9",
        "fg": "#18191C", "text_sub": "#5F6673",
        "accent": "#F4819F", "highlight": "#B84A6B",
        "heart": "#F0688E", "bar_bg": "#E2E6EC", "button": "#F7F8FA",
        "note": "默认。仿 wiliwili 粉白",
    },
    {
        "id": "ink_black", "name": "墨黑", "name_en": "Ink Black",
        "bg": "#0E1116", "panel": "#181E27", "panel_d": "#131922",
        "fg": "#E9EDF3", "text_sub": "#8B95A6",
        "accent": "#E8574A", "highlight": "#F5A623",
        "heart": "#FF5A5A", "bar_bg": "#262E3B", "button": "#232B37",
        "note": "默认。中性偏冷的深灰,品牌红做强调",
    },
    {
        "id": "graphite_blue", "name": "石墨蓝", "name_en": "Graphite Blue",
        "bg": "#101821", "panel": "#1A2532", "panel_d": "#15202B",
        "fg": "#DDE7F2", "text_sub": "#7E90A6",
        "accent": "#4A9FE8", "highlight": "#5BC8E8",
        "heart": "#FF6B8A", "bar_bg": "#243244", "button": "#223040",
        "note": "冷色调,长时间看最不容易累",
    },
    {
        "id": "midnight_plum", "name": "夜紫", "name_en": "Midnight Plum",
        "bg": "#141019", "panel": "#1F1829", "panel_d": "#1A1422",
        "fg": "#E8E0F0", "text_sub": "#9487A6",
        "accent": "#9B6FE8", "highlight": "#E07AC8",
        "heart": "#FF6B9D", "bar_bg": "#2C2338", "button": "#291F36",
        "note": "个性向,紫调氛围",
    },
    {
        "id": "deep_forest", "name": "深林绿", "name_en": "Deep Forest",
        "bg": "#0E1512", "panel": "#17211C", "panel_d": "#121B17",
        "fg": "#DCEAE1", "text_sub": "#7E9689",
        "accent": "#3FB984", "highlight": "#7ED9A8",
        "heart": "#FF7A7A", "bar_bg": "#213028", "button": "#1E2C25",
        "note": "绿色强调,低刺激",
    },
    {
        "id": "amber_brown", "name": "琥珀棕", "name_en": "Amber Brown",
        "bg": "#16110C", "panel": "#221A12", "panel_d": "#1C150E",
        "fg": "#F0E4D2", "text_sub": "#A08B6E",
        "accent": "#E8A33D", "highlight": "#F5C86B",
        "heart": "#FF6B5A", "bar_bg": "#302519", "button": "#2B2116",
        "note": "暖色调,配合品牌橙",
    },
    {
        "id": "slate_gray", "name": "中性灰", "name_en": "Slate Gray",
        "bg": "#191B1E", "panel": "#24272B", "panel_d": "#1E2124",
        "fg": "#E2E4E7", "text_sub": "#8A8F97",
        "accent": "#8E9BAE", "highlight": "#C9D2DE",
        "heart": "#E06C75", "bar_bg": "#2E3238", "button": "#2B2F35",
        "note": "几乎无彩色,专注内容",
    },
    {
        "id": "daylight", "name": "晴日白", "name_en": "Daylight",
        # 浅色底上白卡片靠阴影分不开,所以把 bg 拉到浅灰、panel 给纯白。
        # text_sub 不能直接用深灰蓝 —— 浅底上对比度很容易不达标。
        "bg": "#F1F3F6", "panel": "#FFFFFF", "panel_d": "#E7EAEF",
        "fg": "#14171C", "text_sub": "#4B5462",
        "accent": "#C0311F", "highlight": "#155BB5",
        "heart": "#D42140", "bar_bg": "#D6DAE1", "button": "#E4E8EE",
        "note": "户外强光下用",
    },
]

THEMES = []
for r in _RAW:
    THEMES.append({
        "id": r["id"], "name": r["name"], "name_en": r["name_en"],
        "note": r.get("note", ""),
        "bg": r["bg"],
        "panel": r["panel"],
        "panel_d": r["panel_d"],
        "fg": r["fg"],
        "text_sub": r["text_sub"],
        "accent": r["accent"],
        "accent_d": _darken(r["accent"]),
        "accent_l": _lighten(r["accent"]),
        "highlight": r["highlight"],
        "heart": r["heart"],
        "bar_bg": r["bar_bg"],
        "button": r["button"],
        # 深色底上叠字用半透黑更稳,浅色底用半透白 —— 渲染层按这个选方向
        "is_dark": sum(_rgb(r["bg"])) < 380,
        "metal": None,            # 视频播放器不做金属质感层(省每帧合成开销)
    })


def index_of(theme_id):
    for i, t in enumerate(THEMES):
        if t["id"] == theme_id:
            return i
    return 0


def _srgb_lin(c):
    """sRGB 单通道 0-255 → 线性值。不转这一步算出的对比度在浅色上会严重低估。"""
    v = c / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _lum(hexcolor):
    """WCAG 相对亮度(0~1)。⚠ 必须先做 sRGB 线性化 ——
    直接拿 0-255 加权算,浅色主题会被误判为不合格(实际达标的也报错)。"""
    r, g, b = _rgb(hexcolor)
    return 0.2126 * _srgb_lin(r) + 0.7152 * _srgb_lin(g) + 0.0722 * _srgb_lin(b)


def contrast(bg, candidates):
    """从候选色里挑与背景对比度最高的一个(用于分组标题等强调文字)。"""
    lb = _lum(bg)
    best, score = candidates[0], -1.0
    for c in candidates:
        d = abs(_lum(c) - lb)
        if d > score:
            best, score = c, d
    return best


def ratio(fg, bg):
    """WCAG 对比度(1~21)。自检里用来验证可读性下限。"""
    a, b = _lum(fg), _lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def check(t):
    """返回该主题的对比度指标,自检与调配色时直接用。
    下限区分两类:读字的色必须过 AA,纯装饰色(描边/填充)放宽。"""
    return {
        "fg": ratio(t["fg"], t["bg"]),
        "text_sub": ratio(t["text_sub"], t["bg"]),
        "highlight": ratio(t["highlight"], t["bg"]),
        "accent": ratio(t["accent"], t["bg"]),
        "panel": ratio(t["panel"], t["bg"]),
    }


def apply(ui, index):
    t = THEMES[index % len(THEMES)]
    ui.theme_name = t["name"]
    ui.theme_id = t["id"]
    ui.bg = t["bg"]
    ui.panel = t["panel"]
    ui.panel_d = t["panel_d"]
    ui.fg = t["fg"]
    ui.text_sub = t["text_sub"]
    ui.accent = t["accent"]
    ui.accent_d = t["accent_d"]
    ui.accent_l = t["accent_l"]
    ui.highlight = t["highlight"]
    ui.heart = t["heart"]
    ui.bar_bg = t["bar_bg"]
    ui.button = t["button"]
    ui.is_dark = t["is_dark"]
    ui.metal = t["metal"]          # 保留字段:非 None 时绘图层会合成质感背景
    ui.metal_img = None            # 失效绘图层缓存
    if hasattr(ui, "clear_aa_cache"):
        ui.clear_aa_cache()        # 颜色变了,抗锯齿图块缓存要重建
    return t
