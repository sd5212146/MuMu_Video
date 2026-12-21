package com.mumu.video.ui

import android.graphics.Color
import com.mumu.video.AppState
import com.mumu.video.PAGE_LABELS_COUNT
import com.mumu.video.core.I18n
import com.mumu.video.core.fmtTime
import kotlin.math.roundToInt

/**
 * 公共外壳:状态栏 / 顶栏 / 底部导航 / 提示条 / Toast / 分页点。
 * 逐条对应 h700/ui/app.py 的 _render_status_bar / _topbar / _render_nav /
 * _hint_bar / _render_toast / _page_mark。
 */

fun Skin.hintOff(): Float = Metrics.HINT_H
fun Skin.chromeTop(): Float = hintOff() + Metrics.TOPBAR_H

/** 顶部状态栏:左时间,右网络柱 + 电量 + 电池框。 */
fun Skin.statusBar(app: AppState) {
    val col = pal.tint(pal.fg, 0.75f)
    val cy = Metrics.HINT_H / 2f + 1f
    val t = java.text.SimpleDateFormat("HH:mm", java.util.Locale.US)
        .format(java.util.Date())
    text(14f, cy, t, 18f, col, "lm")
    var rx = (vw - 14).toFloat()
    val pct = app.battery
    val bw = 28f
    val bh = 15f
    val bx = rx - bw
    val by = cy - bh / 2f
    rectR(bx, by, bx + bw, by + bh, 3f, outline = col, width = 2f)
    rect(bx + bw + 2f, cy - 3f, bx + bw + 5f, cy + 3f, col)
    if (pct >= 0) {
        val innerW = bw - 6f
        val fillW = maxOf(2f, innerW * pct / 100f)
        val fillCol = when {
            app.charging -> pal.accent
            pct <= 15 -> Color.parseColor("#e57373")
            else -> col
        }
        rect(bx + 3f, by + 3f, bx + 3f + fillW, by + bh - 3f, fillCol)
        if (app.charging) {
            // 充电必须有形状区别:只改填充色在多数主题下看不出来
            val mx = bx + bw / 2f
            val bolt = floatArrayOf(
                mx + 3f, cy - 6f, mx - 2f, cy + 1f, mx, cy + 1f,
                mx - 3f, cy + 6f, mx + 2f, cy - 1f, mx, cy - 1f)
            for (i in 0 until 5) {
                line(bolt[i * 2], bolt[i * 2 + 1], bolt[i * 2 + 2], bolt[i * 2 + 3],
                     Color.WHITE, 2f)
            }
        }
        val lbl = "$pct%"
        val lw = measure(lbl, 17f)
        text(bx - 7f, cy, lbl, 17f, col, "rm")
        rx = bx - 7f - lw - 12f
    } else {
        rx = bx - 12f
    }
    // 信号柱:安卓端没有"几格信号"的公开接口,这里表达"有没有网"
    val n = 5
    val barW = 4f
    val gap = 3f
    val step = barW + gap
    val totalW = n * step - gap
    val left = rx - totalW
    val maxH = bh + 3f
    val base = by + bh
    for (i in 0 until n) {
        val hh = maxOf(3f, (maxH * (i + 1) / n.toFloat()).roundToInt().toFloat())
        val c = if (app.netOn) col else pal.tint(pal.fg, 0.22f)
        rect(left + i * step, base - hh, left + i * step + barW, base, c)
    }
}

/** 顶栏:标题 + 右侧文字/图标 + 返回箭头。返回箭头是可点区域。 */
fun Skin.topbar(title: String, right: String = "", back: Boolean = false,
                icons: List<String> = emptyList(), onBack: (() -> Unit)? = null,
                center: String = "") {
    val y = hintOff() + Metrics.TOPBAR_H / 2f + 2f
    var x = 14f
    if (back) {
        icon(x + 8f, y, "back", pal.highlight, 11f)
        hit(x - 6f, y - 20f, x + 30f, y + 20f, "back", onTap = onBack)
        x += 28f
    }
    text(x, y, clip(I18n.tr(title), 24f, (vw - x - 150).toFloat()), 24f, pal.fg, "lm")
    var rx = (vw - 14).toFloat()
    icons.forEach { kind ->
        icon(rx - 10f, y, kind, pal.textSub, 10f)
        hit(rx - 26f, y - 20f, rx + 6f, y + 20f, "icon:$kind") { }
        rx -= 34f
    }
    if (right.isNotEmpty()) text(rx, y, I18n.tr(right), 17f, pal.textSub, "rm")
    // 顶部中间那行(如"获取缩略图 X/Y"):字体与右侧 right 相同(17 / textSub)
    if (center.isNotEmpty()) textCentered(vw / 2f, y, center, 17f, pal.textSub)
    line(0f, hintOff() + Metrics.TOPBAR_H + 2f, vw.toFloat(),
         hintOff() + Metrics.TOPBAR_H + 2f, pal.tint(pal.fg, 0.10f), 1f)
}

/** 底部三页导航。点击直接切页(触摸端最直觉的路径)。 */
fun Skin.navBar(app: AppState) {
    val top = (vh - Metrics.NAV_H)
    rect(0f, top, vw.toFloat(), vh.toFloat(), pal.bg)
    line(0f, top, vw.toFloat(), top, pal.tint(pal.fg, 0.10f), 1f)
    val step = vw.toFloat() / PAGE_LABELS_COUNT
    val labels = listOf("视频库", "播放", "设置")
    for (i in 0 until PAGE_LABELS_COUNT) {
        val cx = (step * (i + 0.5f))
        val cy = top + Metrics.NAV_H / 2f
        val sel = i == app.page
        val label = I18n.tr(labels[i])
        val ir = 11f
        val gap = 11f
        val tw = measure(label, 16f)
        val gw = ir * 2f + gap + tw
        val x0 = cx - gw / 2f
        val pad = 16f
        if (sel) {
            val pw = gw + pad * 2f
            val ph = 20f
            rectR(cx - pw / 2f, cy - ph, cx + pw / 2f, cy + ph, ph,
                  pal.tint(pal.highlight, 0.12f))
        }
        val col = if (sel) pal.highlight else pal.tint(pal.fg, 0.55f)
        icon(x0 + ir, cy, Icons.PAGE_ICONS[i], col, ir)
        text(x0 + ir * 2f + gap, cy, label, 16f, col, "lm")
        hit(cx - step / 2f, top, cx + step / 2f, vh.toFloat(), "nav$i") { app.goPage(i) }
    }
}

/** 按键/手势提示条:key 是键帽文字,label 是动作。 */
fun Skin.helpBar(items: List<Pair<String, String>>, y: Float) {
    var x = 10f
    for ((btn, label) in items) {
        val bw = maxOf(24f, measure(btn, 15f) + 12f)
        rectR(x, y - 11f, x + bw, y + 11f, 5f, pal.panelD)
        textCentered(x + bw / 2f, y, btn, 15f, pal.highlight)
        val lw = measure(label, 15f) + 10f
        text(x + bw + 4f, y, label, 15f, pal.textSub, "lm")
        x += bw + lw + 14f
    }
}

/**
 * 顶部那一行:优先提示,否则状态栏。
 * 提示内容分两套 —— 接了手柄给按键,纯触摸给手势。
 */
fun Skin.topStrip(app: AppState) {
    if (app.panel != null) {
        return
    }
    if (app.bool(app.settings["hints"], false)) {
        hintBar(app)
        return
    }
    statusBar(app)
}

fun Skin.hintBar(app: AppState) {
    val gp = app.gamepad
    val items: List<Pair<String, String>> = when {
        app.page == 1 && app.fullscreen && !app.playing -> listOf(
            "←→" to "选择", "↑" to "进度条", "A" to "执行", "B" to "回小窗")
        app.page == 1 && app.fullscreen -> if (gp) listOf(
            "A" to "暂停", "Y" to "控件", "←→" to "±10s", "↑↓" to "亮度",
            "L2/R2" to if (app.bool(app.settings["trig_double"], true)) "双击切集" else "切集",
            "B" to "出小窗")
        else listOf("点按" to "控件", "左右滑" to "快进退", "竖滑" to "亮度/音量")
        app.page == 1 -> if (gp) listOf(
            "←→↑↓" to "选元素", "A" to "执行", "Y" to "暂停",
            "L1/R1" to "切页", "B" to "回视频库")
        else listOf("点画面" to "全屏", "点列表" to "换集", "左右滑" to "切页")
        app.page == 0 && app.level == 0 -> if (gp) listOf(
            "↑↓" to "选择", "A" to "进入", "L1/R1" to "切页", "B×2" to "退出")
        else listOf("点按" to "进入", "左右滑" to "翻页", "长按" to "收藏")
        app.page == 0 -> if (gp) listOf(
            "↑↓" to "选择", "A" to "播放", "B" to "返回", "X" to "收藏", "Y" to "视图")
        else listOf("点按" to "播放", "左右滑" to "翻页", "长按" to "收藏", "返回键" to "回上层")
        // 设置页三层各有一套提示(母体 _hint_bar 同规则)
        app.setLevel == 0 -> if (gp) listOf(
            "↑↓" to "选分组", "A" to "进入", "L1/R1" to "切页", "B" to "退出设置")
        else listOf("点按" to "进入", "左右滑" to "翻页", "返回键" to "退出设置")
        app.setLevel == 1 -> if (gp) listOf(
            "↑↓" to "选项", "A" to "修改", "←→" to "翻页", "B" to "回分组")
        else listOf("点按" to "修改", "左右滑" to "翻页", "返回键" to "回分组")
        else -> if (gp) listOf("↑↓" to "选项", "A" to "确定", "B" to "返回")
        else listOf("点按" to "确定", "返回键" to "返回")
    }
    var shown = items.map { it.first to I18n.tr(it.second) }
    // 装不下就丢尾巴(母体同规则),但别丢到三条以下
    while (shown.size > 3 && hintWidth(shown) > vw - 20f) {
        shown = shown.dropLast(1)
    }
    helpBar(shown, 17f)
}

private fun Skin.hintWidth(items: List<Pair<String, String>>): Float {
    var t = 0f
    for ((btn, label) in items) {
        t += maxOf(24f, measure(btn, 15f) + 12f) + measure(label, 15f) + 24f
    }
    return t
}

/** 居中置顶的临时提示。 */
fun Skin.toast(app: AppState) {
    if (app.toastMsg.isEmpty() || app.now() >= app.toastUntil) return
    val tw = measure(app.toastMsg, 18f) + 48f
    val x0 = maxOf(6f, ((vw - tw) / 2f))
    val y0 = 6f
    val y1 = 42f
    overlayR(x0, y0, x0 + tw, y1, 18f, Color.parseColor("#0e1016"), 0.62f)
    rectR(x0, y0, x0 + tw, y1, 18f, outline = pal.tint(pal.highlight, 0.55f), width = 2f)
    textCentered(x0 + tw / 2f, y0 + 18f, app.toastMsg, 18f, Color.WHITE)
}

/** 右侧分页圆点。 */
fun Skin.pageMark(n: Int, page: Int, top: Float, h: Float, per: Int) {
    val pages = maxOf(1, (n + per - 1) / per)
    if (pages <= 1) return
    val x = (vw - 8).toFloat()
    val dot = 5f
    val total = pages * (dot + 4f) - 4f
    val y0 = top + maxOf(0f, (h - top - total) / 2f)
    for (i in 0 until pages) {
        val c = if (i == page) pal.accent else pal.tint(pal.fg, 0.22f)
        circle(x, y0 + i * (dot + 4f), dot / 2f + 1f, c)
    }
}

/**
 * 右侧细滚动条(取代旧分页圆点)。内容不满一屏时不画。
 * top/bottom 为可视区上下沿(虚拟像素)。
 */
fun Skin.scrollbar(app: AppState, n: Int, step: Float, top: Float, bottom: Float, cols: Int = 1) {
    val units = if (cols > 1) (n + cols - 1) / cols else n
    val contentH = units * step
    val vp = bottom - top
    if (n <= 0 || contentH <= vp) return
    val x = (vw - 6).toFloat()
    val w = 3f
    val thumbH = maxOf(22f, vp * (vp / contentH))
    val maxScroll = contentH - vp
    val frac = (app.scrollPx / maxScroll).coerceIn(0f, 1f)
    val ty = top + (vp - thumbH) * frac
    rectR(x, top, x + w, bottom, 1.5f, tint(pal.fg, 0.06f))
    rectR(x, ty, x + w, ty + thumbH, 1.5f, tint(pal.fg, 0.42f))
}

fun Skin.emptyHint(top: Float, bottom: Float, msg: String? = null) {
    val cy = (top + bottom) / 2f
    icon(vw / 2f, cy - 34f, "film", pal.tint(pal.fg, 0.25f), 26f)
    textCentered(vw / 2f, cy + 8f,
                 msg ?: I18n.tr("把视频放进卡上的 Video 目录后重新扫描"),
                 18f, pal.textSub, (vw - 60).toFloat())
}

/** 进度条(通用款)。 */
fun Skin.progressBar(x0: Float, y: Float, x1: Float, ratio: Float, h: Float = 6f) {
    val r = ratio.coerceIn(0f, 1f)
    rectR(x0, y, x1, y + h, h / 2f, pal.barBg)
    val px = x0 + (x1 - x0) * r
    if (px > x0 + h) rectR(x0, y, px, y + h, h / 2f, pal.accent)
    circle(px, y + h / 2f, h / 2f + 2f, pal.fg)
}

/** 时间文本复用一下,免得页面里到处 import。 */
fun timeText(sec: Double): String = fmtTime(sec)
