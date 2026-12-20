package com.mumu.video.ui

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.nativeCanvas
import com.mumu.video.core.Palette

/** 一个可点区域(虚拟像素)。触摸命中后执行对应动作。 */
class Hit(
    val l: Float, val t: Float, val r: Float, val b: Float,
    val tag: String,
    val onTap: (() -> Unit)? = null,
    val onLong: (() -> Unit)? = null,
)

/**
 * 绘图工具箱 —— h700/ui/graphic.py 的安卓移植。
 *
 * 两条硬规矩:
 *   1) 所有坐标/尺寸一律"虚拟像素",调用处才乘 scale。这样页面代码能和
 *      母体一行一行对着写,改布局时两边同步不容易漏。
 *   2) 文字用 android.graphics.Paint 直接画在 nativeCanvas 上,不走 Compose
 *      的 TextLayout —— 我们要的是 PIL 那种"给基线+锚点就能画"的模型,
 *      而且逐帧画十几条文字时这条路最省。
 */
class Skin(var m: Metrics, val pal: Palette) {
    val vw: Int get() = m.vw
    val vh: Int get() = m.vh
    private val s: Float get() = m.scale

    private var canvas: Canvas? = null
    private var clip: Path? = null

    /** 本帧登记的可点区域(每帧重建,不做成 state,避免绘制过程触发重组)。 */
    val hits = ArrayList<Hit>()

    private val paintCache = HashMap<Int, Paint>()
    /** 裁字结果缓存。长列表滞动时进出屏的标题很多,整表 clear 会让缓存形同虚设,
     *  改成按访问序逐出(measureText 每帧每条都要跑,不缓存就是逐帧量几百个字符串)。 */
    private val clipCache = object : LinkedHashMap<Triple<String, Int, Int>, String>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Triple<String, Int, Int>, String>?) =
            size > 1024
    }
    private var tf: Typeface = Typeface.create("sans-serif", Typeface.NORMAL)
    private var tfBold: Typeface = Typeface.create("sans-serif", Typeface.BOLD)

    fun begin(scope: DrawScope) {
        canvas = scope.drawContext.canvas.nativeCanvas
        hits.clear()
    }

    fun end() {
        canvas = null
    }

    // ---- 画笔 ----
    private fun paint(sizePx: Float, color: Int, bold: Boolean, stroke: Float = 0f): Paint {
        val key = (sizePx.toInt() shl 2) or (if (bold) 2 else 0) or (if (stroke > 0) 1 else 0)
        val p = paintCache.getOrPut(key) {
            Paint(Paint.ANTI_ALIAS_FLAG).apply {
                isFilterBitmap = true
                isDither = false
            }
        }
        p.typeface = if (bold) tfBold else tf
        p.textSize = sizePx
        p.color = color
        p.style = if (stroke > 0) Paint.Style.STROKE else Paint.Style.FILL
        p.strokeWidth = stroke
        p.strokeCap = Paint.Cap.ROUND
        p.strokeJoin = Paint.Join.ROUND
        return p
    }

    private fun fill(sizePx: Float, color: Int): Paint = paint(sizePx, color, false)

    // ---- 文字 ----
    /** 文本宽度(虚拟像素)。与母体 ui.measure(text, size) 同义。 */
    fun measure(text: String, size: Float): Float {
        if (text.isEmpty()) return 0f
        return fill(m.sp(size), Color.BLACK).let {
            it.measureText(text) / s
        }
    }

    /** 一行字的真实占位高度(虚拟像素),排版行距必须用它,不能拿字号凑。 */
    fun lineH(size: Float): Float {
        val p = fill(m.sp(size), Color.BLACK)
        val fm = p.fontMetrics
        return (fm.descent - fm.ascent) / s
    }

    /**
     * 画文字。anchor 同 PIL:水平 l/m/r,垂直 a(ascender)/m/d/s(基线)。
     * 返回本行宽度,方便接着往右排。
     */
    fun text(x: Float, y: Float, text: String, size: Float, color: Int,
             anchor: String = "la", bold: Boolean = false): Float {
        val c = canvas ?: return 0f
        if (text.isEmpty()) return 0f
        val sizePx = m.sp(size)
        val p = paint(sizePx, color, bold)
        val w = p.measureText(text)
        val fm = p.fontMetrics
        var px = x * s
        var py = y * s
        when (anchor.firstOrNull() ?: 'l') {
            'm' -> px -= w / 2f
            'r' -> px -= w
        }
        when (anchor.lastOrNull() ?: 'a') {
            'a' -> py -= fm.ascent
            'm' -> py -= (fm.ascent + fm.descent) / 2f
            'd' -> py -= fm.descent
        }
        c.drawText(text, px, py, p)
        return w / s
    }

    /** 居中画,自动裁断加省略号(母体 text_centered 的等价物)。 */
    fun textCentered(cx: Float, cy: Float, text: String, size: Float, color: Int,
                     maxWidth: Float = -1f, bold: Boolean = false) {
        val t = if (maxWidth > 0) clip(text, size, maxWidth) else text
        text(cx, cy, t, size, color, "mm", bold)
    }

    /** 按宽度截断加省略号,结果缓存(逐帧裁同一条长标题很费)。 */
    fun clip(text: String, size: Float, maxWidth: Float, ellipsis: Boolean = true): String {
        if (maxWidth <= 0) return text
        val key = Triple(text, size.toInt(), maxWidth.toInt())
        clipCache[key]?.let { return it }
        val out: String = when {
            measure(text, size) <= maxWidth -> text
            !ellipsis -> text
            else -> {
                var t = text
                while (t.isNotEmpty() && measure(t + "…", size) > maxWidth) t = t.dropLast(1)
                t + "…"
            }
        }
        if (clipCache.size > 2048) clipCache.clear()
        clipCache[key] = out
        return out
    }

    // ---- 几何 ----
    fun rect(l: Float, t: Float, r: Float, b: Float, fillColor: Int? = null,
             outline: Int? = null, width: Float = 1f) {
        val c = canvas ?: return
        val rf = RectF(l * s, t * s, r * s, b * s)
        if (fillColor != null) c.drawRect(rf, fill(1f, fillColor))
        if (outline != null) {
            val p = paint(1f, outline, false, (width * s).coerceAtLeast(1f))
            c.drawRect(rf, p)
        }
    }

    fun rectR(l: Float, t: Float, r: Float, b: Float, radius: Float,
              fillColor: Int? = null, outline: Int? = null, width: Float = 1f) {
        val c = canvas ?: return
        val rf = RectF(l * s, t * s, r * s, b * s)
        val rr = radius * s
        if (fillColor != null) c.drawRoundRect(rf, rr, rr, fill(1f, fillColor))
        if (outline != null) {
            val p = paint(1f, outline, false, (width * s).coerceAtLeast(1f))
            c.drawRoundRect(rf, rr, rr, p)
        }
    }

    fun circle(cx: Float, cy: Float, r: Float, fillColor: Int? = null,
               outline: Int? = null, width: Float = 1f) {
        val c = canvas ?: return
        if (fillColor != null) c.drawCircle(cx * s, cy * s, r * s, fill(1f, fillColor))
        if (outline != null) {
            c.drawCircle(cx * s, cy * s, r * s,
                         paint(1f, outline, false, (width * s).coerceAtLeast(1f)))
        }
    }

    fun line(x0: Float, y0: Float, x1: Float, y1: Float, color: Int, width: Float = 1f) {
        canvas?.drawLine(x0 * s, y0 * s, x1 * s, y1 * s,
                         paint(1f, color, false, (width * s).coerceAtLeast(1f)))
    }

    /** 垂直线性渐变填充(top → bottom),启动页背景用。 */
    fun gradientV(l: Float, t: Float, r: Float, b: Float, top: Int, bottom: Int) {
        val c = canvas ?: return
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.shader = android.graphics.LinearGradient(
            0f, t * s, 0f, b * s, top, bottom, android.graphics.Shader.TileMode.CLAMP)
        c.drawRect(l * s, t * s, r * s, b * s, p)
    }

    /** 真半透明覆盖层(母体 overlay():压暗背景、封面底衬都用它)。 */
    fun overlay(l: Float, t: Float, r: Float, b: Float, color: Int, alpha: Float) {
        canvas?.drawRect(l * s, t * s, r * s, b * s, fill(1f, withAlpha(color, alpha)))
    }

    fun overlayR(l: Float, t: Float, r: Float, b: Float, radius: Float,
                 color: Int, alpha: Float) {
        val c = canvas ?: return
        val rr = radius * s
        c.drawRoundRect(RectF(l * s, t * s, r * s, b * s), rr, rr,
                        fill(1f, withAlpha(color, alpha)))
    }

    /** 圆角卡片顶部贴一条色带(弹层卡片用)。 */
    fun topBar(l: Float, t: Float, r: Float, b: Float, radius: Float, barH: Float, color: Int) {
        val c = canvas ?: return
        val path = Path()
        path.addRoundRect(
            RectF(l * s, t * s, r * s, b * s),
            radius * s, radius * s, Path.Direction.CW)
        val save = c.save()
        c.clipPath(path)
        c.drawRect(l * s, t * s, r * s, t * s + barH * s, fill(1f, color))
        c.restoreToCount(save)
    }

    private fun withAlpha(color: Int, alpha: Float): Int =
        (color and 0x00FFFFFF) or ((255 * alpha.coerceIn(0f, 1f)).toInt() shl 24)

    /**
     * 把 block 的绘制裁到矩形内(虚拟像素)。列表连续滚动时要靠它把滚到
     * 顶栏/导航栏后面的行裁掉 —— 否则半滚出的行会盖住顶部返回箭头那一排。
     * 注意:hit() 热区不受裁剪影响,调用处要自己把热区 y 钳到可视区。
     */
    fun clip(l: Float, t: Float, r: Float, b: Float, block: () -> Unit) {
        val c = canvas ?: return
        val save = c.save()
        c.clipRect(l * s, t * s, r * s, b * s)
        block()
        c.restoreToCount(save)
    }

    // ---- 位图 ----
    /** 等比缩放居中贴入 box(不裁切),用于缩略图。 */
    fun fit(bmp: Bitmap, l: Float, t: Float, r: Float, b: Float, rounded: Float = 0f) {
        val c = canvas ?: return
        val tw = (r - l) * s
        val th = (b - t) * s
        if (tw <= 0f || th <= 0f) return
        val ratio = minOf(tw / bmp.width, th / bmp.height)
        val nw = (bmp.width * ratio).coerceAtLeast(1f)
        val nh = (bmp.height * ratio).coerceAtLeast(1f)
        val dst = RectF(l * s + (tw - nw) / 2f, t * s + (th - nh) / 2f,
                        l * s + (tw - nw) / 2f + nw, t * s + (th - nh) / 2f + nh)
        withClipRound(rounded, dst) { c.drawBitmap(bmp, null, dst, fill(1f, Color.WHITE)) }
    }

    /** 裁切填满 box(宫格封面用)。 */
    fun cover(bmp: Bitmap, l: Float, t: Float, r: Float, b: Float, rounded: Float = 0f) {
        val c = canvas ?: return
        val dst = RectF(l * s, t * s, r * s, b * s)
        val ratio = maxOf(dst.width() / bmp.width, dst.height() / bmp.height)
        val sw = (dst.width() / ratio).coerceAtLeast(1f)
        val sh = (dst.height() / ratio).coerceAtLeast(1f)
        val src = Rect(
            ((bmp.width - sw) / 2f).toInt(), ((bmp.height - sh) / 2f).toInt(),
            ((bmp.width + sw) / 2f).toInt(), ((bmp.height + sh) / 2f).toInt())
        withClipRound(rounded, dst) { c.drawBitmap(bmp, src, dst, fill(1f, Color.WHITE)) }
    }

    private inline fun withClipRound(rounded: Float, dst: RectF, block: () -> Unit) {
        val c = canvas ?: return
        if (rounded <= 0f) {
            block()
            return
        }
        val path = Path()
        path.addRoundRect(dst, rounded * s, rounded * s, Path.Direction.CW)
        val save = c.save()
        c.clipPath(path)
        block()
        c.restoreToCount(save)
    }

    // ---- 路径(图标用) ----
    /** 多边形填充。pts 是 [x, y, x, y, ...] 虚拟像素序列。 */
    fun poly(pts: FloatArray, color: Int) {
        val c = canvas ?: return
        if (pts.size < 6) return
        val path = Path()
        path.moveTo(pts[0] * s, pts[1] * s)
        var i = 2
        while (i + 1 < pts.size) {
            path.lineTo(pts[i] * s, pts[i + 1] * s)
            i += 2
        }
        path.close()
        c.drawPath(path, fill(1f, color))
    }

    /** 折线(不闭合),用于心形轮廓、齿轮短齿这些。 */
    fun polyline(pts: FloatArray, color: Int, width: Float, close: Boolean = false) {
        val c = canvas ?: return
        if (pts.size < 4) return
        val path = Path()
        path.moveTo(pts[0] * s, pts[1] * s)
        var i = 2
        while (i + 1 < pts.size) {
            path.lineTo(pts[i] * s, pts[i + 1] * s)
            i += 2
        }
        if (close) path.close()
        c.drawPath(path, paint(1f, color, false, (width * s).coerceAtLeast(1f)))
    }

    /** 圆角矩形描边/填充(图标里大量用到)。 */
    fun roundRect(l: Float, t: Float, r: Float, b: Float, radius: Float, color: Int,
                  strokeW: Float = 0f) {
        if (strokeW > 0f) rectR(l, t, r, b, radius, outline = color, width = strokeW)
        else rectR(l, t, r, b, radius, fillColor = color)
    }

    /** 椭圆描边。 */
    fun ellipse(l: Float, t: Float, r: Float, b: Float, color: Int, strokeW: Float = 0f) {
        val c = canvas ?: return
        val rf = RectF(l * s, t * s, r * s, b * s)
        if (strokeW > 0f) c.drawOval(rf, paint(1f, color, false, (strokeW * s).coerceAtLeast(1f)))
        else c.drawOval(rf, fill(1f, color))
    }

    /** 圆弧:from/sweep 用角度(与 PIL 的 0=3 点钟、顺时针一致)。 */
    fun arc(l: Float, t: Float, r: Float, b: Float, from: Float, sweep: Float,
            color: Int, width: Float) {
        val c = canvas ?: return
        val p = paint(1f, color, false, (width * s).coerceAtLeast(1f))
        c.drawArc(RectF(l * s, t * s, r * s, b * s), from, sweep, false, p)
    }

    /** 单字(图标里的 "i"、"A" 用)。 */
    fun glyph(cx: Float, cy: Float, ch: String, size: Float, color: Int) {
        textCentered(cx, cy, ch, size, color)
    }

    /** 画一个控制图标。kind 见 Icons.kt。 */
    fun icon(cx: Float, cy: Float, kind: String, color: Int, r: Float = 16f) {
        Icons.draw(this, cx, cy, kind, color, r)
    }

    // ---- 触摸 ----
    /**
     * 登记热区。
     *
     * ⚠ onTap 必须放最后一个参数:写 hit(..., "nav1") { 动作 } 时,尾随 lambda
     *   永远绑给最后一个参数。之前 onTap 在前、onLong 在后,导航栏的切页动作
     *   全绑到长按上了 —— 真机上表现为"底部导航点不动"。
     */
    fun hit(l: Float, t: Float, r: Float, b: Float, tag: String,
            onLong: (() -> Unit)? = null,
            onTap: (() -> Unit)? = null) {
        hits.add(Hit(l, t, r, b, tag, onTap, onLong))
    }

    /** 命中测试:触摸点(像素)→ 最上层登记的区域。后登记的优先(画在上层)。 */
    fun hitTest(px: Float, py: Float): Hit? {
        val vx = px / s
        val vy = py / s
        for (i in hits.indices.reversed()) {
            val h = hits[i]
            if (vx >= h.l && vx <= h.r && vy >= h.t && vy <= h.b) return h
        }
        return null
    }

    // ---- 调色快捷 ----
    fun tint(color: Int, alpha: Float): Int = pal.tint(color, alpha)

    val bg: Int get() = pal.bg
    val panel: Int get() = pal.panel
    val panelD: Int get() = pal.panelD
    val fg: Int get() = pal.fg
    val textSub: Int get() = pal.textSub
    val accent: Int get() = pal.accent
    val highlight: Int get() = pal.highlight
    val heart: Int get() = pal.heart
    val barBg: Int get() = pal.barBg
}
