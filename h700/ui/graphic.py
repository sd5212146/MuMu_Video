#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""绘图层:SDL2 全屏窗口 + PIL 逐帧绘制(与设备现成 App 同框架)。
支持 OFFSCREEN 模式:不创建窗口,直接把每帧存成 PNG,便于无头验证。"""
import os
import ctypes
import math
from core import config

from PIL import Image, ImageDraw, ImageFont

_font_cache = {}
_line_cache = {}      # size -> ascender+descender,行距按真实字体量算
_clip_cache = {}      # (文本,字号,宽度,省略号) -> 截断结果

# Material Icons 原始矢量轮廓(24×24 视口),按子路径拆成多边形。
# 这三个图标全是直线段无曲线,用 PIL 多边形填充就能 1:1 还原,
# 比自己用线段拼出来的形状正得多。
MODE_PATHS = {
    # Icons.Default.Shuffle
    "shuffle": [
        [(10.59, 9.17), (5.41, 4.0), (4.0, 5.41), (9.17, 10.58), (10.59, 9.17)],
        [(14.5, 4.0), (16.54, 6.04), (4.0, 18.59), (5.41, 20.0), (17.96, 7.46),
         (20.0, 9.5), (20.0, 4.0)],
        [(14.83, 13.41), (13.42, 14.82), (16.55, 17.95), (14.5, 20.0),
         (20.0, 20.0), (20.0, 14.5), (17.96, 16.54)],
    ],
    # Icons.Default.Repeat
    "repeat": [
        [(7, 7), (17, 7), (17, 10), (21, 6), (17, 2), (17, 5), (5, 5),
         (5, 11), (7, 11)],
        [(17, 17), (7, 17), (7, 14), (3, 18), (7, 22), (7, 19), (19, 19),
         (19, 13), (17, 13)],
    ],
    # Icons.Default.RepeatOne = Repeat + 中间的 "1"
    "repeat_one": [
        [(7, 7), (17, 7), (17, 10), (21, 6), (17, 2), (17, 5), (5, 5),
         (5, 11), (7, 11)],
        [(17, 17), (7, 17), (7, 14), (3, 18), (7, 22), (7, 19), (19, 19),
         (19, 13), (17, 13)],
        [(13, 15), (13, 9), (12, 9), (10, 10), (10, 11), (11.5, 11), (11.5, 15)],
    ],
}


def _rgb_tuple(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))



def _font(size):
    f = _font_cache.get(size)
    if f is None:
        try:
            f = ImageFont.truetype(config.FONT_FILE, size)
        except Exception:
            f = ImageFont.load_default()
        _font_cache[size] = f
    return f


class UserInterface:
    _instance = None
    _initialized = False

    # SDL 是否真的拿到了屏幕(失败时必须快速退出,不能默默回退离屏)
    sdl_failed = False
    sdl_error = ""

    # 主题色(会被 theme.apply 覆盖;这里给的是默认那套“粉白”的值,
    # 写错会让首帧闪一下错色)
    bg = "#EFF1F5"
    panel = "#FFFFFF"
    panel_d = "#F5F6F9"
    fg = "#18191C"
    text_sub = "#5F6673"
    accent = "#F4819F"
    accent_d = "#D1647F"
    accent_l = "#F9B0C2"
    highlight = "#B84A6B"
    heart = "#F0688E"
    success = "#17A35B"
    bar_bg = "#E2E6EC"
    button = "#F7F8FA"      # = 参考主题的 buttonColor(surfaceVariant)
    metal = None            # Walkman 金属质感层定义
    metal_img = None

    def __init__(self):
        if self._initialized:
            return
        self.screen_width = config.SCREEN_W
        self.screen_height = config.SCREEN_H
        self.window = None
        self.renderer = None
        self.opt_stretch = True
        if not config.OFFSCREEN:
            try:
                self._sdl_init()
            except Exception as e:
                # 重要:以前这里静默切到离屏模式,导致杀掉 launcher 后
                # 屏幕定格在最后一帧、按键无响应,看起来像死机。
                self.sdl_failed = True
                self.sdl_error = str(e)
                print("[graphic] SDL init FAILED:", e)
                print("[graphic] 提示:mali-fbdev 需要进程拥有图形控制台(tty),"
                      "请从启动器菜单启动本 App,或用 con2fbmap/chvt 绑定 tty 后再跑。")
        self.active_image = self.create_image()
        self.active_draw = ImageDraw.Draw(self.active_image)
        UserInterface._initialized = True

    def __new__(cls):
        if not cls._instance:
            cls._instance = super(UserInterface, cls).__new__(cls)
        return cls._instance

    # ---- SDL ----
    def _sdl_init(self):
        import sdl2
        self._sdl = sdl2
        sdl2.SDL_Init(sdl2.SDL_INIT_VIDEO)
        self.window = sdl2.SDL_CreateWindow(
            config.APP_NAME.encode("utf-8"),
            sdl2.SDL_WINDOWPOS_UNDEFINED, sdl2.SDL_WINDOWPOS_UNDEFINED,
            0, 0, sdl2.SDL_WINDOW_FULLSCREEN_DESKTOP | sdl2.SDL_WINDOW_SHOWN)
        if not self.window:
            raise RuntimeError("SDL_CreateWindow failed: " + sdl2.SDL_GetError().decode())
        self.renderer = sdl2.SDL_CreateRenderer(self.window, -1, sdl2.SDL_RENDERER_ACCELERATED)
        if not self.renderer:
            self.renderer = sdl2.SDL_CreateRenderer(self.window, -1, sdl2.SDL_RENDERER_SOFTWARE)
        if not self.renderer:
            raise RuntimeError("SDL_CreateRenderer failed")
        sdl2.SDL_SetHint(sdl2.SDL_HINT_RENDER_SCALE_QUALITY, b"1")

    # ---- frame lifecycle ----
    def create_image(self):
        return Image.new("RGBA", (self.screen_width, self.screen_height), color=self.bg)

    # ---- Walkman 金属质感背景 ----
    @staticmethod
    def _sample(stops, d):
        """在 stops 之间线性插值。stops 已预处理为 [(位置, (r,g,b), alpha)]。"""
        if d <= stops[0][0]:
            return stops[0][1], stops[0][2]
        if d >= stops[-1][0]:
            return stops[-1][1], stops[-1][2]
        for i in range(len(stops) - 1):
            p0, c0, a0 = stops[i]
            p1, c1, a1 = stops[i + 1]
            if p0 <= d <= p1:
                t = 0.0 if p1 == p0 else (d - p0) / (p1 - p0)
                return tuple(c0[k] + (c1[k] - c0[k]) * t for k in range(3)), \
                    a0 + (a1 - a0) * t
        return stops[-1][1], stops[-1][2]

    def build_metal(self, layers, w, h):
        """低分辨率逐像素合成后放大,避免在掌机上每帧算 720x480。"""
        LW, LH = 180, 120
        base = _rgb_tuple(self.bg)
        img = Image.new("RGB", (LW, LH), base)
        px = img.load()
        maxd = float(max(LW, LH))
        prepared = []
        for ly in layers:
            prepared.append((ly["kind"], ly.get("cx", 0.5), ly.get("cy", 0.5),
                             ly.get("r", 1.0),
                             [(p, _rgb_tuple(c), a) for p, c, a in ly["stops"]]))
        for yy in range(LH):
            for xx in range(LW):
                r, g, b = px[xx, yy]
                for kind, cx, cy, rr, stops in prepared:
                    if kind == "radial":
                        dx = xx - cx * LW
                        dy = yy - cy * LH
                        d = (dx * dx + dy * dy) ** 0.5 / (rr * maxd)
                    else:
                        d = (xx / float(LW) + yy / float(LH)) / 2.0
                    (cr, cg, cb), a = self._sample(stops, d)
                    if a <= 0.001:
                        continue
                    r = cr * a + r * (1 - a)
                    g = cg * a + g * (1 - a)
                    b = cb * a + b * (1 - a)
                px[xx, yy] = (int(r), int(g), int(b))
        return img.resize((w, h), Image.BICUBIC)

    def begin_frame(self):
        self._pending_yuv = None
        if self.metal:
            if (self.metal_img is None or
                    self.metal_img.size != (self.screen_width, self.screen_height)):
                self.metal_img = self.build_metal(self.metal,
                                                  self.screen_width, self.screen_height)
            self.active_image = self.metal_img.convert("RGBA")
        else:
            self.active_image = self.create_image()
        if self.active_image.mode != "RGBA":
            self.active_image = self.active_image.convert("RGBA")
        self.active_draw = ImageDraw.Draw(self.active_image)

    def end_frame(self):
        if config.OFFSCREEN:
            try:
                self.active_image.save(config.DUMP_FILE)
            except Exception as e:
                print("[graphic] dump save failed:", e)
            return
        self._present()
        if os.environ.get("MU_LIVE_SHOT"):
            try:
                self.readback("/tmp/mu_live.png")      # 读回真正呈现的内容
            except Exception as e:
                print("[graphic] readback failed:", e)
                try:
                    self.active_image.save("/tmp/mu_live.png")
                except Exception:
                    pass

    def readback(self, path):
        """SDL_RenderReadPixels:证明画面真的进了显示链路(而不是只画在内存里)。"""
        sdl2 = self._sdl
        ww, wh = ctypes.c_int(), ctypes.c_int()
        sdl2.SDL_GetWindowSize(self.window, ctypes.byref(ww), ctypes.byref(wh))
        w, h = ww.value or self.screen_width, wh.value or self.screen_height
        buf = ctypes.create_string_buffer(w * h * 4)
        rc = sdl2.SDL_RenderReadPixels(self.renderer, None, sdl2.SDL_PIXELFORMAT_RGBA32,
                                       buf, w * 4)
        if rc != 0:
            raise RuntimeError(sdl2.SDL_GetError().decode())
        img = Image.frombytes("RGBA", (w, h), buf.raw, "raw", "RGBA")
        img.convert("RGB").save(path)
        return path

    def recreate_renderer(self):
        """重建 SDL 渲染上下文。
        合盖走厂商 suspend 唤醒后,内核/驱动会把帧缓冲与纹理一并重置,
        继续用旧 renderer 会花屏,且每帧报错累加到阈值就把 app 踢掉
        (用户报“合盖休眠后再打开就花屏,退出再进会自动退出”)。
        图标等 AA 图块是按 renderer 生成的纹理缓存,必须一并丢掉。
        """
        sdl2 = self._sdl
        try:
            if self.renderer:
                sdl2.SDL_DestroyRenderer(self.renderer)
                self.renderer = None
            self.renderer = sdl2.SDL_CreateRenderer(
                self.window, -1, sdl2.SDL_RENDERER_ACCELERATED)
            if not self.renderer:
                self.renderer = sdl2.SDL_CreateRenderer(
                    self.window, -1, sdl2.SDL_RENDERER_SOFTWARE)
            sdl2.SDL_SetHint(sdl2.SDL_HINT_RENDER_SCALE_QUALITY, b"1")
        except Exception as e:
            try:
                from core import logger
                logger.error("重建 SDL 渲染器失败", e)
            except Exception:
                pass
        # 旧 NV21 纹理绑在已销毁的 renderer 上,必须丢弃重建
        self._yuv_tex = None
        self._yuv_sz = None
        self.clear_aa_cache()
        return bool(self.renderer)

    def _present(self):
        sdl2 = self._sdl
        ww, wh = ctypes.c_int(), ctypes.c_int()
        sdl2.SDL_GetWindowSize(self.window, ctypes.byref(ww), ctypes.byref(wh))
        ww, wh = ww.value, wh.value
        if not self.opt_stretch:
            scale = min(ww / self.screen_width, wh / self.screen_height)
            sx = sy = scale
            dw, dh = int(self.screen_width * scale), int(self.screen_height * scale)
            offx, offy = (ww - dw) // 2, (wh - dh) // 2
        else:
            # 拉伸铺满:UI 纹理下面会被 RenderCopy 从画布尺寸拉成 ww×wh,
            # 视频层(box)必须按同一比例缩放 —— 窗口≠画布(板型没登记/分辨率
            # 选错)时旧写法 scale=1 会让画面与 UI 的透明洞错位。
            sx = ww / self.screen_width
            sy = wh / self.screen_height
            dw, dh, offx, offy = ww, wh, 0, 0

        def to_win(x, y, w, h):
            return sdl2.SDL_Rect(offx + int(x * sx), offy + int(y * sy),
                                 max(1, int(w * sx)), max(1, int(h * sy)))

        sdl2.SDL_SetRenderDrawColor(self.renderer, 0, 0, 0, 255)
        sdl2.SDL_RenderClear(self.renderer)

        # 1) 视频层:SDL NV21 纹理(GPU 做 YUV→RGB + 缩放),垫在 UI 下面
        py = getattr(self, "_pending_yuv", None)
        if py:
            frame, box, mode = py
            try:
                tex = getattr(self, "_yuv_tex", None)
                if (not tex) or getattr(self, "_yuv_sz", None) != (frame.w, frame.h):
                    if tex:
                        sdl2.SDL_DestroyTexture(tex)
                    tex = sdl2.SDL_CreateTexture(
                        self.renderer, sdl2.SDL_PIXELFORMAT_NV21,
                        sdl2.SDL_TEXTUREACCESS_STREAMING, frame.w, frame.h)
                    self._yuv_tex = tex
                    self._yuv_sz = (frame.w, frame.h)
                buf = frame.y + frame.uv
                sdl2.SDL_UpdateTexture(tex, None, buf, frame.stride)
                x0, y0, x1, y1 = (int(v) for v in box)
                bw, bh = max(1, x1 - x0), max(1, y1 - y0)
                vw, vh = frame.w, frame.h
                src = None
                if mode == "stretch":
                    dr = (x0, y0, bw, bh)
                elif mode == "fill":
                    r = max(bw / vw, bh / vh)
                    scx, scy = int(bw / r), int(bh / r)
                    ox, oy = max(0, (vw - scx) // 2), max(0, (vh - scy) // 2)
                    src = sdl2.SDL_Rect(ox, oy, scx, scy)
                    dr = (x0, y0, bw, bh)
                else:  # keep
                    r = min(bw / vw, bh / vh)
                    nw, nh = max(1, int(vw * r)), max(1, int(vh * r))
                    dr = (x0 + (bw - nw) // 2, y0 + (bh - nh) // 2, nw, nh)
                sdl2.SDL_RenderCopy(self.renderer, tex, src, to_win(*dr))
            except Exception:
                pass

        # 2) UI 层:RGBA 纹理(视频区域已打透明洞),alpha 叠加到视频上
        rgba = self.active_image.tobytes()
        surface = sdl2.SDL_CreateRGBSurfaceWithFormatFrom(
            rgba, self.screen_width, self.screen_height, 32,
            self.screen_width * 4, sdl2.SDL_PIXELFORMAT_RGBA32)
        texture = sdl2.SDL_CreateTextureFromSurface(self.renderer, surface)
        sdl2.SDL_FreeSurface(surface)
        rc = -1
        if texture:
            sdl2.SDL_SetTextureBlendMode(texture, sdl2.SDL_BLENDMODE_BLEND)
            rc = sdl2.SDL_RenderCopy(self.renderer, texture, None, sdl2.SDL_Rect(offx, offy, dw, dh))
        if rc != 0:
            self._present_err = getattr(self, "_present_err", 0) + 1
        else:
            self._present_err = 0
        sdl2.SDL_RenderPresent(self.renderer)
        if texture:
            sdl2.SDL_DestroyTexture(texture)
        self._pending_yuv = None

    def quit(self):
        if not config.OFFSCREEN and self.renderer:
            self._sdl.SDL_DestroyRenderer(self.renderer)
            self._sdl.SDL_DestroyWindow(self.window)
            self._sdl.SDL_Quit()

    # ---- primitives ----
    def fill(self, box, color):
        self.active_draw.rectangle(box, fill=color)

    def rect(self, box, fill=None, outline=None, width=1):
        self.active_draw.rectangle(box, fill=fill, outline=outline, width=width)

    def rect_r(self, box, radius, fill=None, outline=None, width=1):
        self.active_draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.active_draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=width)

    def line(self, p0, p1, fill, width=1):
        self.active_draw.line([p0, p1], fill=fill, width=width)

    @staticmethod
    def _blend_hex(a, b, t):
        def rgb(h):
            h = h.lstrip("#")
            return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        ca, cb = rgb(a), rgb(b)
        return "#%02x%02x%02x" % tuple(int(ca[i] + (cb[i] - ca[i]) * t) for i in range(3))

    def tint(self, color, alpha):
        """等价于 Compose 的 color.copy(alpha=a) 叠在当前背景上。"""
        return self._blend_hex(self.bg, color, alpha)

    def overlay(self, box, color, alpha):
        """真正的半透明覆盖层(用于全屏封面上的文字底衬)。"""
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.screen_width, x1), min(self.screen_height, y1)
        if x1 <= x0 or y1 <= y0:
            return
        region = self.active_image.crop((x0, y0, x1, y1)).convert("RGBA")
        r, g, b = _rgb_tuple(color)
        layer = Image.new("RGBA", region.size, (r, g, b, int(255 * max(0.0, min(1.0, alpha)))))
        self.active_image.paste(Image.alpha_composite(region, layer), (x0, y0))
        self.active_draw = ImageDraw.Draw(self.active_image)

    def overlay_r(self, box, radius, color, alpha):
        """半透明圆角底衬(真 alpha 合成,不是跟背色混色后的不透明色)。"""
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.screen_width, x1), min(self.screen_height, y1)
        if x1 <= x0 or y1 <= y0:
            return
        region = self.active_image.crop((x0, y0, x1, y1)).convert("RGBA")
        mask = Image.new("L", region.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, region.size[0] - 1, region.size[1] - 1],
            radius=int(radius), fill=int(255 * max(0.0, min(1.0, alpha))))
        r, g, b = _rgb_tuple(color)
        layer = Image.new("RGBA", region.size, (r, g, b, 255))
        tile = Image.new("RGBA", region.size)
        tile.paste(layer, (0, 0), mask)
        self.active_image.paste(
            Image.alpha_composite(region, tile), (x0, y0))
        self.active_draw = ImageDraw.Draw(self.active_image)

    def top_bar(self, box, radius, bar_h, color):
        """在圆角卡片顶部画一条与其圆角贴合的色条。
        用卡片圆角遮罩裁切,色条顶部两角 = 卡片顶部两角,不会多出一截。"""
        x0, y0, x1, y1 = [int(v) for v in box]
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0 or bar_h <= 0:
            return
        from PIL import ImageChops
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, w - 1, h - 1], radius=int(radius), fill=255)
        keep = Image.new("L", (w, h), 0)
        ImageDraw.Draw(keep).rectangle([0, 0, w - 1, min(bar_h, h) - 1], fill=255)
        clip = ImageChops.multiply(mask, keep)
        r, g, b = _rgb_tuple(color)
        bar = Image.new("RGBA", (w, h), (r, g, b, 255))
        tile = Image.new("RGBA", (w, h))
        tile.paste(bar, (0, 0), clip)
        region = self.active_image.crop((x0, y0, x1, y1)).convert("RGBA")
        self.active_image.paste(
            Image.alpha_composite(region, tile), (x0, y0))
        self.active_draw = ImageDraw.Draw(self.active_image)

    def text(self, pos, text, size=21, color=None, anchor="la", bold=False):
        c = color or self.fg
        # 假粗体是用描边模拟的,中文在 30px 以下一描就把字腔填死、看着发糊,
        # 所以小字号不再加粗,需要强调请改字号或颜色。
        sw = 1 if (bold and size >= 30) else 0
        self.active_draw.text(pos, text, font=_font(size), fill=c,
                              anchor=anchor, stroke_width=sw, stroke_fill=c)
        return self

    def text_centered(self, cx, cy, text, size=21, color=None, max_width=None,
                      ellipsis=True, bold=False):
        t = text
        if max_width is not None:
            t = self.clip(t, size, max_width, ellipsis)
        c = color or self.fg
        sw = 1 if (bold and size >= 30) else 0     # 同 text():小字号不加假粗
        self.active_draw.text((cx, cy), t, font=_font(size), fill=c, anchor="mm",
                              stroke_width=sw, stroke_fill=c)
        return self

    def clip(self, text, size, max_width, ellipsis=True):
        """按宽度截断加省略号。结果是纯函数,按入参缓存。
        必须缓存:下面是逐字回退重量的,一条中文长标题要跳几十次
        `getbbox()`(掌机实测单次 3.6ms),而播放页每帧都要裁同几条
        标题 —— 不缓存就是白烧 CPU(小窗帧时间因此比全屏多一倍)。"""
        key = (text, size, max_width, ellipsis)
        hit = _clip_cache.get(key)
        if hit is not None:
            return hit
        if self.measure(text, size) <= max_width:
            out = text
        elif not ellipsis:
            out = text
        else:
            suffix = "…"
            while text and self.measure(text + suffix, size) > max_width:
                text = text[:-1]
            out = text + suffix if text else suffix
        if len(_clip_cache) > 512:
            _clip_cache.clear()
        _clip_cache[key] = out
        return out

    def measure(self, text, size):
        f = _font(size)
        b = f.getbbox(text)
        return b[2] - b[0]

    def line_h(self, size):
        """一行字的真实占位高度(ascender → descender)。
        排多行文字时行距必须按它算,不能拿字号凑整:掌机那套
        default.ttf 在 20 号时占位就有 22px,写死 26 的行距再叠上
        「下一行是居中锚点」,两行墨迹就贴上(用户反馈标题与信息行
        之间没有间隔)。"""
        h = _line_cache.get(size)
        if h is None:
            asc, desc = _font(size).getmetrics()
            h = asc + desc
            _line_cache[size] = h
        return h

    def paste_image(self, img, target_w=None, target_h=None, center=None, rounded=0):
        """把 PIL 图像按比例缩放后贴到画布。center=(cx,cy)。"""
        if img is None:
            return None
        if target_w and target_h:
            img = img.copy()
            ratio = min(target_w / img.width, target_h / img.height)
            nw, nh = max(1, int(img.width * ratio)), max(1, int(img.height * ratio))
            img = img.resize((nw, nh), Image.LANCZOS)
            if rounded:
                img = self._rounded(img, rounded)
            if center:
                x = center[0] - nw // 2
                y = center[1] - nh // 2
            else:
                x = (self.screen_width - nw) // 2
                y = (self.screen_height - nh) // 2
            self.active_image.paste(img, (x, y))
            return img
        return None

    def cover_fit(self, img, tw, th, rounded=0):
        """把封面裁剪缩放到填满 (tw,th) 不变形,结果缓存在源图上。
        RG34xxSP 实测:960x960 封面做 LANCZOS+圆角要 64ms,而每帧都重算
        会直接把 CPU 打满(目标 20fps 只有 50ms 预算),进而让 mpv 的
        音频线程抢不到 CPU,表现为切歌后前几秒刺啦作响。"""
        key = (tw, th, int(rounded))
        cache = getattr(img, "_mu_fit", None)
        if cache is None:
            cache = {}
            try:
                img._mu_fit = cache
            except Exception:
                cache = None
        if cache is not None and key in cache:
            return cache[key]
        ratio = max(tw / img.width, th / img.height)
        nw, nh = max(1, int(img.width * ratio)), max(1, int(img.height * ratio))
        out = img.convert("RGB").resize((nw, nh), Image.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        out = out.crop((left, top, left + tw, top + th))
        if rounded:
            out = self._rounded(out, rounded)
        if cache is not None:
            if len(cache) > 3:
                cache.clear()
            cache[key] = out
        return out

    def paste_cover(self, img, box, rounded=0):
        """填充式(cover)裁剪缩放,填满 box 不变形。box=(x0,y0,x1,y1)。"""
        if img is None:
            return None
        x0, y0, x1, y1 = box
        out = self.cover_fit(img, x1 - x0, y1 - y0, rounded)
        self.active_image.paste(out, (x0, y0))
        return out

    def _rounded(self, img, radius):
        from PIL import ImageDraw as _ID
        mask = Image.new("L", img.size, 0)
        d = _ID.Draw(mask)
        d.rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1], radius=radius, fill=255)
        out = Image.new("RGB", img.size, self.bg)
        out.paste(img, (0, 0), mask)
        return out

    # ---- composite widgets ----
    def progress_bar(self, x0, y, x1, ratio, played=None, total=None, h=6):
        ratio = max(0.0, min(1.0, ratio))
        self.rect_r([x0, y, x1, y + h], h // 2, fill=self.bar_bg)
        px = x0 + int((x1 - x0) * ratio)
        if px > x0 + h:
            self.rect_r([x0, y, px, y + h], h // 2, fill=self.accent)
        self.circle(px, y + h // 2, h // 2 + 2, fill=self.fg)

    def list_row(self, text_main, text_sub, x, y, w, selected, h=32, icon=None, fav=False):
        bg = self.accent if selected else (self.panel if (icon is not None or True) else None)
        if selected:
            self.rect_r([x, y, x + w, y + h], 6, fill=self.accent)
        elif fav:
            self.rect_r([x, y, x + w, y + h], 6, fill=self.panel)
        tx = x + 10
        self.text((tx, y + h // 2), text_main, size=20,
                  color=self.fg, anchor="lm")
        if text_sub:
            self.text((x + w - 8, y + h // 2), text_sub, size=16,
                      color=self.fg if selected else self.text_sub, anchor="rm")
        if fav:
            self.text((x + w - 8, y + h // 2), "♥", size=16, color=self.heart, anchor="rm")

    def help_bar(self, items, y=None):
        """items: [(btn,label),...]  底部按键提示。"""
        y = y if y is not None else self.screen_height - 22
        x = 10
        for btn, label in items:
            bw = max(24, self.measure(btn, 15) + 12)
            self.rect_r([x, y - 11, x + bw, y + 11], 5, fill=self.panel_d)
            self.text((x + bw // 2, y), btn, size=15, color=self.highlight, anchor="mm")
            lw = self.measure(label, 15) + 10
            self.text((x + bw + 4, y), label, size=15, color=self.text_sub, anchor="lm")
            x += bw + lw + 14

    def top_title(self, left, right, y=16):
        self.text((12, y), left, size=20, color=self.fg, anchor="lm")
        self.text((self.screen_width - 12, y), right, size=18, color=self.text_sub, anchor="rm")

    # ---- 控制图标 ----
    # ---- 抗锯齿:图形先画到 3 倍大的离屏图再缩小,结果按参数缓存 ----
    _aa_cache = {}

    def _make_tile(self, paint, radius, scale=3):
        side = int(radius * 2 * scale) + scale * 4
        if side <= 0:
            return None
        tile = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        old = self.active_draw
        self.active_draw = ImageDraw.Draw(tile)
        try:
            paint(side / 2.0, side / 2.0, radius * scale)
        finally:
            self.active_draw = old
        return tile.resize((max(1, side // scale), max(1, side // scale)), Image.LANCZOS)

    def _tile(self, key, paint, radius):
        """取(或首次生成)一个抗锯齿图块。每个图标一生只算一次,大幅降低 CPU 占用。"""
        tile = UserInterface._aa_cache.get(key)
        if tile is None:
            try:
                tile = self._make_tile(paint, radius)
            except Exception as e:
                from core import logger
                logger.error("抗锯齿图块生成失败 %s" % (key[0],), e)   # 不再静默吞异常
                return None
            if len(UserInterface._aa_cache) > 240:
                UserInterface._aa_cache.clear()
            UserInterface._aa_cache[key] = tile
        return tile

    def icon_aa(self, cx, cy, kind, color, r=16):
        """平滑版图标(消除 PIL 多边形的锯齿)。"""
        tile = self._tile(("icon", kind, int(r), color),
                          lambda x, y, rr: self.ctrl_icon(x, y, kind, color, rr),
                          r + 2)
        if tile is None:
            return self.ctrl_icon(cx, cy, kind, color, r)
        self.active_image.paste(tile, (int(cx - tile.width / 2.0),
                                       int(cy - tile.height / 2.0)), tile)

    def circle_aa(self, cx, cy, r, fill=None, outline=None, width=1):
        tile = self._tile(("circ", int(r), fill, outline, int(width)),
                          lambda x, y, rr: self.circle(
                              x, y, rr, fill=fill, outline=outline,
                              width=max(1, int(width * 3))),
                          r + 1)
        if tile is None:
            return self.circle(cx, cy, r, fill=fill, outline=outline, width=width)
        self.active_image.paste(tile, (int(cx - tile.width / 2.0),
                                       int(cy - tile.height / 2.0)), tile)

    def clear_aa_cache(self):
        """换主题时颜色变了,缓存必须失效。"""
        UserInterface._aa_cache.clear()

    @staticmethod
    def _heart_pts(cx, cy, r, n=72):
        """参数化心形点集(单一多边形,不会中间留洞)。
        数学式 y 轴朝上、屏幕朝下,所以取负。"""
        raw = []
        for i in range(n):
            t = 2 * math.pi * i / n
            hx = 16 * math.sin(t) ** 3
            hy = (13 * math.cos(t) - 5 * math.cos(2 * t)
                  - 2 * math.cos(3 * t) - math.cos(4 * t))
            raw.append((hx, hy))
        xs = [p[0] for p in raw]
        ys = [p[1] for p in raw]
        ox = (min(xs) + max(xs)) / 2.0
        oy = (min(ys) + max(ys)) / 2.0
        sc = (2.0 * r) / max(max(xs) - min(xs), max(ys) - min(ys))
        return [(cx + (x - ox) * sc, cy - (y - oy) * sc) for x, y in raw]

    def ctrl_icon(self, cx, cy, kind, color, r=16, outline=None):
        d = self.active_draw
        if kind == "play":
            d.polygon([(cx - r * 0.6, cy - r), (cx - r * 0.6, cy + r), (cx + r, cy)], fill=color)
        elif kind == "pause":
            w = r * 0.34
            d.rectangle([cx - r * 0.7, cy - r, cx - r * 0.7 + w, cy + r], fill=color)
            d.rectangle([cx + r * 0.7 - w, cy - r, cx + r * 0.7, cy + r], fill=color)
        elif kind == "prev":
            # Material SkipPrevious = |◀  :左侧竖条,三角尖朝左
            bw = max(2, int(r * 0.20))
            d.rectangle([cx - r * 0.92, cy - r * 0.82, cx - r * 0.92 + bw, cy + r * 0.82],
                        fill=color)
            d.polygon([(cx + r * 0.80, cy - r * 0.78), (cx + r * 0.80, cy + r * 0.78),
                       (cx - r * 0.52, cy)], fill=color)
        elif kind == "next":
            # Material SkipNext = ▶|  :三角尖朝右,右侧竖条
            bw = max(2, int(r * 0.20))
            d.rectangle([cx + r * 0.92 - bw, cy - r * 0.82, cx + r * 0.92, cy + r * 0.82],
                        fill=color)
            d.polygon([(cx - r * 0.80, cy - r * 0.78), (cx - r * 0.80, cy + r * 0.78),
                       (cx + r * 0.52, cy)], fill=color)
        elif kind == "fullscreen":
            lw = max(2, int(r * 0.16))
            q = r * 0.85
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                d.line([cx + sx * q, cy + sy * q, cx + sx * q, cy + sy * q * 0.45],
                       fill=color, width=lw)
                d.line([cx + sx * q, cy + sy * q, cx + sx * q * 0.45, cy + sy * q],
                       fill=color, width=lw)
        elif kind in ("heart", "heart_outline"):
            # 实心与空心共用同一条参数化心形轮廓 ——
            # 之前空心是“两个椭圆 + 两条斜线”拼的,接缝对不上,
            # 未收藏时看着散架、跟实心版也不是一个形状。
            if kind == "heart":
                d.polygon(self._heart_pts(cx, cy, r), fill=color)
            else:
                lw = max(2, int(round(r * 0.26)))
                pts = self._heart_pts(cx, cy, max(2.0, r - lw * 0.45))
                d.line(pts + [pts[0]], fill=color, width=lw, joint="curve")
        elif kind == "note":
            lw = max(2, int(r * 0.14))
            d.ellipse([cx - r * 0.9, cy + r * 0.25, cx - r * 0.15, cy + r * 0.85], fill=color)
            d.ellipse([cx + r * 0.15, cy - r * 0.05, cx + r * 0.9, cy + r * 0.55], fill=color)
            d.line([cx - r * 0.18, cy + r * 0.55, cx - r * 0.18, cy - r * 0.85], fill=color, width=lw)
            d.line([cx + r * 0.87, cy + r * 0.25, cx + r * 0.87, cy - r * 0.7], fill=color, width=lw)
            d.line([cx - r * 0.18, cy - r * 0.85, cx + r * 0.87, cy - r * 0.7], fill=color, width=lw * 2)
        elif kind == "folder":
            d.rounded_rectangle([cx - r, cy - r * 0.6, cx + r, cy + r * 0.75],
                                radius=max(2, int(r * 0.22)), fill=color)
            d.rounded_rectangle([cx - r, cy - r * 0.9, cx - r * 0.15, cy - r * 0.35],
                                radius=max(2, int(r * 0.2)), fill=color)
        elif kind == "queue":
            lw = max(2, int(r * 0.16))
            for i, yy in enumerate((-0.55, 0.0, 0.55)):
                d.line([cx - r, cy + r * yy, cx + r * 0.35, cy + r * yy], fill=color, width=lw)
            d.polygon([(cx + r * 0.35, cy - r * 0.75), (cx + r, cy - r * 0.35),
                       (cx + r * 0.35, cy + r * 0.05)], fill=color)
        elif kind == "library":
            # Material library_music:圆角方框 + 里面的音符
            lw = max(1, int(round(r * 0.15)))
            d.rounded_rectangle([cx - r * 0.92, cy - r * 0.82,
                                 cx + r * 0.92, cy + r * 0.82],
                                radius=r * 0.28, outline=color, width=lw)
            sx = cx + r * 0.30
            d.line([sx, cy - r * 0.42, sx, cy + r * 0.24], fill=color, width=lw)
            d.ellipse([sx - r * 0.46, cy + r * 0.10, sx - r * 0.02, cy + r * 0.50],
                      fill=color)
            d.line([sx, cy - r * 0.42, sx + r * 0.28, cy - r * 0.56],
                   fill=color, width=lw)
        elif kind == "disc":
            # 唱片:外圈 + 内圈 + 中孔
            lw = max(1, int(round(r * 0.15)))
            d.ellipse([cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9],
                      outline=color, width=lw)
            d.ellipse([cx - r * 0.46, cy - r * 0.46, cx + r * 0.46, cy + r * 0.46],
                      outline=color, width=lw)
            d.ellipse([cx - r * 0.14, cy - r * 0.14, cx + r * 0.14, cy + r * 0.14],
                      fill=color)
        elif kind == "grid":
            # 2×2 圆角格(收藏/列表视图)
            g, s = r * 0.14, r * 0.64
            lw = max(1, int(round(r * 0.13)))
            for ax in (-1, 1):
                for ay in (-1, 1):
                    x0 = cx + (g if ax > 0 else -g - s)
                    y0 = cy + (g if ay > 0 else -g - s)
                    d.rounded_rectangle([x0, y0, x0 + s, y0 + s],
                                        radius=s * 0.22, outline=color, width=lw)
        elif kind == "stack":
            # 两张叠放的卡片
            lw = max(1, int(round(r * 0.14)))
            d.rounded_rectangle([cx - r * 0.55, cy - r * 0.85, cx + r * 0.85, cy - r * 0.20],
                                radius=r * 0.18, outline=color, width=lw)
            d.rounded_rectangle([cx - r * 0.85, cy - r * 0.35, cx + r * 0.55, cy + r * 0.85],
                                radius=r * 0.18, fill=self.bg, outline=color, width=lw)
        elif kind == "chevron":
            lw = max(2, int(r * 0.18))
            d.line([cx - r * 0.4, cy - r * 0.8, cx + r * 0.5, cy], fill=color, width=lw)
            d.line([cx + r * 0.5, cy, cx - r * 0.4, cy + r * 0.8], fill=color, width=lw)
        elif kind == "back":
            lw = max(2, int(r * 0.18))
            d.line([cx + r * 0.4, cy - r * 0.8, cx - r * 0.5, cy], fill=color, width=lw)
            d.line([cx - r * 0.5, cy, cx + r * 0.4, cy + r * 0.8], fill=color, width=lw)
        elif kind == "search":
            lw = max(2, int(r * 0.16))
            d.ellipse([cx - r * 0.85, cy - r * 0.85, cx + r * 0.25, cy + r * 0.25],
                      outline=color, width=lw)
            d.line([cx + r * 0.2, cy + r * 0.2, cx + r * 0.9, cy + r * 0.9], fill=color, width=lw)
        elif kind == "refresh":
            lw = max(2, int(r * 0.17))
            d.arc([cx - r * 0.8, cy - r * 0.8, cx + r * 0.8, cy + r * 0.8], 40, 300, fill=color, width=lw)
            d.polygon([(cx + r * 0.9, cy - r * 0.15), (cx + r * 0.25, cy - r * 0.3),
                       (cx + r * 0.7, cy + r * 0.45)], fill=color)
        elif kind == "power":
            # 电源符号:顶部开口的圆环 + 竖线(设置最外层“退出程序”用)
            lw = max(2, int(r * 0.16))
            d.arc([cx - r * 0.85, cy - r * 0.85, cx + r * 0.85, cy + r * 0.85],
                  300, 240, fill=color, width=lw)
            d.line([cx, cy - r * 0.95, cx, cy - r * 0.05], fill=color, width=lw)
        elif kind == "sliders":
            # 设置:齿轮。用“粗圆环 + 8 根径向短齿”,中心天然透明 ——
            # 旧版三滑块靠 fill=self.bg 挖圆心,放到弹层/深色底上会
            # 露出一个背景色圆点。
            lw = max(2, int(round(r * 0.30)))
            rr = r * 0.58
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                      outline=color, width=lw)
            for i in range(8):
                ang = math.pi * i / 4.0 + math.pi / 8
                c0, s0 = math.cos(ang), math.sin(ang)
                d.line([cx + c0 * (rr + lw * 0.15), cy + s0 * (rr + lw * 0.15),
                        cx + c0 * (r * 0.98), cy + s0 * (r * 0.98)],
                       fill=color, width=lw)
        elif kind == "info":
            lw = max(2, int(r * 0.15))
            d.ellipse([cx - r * 0.85, cy - r * 0.85, cx + r * 0.85, cy + r * 0.85],
                      outline=color, width=lw)
            d.text((cx, cy + r * 0.18), "i", font=_font(int(r * 1.25)), fill=color, anchor="mm")
        elif kind == "palette":
            lw = max(2, int(r * 0.14))
            d.ellipse([cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9],
                      outline=color, width=lw)
            d.ellipse([cx - r * 0.45, cy - r * 0.35, cx - r * 0.05, cy + 0.05 * r], fill=color)
            d.ellipse([cx + r * 0.1, cy - r * 0.55, cx + r * 0.5, cy - r * 0.15], fill=color)
            d.ellipse([cx + r * 0.25, cy + r * 0.1, cx + r * 0.65, cy + r * 0.5], fill=color)
        elif kind == "timer":
            lw = max(2, int(r * 0.14))
            d.ellipse([cx - r * 0.8, cy - r * 0.65, cx + r * 0.8, cy + r * 0.95],
                      outline=color, width=lw)
            d.line([cx, cy + r * 0.15, cx + r * 0.4, cy - r * 0.25], fill=color, width=lw)
            d.line([cx - r * 0.35, cy - r * 0.95, cx + r * 0.35, cy - r * 0.95], fill=color, width=lw)
        elif kind == "cloud":
            lw = max(2, int(r * 0.14))
            d.ellipse([cx - r * 0.9, cy - r * 0.2, cx - r * 0.1, cy + r * 0.6], outline=color, width=lw)
            d.ellipse([cx - r * 0.4, cy - r * 0.75, cx + r * 0.5, cy + r * 0.15], outline=color, width=lw)
            d.ellipse([cx + r * 0.05, cy - r * 0.25, cx + r * 0.9, cy + r * 0.6], outline=color, width=lw)
            d.line([cx - r * 0.5, cy + r * 0.55, cx + r * 0.5, cy + r * 0.55], fill=color, width=lw)
        elif kind == "image":
            lw = max(2, int(r * 0.13))
            d.rounded_rectangle([cx - r * 0.9, cy - r * 0.7, cx + r * 0.9, cy + r * 0.7],
                                radius=max(2, int(r * 0.2)), outline=color, width=lw)
            d.ellipse([cx - r * 0.55, cy - r * 0.45, cx - r * 0.15, cy - r * 0.05], fill=color)
            d.polygon([(cx - r * 0.85, cy + r * 0.62), (cx - r * 0.15, cy - r * 0.05),
                       (cx + r * 0.85, cy + r * 0.62)], fill=color)
        elif kind == "volume":
            lw = max(2, int(r * 0.14))
            d.polygon([(cx - r * 0.85, cy - r * 0.3), (cx - r * 0.4, cy - r * 0.3),
                       (cx + r * 0.05, cy - r * 0.8), (cx + r * 0.05, cy + r * 0.8),
                       (cx - r * 0.4, cy + r * 0.3), (cx - r * 0.85, cy + r * 0.3)], fill=color)
            d.arc([cx - r * 0.1, cy - r * 0.6, cx + r * 0.9, cy + r * 0.6], -50, 50, fill=color, width=lw)
            d.arc([cx - r * 0.4, cy - r * 0.95, cx + r * 1.15, cy + r * 0.95], -50, 50, fill=color, width=lw)
        elif kind == "forward":
            d.polygon([(cx - r * 0.9, cy - r * 0.6), (cx - r * 0.05, cy),
                       (cx - r * 0.9, cy + r * 0.6)], fill=color)
            d.polygon([(cx + r * 0.05, cy - r * 0.6), (cx + r * 0.9, cy),
                       (cx + r * 0.05, cy + r * 0.6)], fill=color)
        elif kind == "text_size":
            d.text((cx - r * 0.35, cy), "A", font=_font(int(r * 1.7)), fill=color, anchor="mm")
            d.text((cx + r * 0.62, cy + r * 0.35), "a", font=_font(int(r * 1.0)), fill=color, anchor="mm")
        elif kind == "film":
            # 胶片:横向圆角框 + 上下两排齿孔 + 中间播放三角。
            # 上一版画成竖向外框加两条内线,在 r=13 下看着像一扇门。
            lw = max(1, int(round(r * 0.13)))
            d.rounded_rectangle([cx - r * 0.95, cy - r * 0.70,
                                 cx + r * 0.95, cy + r * 0.70],
                                radius=r * 0.18, outline=color, width=lw)
            s = max(1, r * 0.11)
            for i in (-1, 0, 1):
                px0 = cx + i * r * 0.56
                d.rectangle([px0 - s, cy - r * 0.66,
                             px0 + s, cy - r * 0.66 + s * 1.7], fill=color)
                d.rectangle([px0 - s, cy + r * 0.66 - s * 1.7,
                             px0 + s, cy + r * 0.66], fill=color)
            q = r * 0.34
            d.polygon([(cx - q * 0.55, cy - q), (cx - q * 0.55, cy + q),
                       (cx + q * 0.95, cy)], fill=color)
        elif kind == "subtitle":
            # 字幕:外框 + 底部两条左对齐短横
            lw = max(1, int(round(r * 0.13)))
            d.rounded_rectangle([cx - r * 0.92, cy - r * 0.68,
                                 cx + r * 0.92, cy + r * 0.68],
                                radius=r * 0.20, outline=color, width=lw)
            d.line([cx - r * 0.62, cy + r * 0.10, cx + r * 0.10, cy + r * 0.10],
                   fill=color, width=lw)
            d.line([cx - r * 0.62, cy + r * 0.40, cx + r * 0.62, cy + r * 0.40],
                   fill=color, width=lw)
        elif kind == "audio":
            # 音轨:中间一条竖线 + 左右对称的弧形声波
            lw = max(1, int(round(r * 0.14)))
            d.polygon([(cx - r * 0.80, cy - r * 0.30), (cx - r * 0.30, cy - r * 0.30),
                       (cx + r * 0.10, cy - r * 0.80), (cx + r * 0.10, cy + r * 0.80),
                       (cx - r * 0.30, cy + r * 0.30), (cx - r * 0.80, cy + r * 0.30)],
                      fill=color)
            d.arc([cx - r * 0.10, cy - r * 0.55, cx + r * 0.55, cy + r * 0.55],
                  -60, 60, fill=color, width=lw)
            d.arc([cx - r * 0.10, cy - r * 0.88, cx + r * 0.92, cy + r * 0.88],
                  -60, 60, fill=color, width=lw)
        elif kind == "aspect":
            # 画面比例:大框套一个小一号的偏移框,示意换比例
            lw = max(1, int(round(r * 0.13)))
            d.rounded_rectangle([cx - r * 0.92, cy - r * 0.62,
                                 cx + r * 0.52, cy + r * 0.62],
                                radius=r * 0.14, outline=color, width=lw)
            d.rounded_rectangle([cx - r * 0.52, cy - r * 0.62,
                                 cx + r * 0.92, cy + r * 0.62],
                                radius=r * 0.14, outline=color, width=lw)
        elif kind == "speed":
            # 倍速:半圆表盘 + 指针 + 底部刻度
            lw = max(1, int(round(r * 0.14)))
            d.arc([cx - r * 0.85, cy - r * 0.85, cx + r * 0.85, cy + r * 0.85],
                  200, 340, fill=color, width=lw)
            d.line([cx, cy, cx + r * 0.52, cy - r * 0.42], fill=color, width=lw)
            d.ellipse([cx - r * 0.14, cy - r * 0.14, cx + r * 0.14, cy + r * 0.14],
                      fill=color)
            d.line([cx - r * 0.85, cy + r * 0.62, cx + r * 0.85, cy + r * 0.62],
                   fill=color, width=lw)
        elif kind == "recent":
            # 最近播放:正圆表盘 + 指针 + 顶部一段逆时针回旋箭头。
            # 之前椭圆不是正圆(宽 1.27r 高 1.47r)、箭头位置靠猜,所以歪。
            lw = max(1, int(round(r * 0.15)))
            rr = r * 0.72
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                      outline=color, width=lw)
            d.line([cx, cy, cx, cy - rr * 0.60], fill=color, width=lw)
            d.line([cx, cy, cx + rr * 0.46, cy + rr * 0.10], fill=color, width=lw)
            ar = rr + r * 0.28
            d.arc([cx - ar, cy - ar, cx + ar, cy + ar], 250, 350,
                  fill=color, width=lw)
            rad = math.radians(250)
            ex, ey = cx + ar * math.cos(rad), cy + ar * math.sin(rad)
            q = r * 0.34
            d.polygon([(ex - q * 0.95, ey + q * 0.10),
                       (ex + q * 0.20, ey - q * 0.85),
                       (ex + q * 0.45, ey + q * 0.80)], fill=color)
        elif kind == "list":
            # 播放列表:三行 + 行首小方块
            lw = max(1, int(round(r * 0.14)))
            s = r * 0.22
            for i, yy in enumerate((-0.58, 0.0, 0.58)):
                d.rectangle([cx - r * 0.88, cy + r * yy - s / 2,
                             cx - r * 0.88 + s, cy + r * yy + s / 2], fill=color)
                d.line([cx - r * 0.52, cy + r * yy, cx + r * 0.88, cy + r * yy],
                       fill=color, width=lw)
        elif kind == "folder_video":
            # 文件夹 + 里面的播放三角
            d.rounded_rectangle([cx - r, cy - r * 0.6, cx + r, cy + r * 0.75],
                                radius=max(2, int(r * 0.22)), fill=color)
            d.rounded_rectangle([cx - r, cy - r * 0.9, cx - r * 0.15, cy - r * 0.35],
                                radius=max(2, int(r * 0.2)), fill=color)
            q = r * 0.34
            d.polygon([(cx - q * 0.7, cy - q), (cx - q * 0.7, cy + q),
                       (cx + q, cy)], fill=self.bg)
        elif kind in ("order", "repeat", "repeat_one", "shuffle"):
            self._mode_icon(cx, cy, kind, color, r)

    def video_frame(self, img, box, mode="keep", rounded=0):
        """把视频帧贴进 box=(x0,y0,x1,y1)。

        两种帧:① PIL 图(libmpv/回退) → 原逻辑缩放后 paste;② YUVFrame(原始 NV21 帧) → 不当 PIL 贴,
        而是记下来交给 _present 用 SDL NV21 纹理(GPU 转色+缩放),并在画布该区域打透明洞。"""
        if img is None:
            return None
        if hasattr(img, "y") and hasattr(img, "uv"):
            self._pending_yuv = (img, box, mode)
            x0, y0, x1, y1 = (int(v) for v in box)
            self.active_draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=(0, 0, 0, 0))
            return img
        x0, y0, x1, y1 = (int(v) for v in box)
        tw, th = max(1, x1 - x0), max(1, y1 - y0)
        if (img.width, img.height) == (tw, th):
            out = img
        elif mode == "stretch":
            out = img.resize((tw, th), Image.BILINEAR)
        elif mode == "fill":
            out = self.cover_fit(img, tw, th, 0)   # 圆角统一在末尾用遮罩处理
        else:
            # keep 但不能原样贴!帧尺寸与目标不符时(小窗模式、或取帧
            # 失败退回全屏尺寸的 stub)会把整个屏幕盖住 —— 等比缩放后居中。
            r = min(tw / img.width, th / img.height)
            nw, nh = max(1, int(img.width * r)), max(1, int(img.height * r))
            canvas = Image.new("RGB", (tw, th), "#000000")
            canvas.paste(img.resize((nw, nh), Image.BILINEAR),
                         ((tw - nw) // 2, (th - nh) // 2))
            out = canvas
        if rounded:
            # 用圆角遮罩贴:四角透出下方已画的圆角卡片背景,不会露直角。
            mask = Image.new("L", (tw, th), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, tw - 1, th - 1], radius=int(rounded), fill=255)
            self.active_image.paste(out, (x0, y0), mask)
        else:
            self.active_image.paste(out, (x0, y0))
        return out

    def fit_frame(self, img, box, rounded=0):
        """等比缩放居中(不裁切),用于缩略图/封面。"""
        if img is None:
            return None
        x0, y0, x1, y1 = (int(v) for v in box)
        tw, th = max(1, x1 - x0), max(1, y1 - y0)
        ratio = min(tw / img.width, th / img.height)
        nw, nh = max(1, int(img.width * ratio)), max(1, int(img.height * ratio))
        key = ("fit", nw, nh, int(rounded))
        cache = getattr(img, "_mv_fit", None)
        if cache is None:
            cache = {}
            try:
                img._mv_fit = cache
            except Exception:
                cache = None
        out = cache.get(key) if cache is not None else None
        if out is None:
            out = img.resize((nw, nh), Image.LANCZOS)
            if rounded:
                out = self._rounded(out, rounded)
            if cache is not None:
                if len(cache) > 4:
                    cache.clear()
                cache[key] = out
        self.active_image.paste(out, (x0 + (tw - nw) // 2, y0 + (th - nh) // 2))
        return out

    def _mode_icon(self, cx, cy, kind, color, r):
        """播放模式图标。

        shuffle / repeat / repeat_one 直接用 Material Icons 的原始矢量轮廓
        (24×24 视口,全是直线段,拆成多边形填充),比自己用线段拼出来的
        方得正。order(顺序播放) 保留手绘的三行+箭头。"""
        d = self.active_draw
        polys = MODE_PATHS.get(kind)
        if polys:
            s = (2 * r) / 24.0
            for pts in polys:
                d.polygon([(cx + (x - 12) * s, cy + (y - 12) * s) for x, y in pts],
                          fill=color)
            return
        lw = max(1, int(round(r * 0.14)))
        if kind == "order":
            ys = (-0.6, 0.05, 0.7)
            for y in ys:
                d.line([cx - r, cy + r * y, cx + r * 0.3, cy + r * y],
                       fill=color, width=lw)
            d.polygon([(cx + r * 0.3, cy + r * (ys[0] - 0.3)),
                       (cx + r, cy + r * ys[0]),
                       (cx + r * 0.3, cy + r * (ys[0] + 0.3))], fill=color)



# 便捷获取单例
_ui = None


def get_ui():
    global _ui
    if _ui is None:
        _ui = UserInterface()
    return _ui
