package com.mumu.video.ui

import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * 控制图标:h700/ui/graphic.py 里 ctrl_icon() 的逐条移植。
 *
 * 全部用矢量基本图形拼,不用字库图标 —— 掌机那套字体不一定带符号,
 * 而且母体就是这么画的,照搬才能长得一样。坐标一律虚拟像素。
 */
object Icons {

    /** Material Icons 原始轮廓(24×24 视口),直线段,直接多边形填充。 */
    private val MODE_PATHS: Map<String, Array<FloatArray>> = mapOf(
        "shuffle" to arrayOf(
            floatArrayOf(10.59f, 9.17f, 5.41f, 4.0f, 4.0f, 5.41f, 9.17f, 10.58f, 10.59f, 9.17f),
            floatArrayOf(14.5f, 4.0f, 16.54f, 6.04f, 4.0f, 18.59f, 5.41f, 20.0f, 17.96f, 7.46f,
                20.0f, 9.5f, 20.0f, 4.0f),
            floatArrayOf(14.83f, 13.41f, 13.42f, 14.82f, 16.55f, 17.95f, 14.5f, 20.0f,
                20.0f, 20.0f, 20.0f, 14.5f, 17.96f, 16.54f),
        ),
        "repeat" to arrayOf(
            floatArrayOf(7f, 7f, 17f, 7f, 17f, 10f, 21f, 6f, 17f, 2f, 17f, 5f, 5f, 5f,
                5f, 11f, 7f, 11f),
            floatArrayOf(17f, 17f, 7f, 17f, 7f, 14f, 3f, 18f, 7f, 22f, 7f, 19f, 19f, 19f,
                19f, 13f, 17f, 13f),
        ),
        "repeat_one" to arrayOf(
            floatArrayOf(7f, 7f, 17f, 7f, 17f, 10f, 21f, 6f, 17f, 2f, 17f, 5f, 5f, 5f,
                5f, 11f, 7f, 11f),
            floatArrayOf(17f, 17f, 7f, 17f, 7f, 14f, 3f, 18f, 7f, 22f, 7f, 19f, 19f, 19f,
                19f, 13f, 17f, 13f),
            floatArrayOf(13f, 15f, 13f, 9f, 12f, 9f, 10f, 10f, 10f, 11f, 11.5f, 11f,
                11.5f, 15f),
        ),
    )

    fun draw(k: Skin, cx: Float, cy: Float, kind: String, color: Int, r: Float) {
        when (kind) {
            "play" -> k.poly(floatArrayOf(
                cx - r * 0.6f, cy - r, cx - r * 0.6f, cy + r, cx + r, cy), color)

            "pause" -> {
                val w = r * 0.34f
                k.rect(cx - r * 0.7f, cy - r, cx - r * 0.7f + w, cy + r, color)
                k.rect(cx + r * 0.7f - w, cy - r, cx + r * 0.7f, cy + r, color)
            }

            "prev" -> {
                val bw = max(2f, r * 0.20f)
                k.rect(cx - r * 0.92f, cy - r * 0.82f, cx - r * 0.92f + bw, cy + r * 0.82f, color)
                k.poly(floatArrayOf(cx + r * 0.80f, cy - r * 0.78f, cx + r * 0.80f, cy + r * 0.78f,
                    cx - r * 0.52f, cy), color)
            }

            "next" -> {
                val bw = max(2f, r * 0.20f)
                k.rect(cx + r * 0.92f - bw, cy - r * 0.82f, cx + r * 0.92f, cy + r * 0.82f, color)
                k.poly(floatArrayOf(cx - r * 0.80f, cy - r * 0.78f, cx - r * 0.80f, cy + r * 0.78f,
                    cx + r * 0.52f, cy), color)
            }

            "fullscreen" -> {
                val lw = max(2f, r * 0.16f)
                val q = r * 0.85f
                for (sx in floatArrayOf(-1f, 1f)) for (sy in floatArrayOf(-1f, 1f)) {
                    k.line(cx + sx * q, cy + sy * q, cx + sx * q, cy + sy * q * 0.45f, color, lw)
                    k.line(cx + sx * q, cy + sy * q, cx + sx * q * 0.45f, cy + sy * q, color, lw)
                }
            }

            // 旋转屏幕:中心一部竖屏"手机" + 外圈一段开口环,环末端一个沿切线的
            // 实心箭头(表示转动)。之前小框贴环形、箭头顶格,看起来脏 —— 重新配比例。
            "rotate" -> {
                val lw = max(2f, r * 0.15f)
                // 手机本体(竖屏圆角矩形),明显收在环内不与弧相撞
                val pw = r * 0.28f
                val ph = r * 0.44f
                k.roundRect(cx - pw, cy - ph, cx + pw, cy + ph, r * 0.10f, color, lw * 0.82f)
                // 开口环:留右上一个缺口给箭头
                val rr = r * 0.94f
                val from = 120f
                val sweep = 230f
                k.arc(cx - rr, cy - rr, cx + rr, cy + rr, from, sweep, color, lw)
                // 环末端的切向箭头(PIL/安卓角度:0=3 点钟,随 sweep 增大顺时针)
                val a = Math.toRadians((from + sweep).toDouble())
                val ca = cos(a).toFloat(); val sa = sin(a).toFloat()
                val px = cx + rr * ca; val py = cy + rr * sa
                // 前进方向(切线)= (-sin, cos);法线 = (cos, sin)
                val hx = -sa; val hy = ca
                val head = r * 0.42f
                val half = r * 0.26f
                val tipX = px + hx * head; val tipY = py + hy * head
                val b1x = px - hx * head * 0.25f + ca * half
                val b1y = py - hy * head * 0.25f + sa * half
                val b2x = px - hx * head * 0.25f - ca * half
                val b2y = py - hy * head * 0.25f - sa * half
                k.poly(floatArrayOf(tipX, tipY, b1x, b1y, b2x, b2y), color)
            }

            "heart", "heart_outline" -> {
                if (kind == "heart") {
                    k.poly(heartPts(cx, cy, r), color)
                } else {
                    val lw = max(2f, r * 0.26f)
                    k.polyline(heartPts(cx, cy, max(2f, r - lw * 0.45f)), color, lw, close = true)
                }
            }

            "folder" -> {
                k.roundRect(cx - r, cy - r * 0.6f, cx + r, cy + r * 0.75f, r * 0.22f, color)
                k.roundRect(cx - r, cy - r * 0.9f, cx - r * 0.15f, cy - r * 0.35f,
                            r * 0.2f, color)
            }

            "folder_video" -> {
                k.roundRect(cx - r, cy - r * 0.6f, cx + r, cy + r * 0.75f, r * 0.22f, color)
                k.roundRect(cx - r, cy - r * 0.9f, cx - r * 0.15f, cy - r * 0.35f,
                            r * 0.2f, color)
                val q = r * 0.34f
                k.poly(floatArrayOf(cx - q * 0.7f, cy - q, cx - q * 0.7f, cy + q, cx + q, cy),
                       k.bg)
            }

            "chevron" -> {
                val lw = max(2f, r * 0.18f)
                k.line(cx - r * 0.4f, cy - r * 0.8f, cx + r * 0.5f, cy, color, lw)
                k.line(cx + r * 0.5f, cy, cx - r * 0.4f, cy + r * 0.8f, color, lw)
            }

            "back" -> {
                val lw = max(2f, r * 0.18f)
                k.line(cx + r * 0.4f, cy - r * 0.8f, cx - r * 0.5f, cy, color, lw)
                k.line(cx - r * 0.5f, cy, cx + r * 0.4f, cy + r * 0.8f, color, lw)
            }

            "refresh" -> {
                val lw = max(2f, r * 0.17f)
                k.arc(cx - r * 0.8f, cy - r * 0.8f, cx + r * 0.8f, cy + r * 0.8f,
                      40f, 260f, color, lw)
                k.poly(floatArrayOf(cx + r * 0.9f, cy - r * 0.15f, cx + r * 0.25f, cy - r * 0.3f,
                    cx + r * 0.7f, cy + r * 0.45f), color)
            }

            "power" -> {
                // 电源符号:顶部开口的圆环 + 竖线(设置最外层“退出程序”用)
                val lw = max(2f, r * 0.16f)
                k.arc(cx - r * 0.85f, cy - r * 0.85f, cx + r * 0.85f, cy + r * 0.85f,
                      300f, 300f, color, lw)
                k.line(cx, cy - r * 0.95f, cx, cy - r * 0.05f, color, lw)
            }

            "sliders" -> {
                // 设置:粗圆环 + 8 根径向短齿,中心天然透明
                val lw = max(2f, r * 0.30f)
                val rr = r * 0.58f
                k.ellipse(cx - rr, cy - rr, cx + rr, cy + rr, color, lw)
                for (i in 0 until 8) {
                    val ang = Math.PI * i / 4.0 + Math.PI / 8
                    val c0 = cos(ang).toFloat()
                    val s0 = sin(ang).toFloat()
                    k.line(cx + c0 * (rr + lw * 0.15f), cy + s0 * (rr + lw * 0.15f),
                           cx + c0 * (r * 0.98f), cy + s0 * (r * 0.98f), color, lw)
                }
            }

            "palette" -> {
                val lw = max(2f, r * 0.14f)
                k.ellipse(cx - r * 0.9f, cy - r * 0.9f, cx + r * 0.9f, cy + r * 0.9f, color, lw)
                k.ellipse(cx - r * 0.45f, cy - r * 0.35f, cx - r * 0.05f, cy + 0.05f * r, color)
                k.ellipse(cx + r * 0.1f, cy - r * 0.55f, cx + r * 0.5f, cy - r * 0.15f, color)
                k.ellipse(cx + r * 0.25f, cy + r * 0.1f, cx + r * 0.65f, cy + r * 0.5f, color)
            }

            "info" -> {
                val lw = max(2f, r * 0.15f)
                k.ellipse(cx - r * 0.85f, cy - r * 0.85f, cx + r * 0.85f, cy + r * 0.85f,
                          color, lw)
                k.glyph(cx, cy + r * 0.18f, "i", r * 1.25f, color)
            }

            "volume", "audio" -> {
                val lw = max(2f, r * 0.14f)
                k.poly(floatArrayOf(
                    cx - r * 0.85f, cy - r * 0.3f, cx - r * 0.4f, cy - r * 0.3f,
                    cx + r * 0.05f, cy - r * 0.8f, cx + r * 0.05f, cy + r * 0.8f,
                    cx - r * 0.4f, cy + r * 0.3f, cx - r * 0.85f, cy + r * 0.3f), color)
                k.arc(cx - r * 0.1f, cy - r * 0.6f, cx + r * 0.9f, cy + r * 0.6f,
                      -50f, 100f, color, lw)
                k.arc(cx - r * 0.4f, cy - r * 0.95f, cx + r * 1.15f, cy + r * 0.95f,
                      -50f, 100f, color, lw)
            }

            "forward" -> {
                k.poly(floatArrayOf(cx - r * 0.9f, cy - r * 0.6f, cx - r * 0.05f, cy,
                    cx - r * 0.9f, cy + r * 0.6f), color)
                k.poly(floatArrayOf(cx + r * 0.05f, cy - r * 0.6f, cx + r * 0.9f, cy,
                    cx + r * 0.05f, cy + r * 0.6f), color)
            }

            "back2" -> {
                k.poly(floatArrayOf(cx + r * 0.9f, cy - r * 0.6f, cx + r * 0.05f, cy,
                    cx + r * 0.9f, cy + r * 0.6f), color)
                k.poly(floatArrayOf(cx - r * 0.05f, cy - r * 0.6f, cx - r * 0.9f, cy,
                    cx - r * 0.05f, cy + r * 0.6f), color)
            }

            "film" -> {
                val lw = max(1f, r * 0.13f)
                k.roundRect(cx - r * 0.95f, cy - r * 0.70f, cx + r * 0.95f, cy + r * 0.70f,
                            r * 0.18f, color, lw)
                val sq = max(1f, r * 0.11f)
                for (i in floatArrayOf(-1f, 0f, 1f)) {
                    val px0 = cx + i * r * 0.56f
                    k.rect(px0 - sq, cy - r * 0.66f, px0 + sq, cy - r * 0.66f + sq * 1.7f, color)
                    k.rect(px0 - sq, cy + r * 0.66f - sq * 1.7f, px0 + sq, cy + r * 0.66f, color)
                }
                val q = r * 0.34f
                k.poly(floatArrayOf(cx - q * 0.55f, cy - q, cx - q * 0.55f, cy + q,
                    cx + q * 0.95f, cy), color)
            }

            "subtitle" -> {
                val lw = max(1f, r * 0.13f)
                k.roundRect(cx - r * 0.92f, cy - r * 0.68f, cx + r * 0.92f, cy + r * 0.68f,
                            r * 0.20f, color, lw)
                k.line(cx - r * 0.62f, cy + r * 0.10f, cx + r * 0.10f, cy + r * 0.10f, color, lw)
                k.line(cx - r * 0.62f, cy + r * 0.40f, cx + r * 0.62f, cy + r * 0.40f, color, lw)
            }

            "aspect" -> {
                val lw = max(1f, r * 0.13f)
                k.roundRect(cx - r * 0.92f, cy - r * 0.62f, cx + r * 0.52f, cy + r * 0.62f,
                            r * 0.14f, color, lw)
                k.roundRect(cx - r * 0.52f, cy - r * 0.62f, cx + r * 0.92f, cy + r * 0.62f,
                            r * 0.14f, color, lw)
            }

            "speed" -> {
                val lw = max(1f, r * 0.14f)
                k.arc(cx - r * 0.85f, cy - r * 0.85f, cx + r * 0.85f, cy + r * 0.85f,
                      200f, 140f, color, lw)
                k.line(cx, cy, cx + r * 0.52f, cy - r * 0.42f, color, lw)
                k.ellipse(cx - r * 0.14f, cy - r * 0.14f, cx + r * 0.14f, cy + r * 0.14f, color)
                k.line(cx - r * 0.85f, cy + r * 0.62f, cx + r * 0.85f, cy + r * 0.62f, color, lw)
            }

            "recent", "timer" -> {
                // 最近播放:正圆表盘 + 指针 + 顶部一段回旋箭头
                val lw = max(1f, r * 0.15f)
                val rr = r * 0.72f
                k.ellipse(cx - rr, cy - rr, cx + rr, cy + rr, color, lw)
                k.line(cx, cy, cx, cy - rr * 0.60f, color, lw)
                k.line(cx, cy, cx + rr * 0.46f, cy + rr * 0.10f, color, lw)
                val ar = rr + r * 0.28f
                k.arc(cx - ar, cy - ar, cx + ar, cy + ar, 250f, 100f, color, lw)
                val rad = Math.toRadians(250.0)
                val ex = cx + ar * cos(rad).toFloat()
                val ey = cy + ar * sin(rad).toFloat()
                val q = r * 0.34f
                k.poly(floatArrayOf(ex - q * 0.95f, ey + q * 0.10f,
                    ex + q * 0.20f, ey - q * 0.85f,
                    ex + q * 0.45f, ey + q * 0.80f), color)
            }

            "list", "queue" -> {
                val lw = max(1f, r * 0.14f)
                val sq = r * 0.22f
                for (yy in floatArrayOf(-0.58f, 0f, 0.58f)) {
                    k.rect(cx - r * 0.88f, cy + r * yy - sq / 2f,
                           cx - r * 0.88f + sq, cy + r * yy + sq / 2f, color)
                    k.line(cx - r * 0.52f, cy + r * yy, cx + r * 0.88f, cy + r * yy, color, lw)
                }
            }

            "grid" -> {
                val g = r * 0.14f
                val sz = r * 0.64f
                val lw = max(1f, r * 0.13f)
                for (ax in floatArrayOf(-1f, 1f)) for (ay in floatArrayOf(-1f, 1f)) {
                    val x0 = cx + (if (ax > 0) g else -g - sz)
                    val y0 = cy + (if (ay > 0) g else -g - sz)
                    k.roundRect(x0, y0, x0 + sz, y0 + sz, sz * 0.22f, color, lw)
                }
            }

            "order" -> {
                val lw = max(1f, r * 0.14f)
                val ys = floatArrayOf(-0.6f, 0.05f, 0.7f)
                for (y in ys) k.line(cx - r, cy + r * y, cx + r * 0.3f, cy + r * y, color, lw)
                k.poly(floatArrayOf(cx + r * 0.3f, cy + r * (ys[0] - 0.3f),
                    cx + r, cy + r * ys[0],
                    cx + r * 0.3f, cy + r * (ys[0] + 0.3f)), color)
            }

            "repeat", "repeat_one", "shuffle" -> {
                val polys = MODE_PATHS[kind]
                if (polys != null) {
                    val sc = (2 * r) / 24.0f
                    polys.forEach { pts ->
                        val out = FloatArray(pts.size)
                        for (i in pts.indices step 2) {
                            out[i] = cx + (pts[i] - 12f) * sc
                            out[i + 1] = cy + (pts[i + 1] - 12f) * sc
                        }
                        k.poly(out, color)
                    }
                }
            }

            "library" -> {
                val lw = max(1f, r * 0.15f)
                k.roundRect(cx - r * 0.92f, cy - r * 0.82f, cx + r * 0.92f, cy + r * 0.82f,
                            r * 0.28f, color, lw)
                val sx = cx + r * 0.30f
                k.line(sx, cy - r * 0.42f, sx, cy + r * 0.24f, color, lw)
                k.ellipse(sx - r * 0.46f, cy + r * 0.10f, sx - r * 0.02f, cy + r * 0.50f, color)
                k.line(sx, cy - r * 0.42f, sx + r * 0.28f, cy - r * 0.56f, color, lw)
            }

            else -> {
                // 未知图标画个圆环占位,界面不至于什么都不显示
                k.circle(cx, cy, r * 0.8f, outline = color, width = max(1f, r * 0.15f))
            }
        }
    }

    /** 参数化心形(单一多边形,中间不会留洞)。屏幕 y 轴朝下,所以取负。 */
    private fun heartPts(cx: Float, cy: Float, r: Float, n: Int = 72): FloatArray {
        val xs = FloatArray(n)
        val ys = FloatArray(n)
        for (i in 0 until n) {
            val t = 2 * Math.PI * i / n
            xs[i] = (16 * Math.pow(sin(t), 3.0)).toFloat()
            ys[i] = (13 * cos(t) - 5 * cos(2 * t) - 2 * cos(3 * t) - cos(4 * t)).toFloat()
        }
        val minX = xs.minOrNull() ?: 0f
        val maxX = xs.maxOrNull() ?: 0f
        val minY = ys.minOrNull() ?: 0f
        val maxY = ys.maxOrNull() ?: 0f
        val ox = (minX + maxX) / 2f
        val oy = (minY + maxY) / 2f
        val sc = (2f * r) / max(maxX - minX, maxY - minY)
        val out = FloatArray(n * 2)
        for (i in 0 until n) {
            out[i * 2] = cx + (xs[i] - ox) * sc
            out[i * 2 + 1] = cy - (ys[i] - oy) * sc
        }
        return out
    }

    /** 页面导航那三个图标(视频库/播放/设置),与母体 PAGE_ICONS 同序。 */
    val PAGE_ICONS = listOf("film", "play", "sliders")
}
