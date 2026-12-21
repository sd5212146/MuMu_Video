package com.mumu.video.ui

import android.graphics.Color
import com.mumu.video.AppState
import com.mumu.video.LEVEL_ROOT
import com.mumu.video.core.Group
import com.mumu.video.core.I18n
import com.mumu.video.core.Log
import com.mumu.video.core.Video
import com.mumu.video.core.VideoLibrary

/**
 * 视频库页:分组首页 + 目录内列表/宫格。
 * 布局逐条照搬 h700/ui/app.py 的 _render_lib_root / _render_lib_folder。
 */
fun AppState.renderLibrary(s: Skin) {
    if (level == LEVEL_ROOT) s.renderLibRoot(this) else s.renderLibFolder(this)
    // 母体是在 _render_nav() 末尾顺手画顶部条的;这里分开写,漏一句就是
    // 库页既没导航栏也没状态栏(真机截图发现)
    s.navBar(this)
    s.topStrip(this)
}

private fun Skin.renderLibRoot(app: AppState) {
    val groups = app.groups()
    val n = app.library.count()
    val right = if (n > 0) I18n.tr("共 %d 个视频", n) else ""
    // 获取缩略图进度:只在视频库最外层顶部中间显示(字体同右侧那个),
    // X=全库已有缩略图数 / Y=全库视频数;进入最外层也把全库缺图的排进后台。
    var center = ""
    if (n > 0 && app.bool(app.settings["thumb"], true)) {
        var have = 0
        for (v in app.library.videos) if (app.library.hasThumb(v)) have++
        if (have < n) {
            if (app.library.isWorking()) {
                center = I18n.tr("获取缩略图 %d/%d", have, n)
            } else {
                for (v in app.library.videos) {
                    if (!app.library.hasThumb(v)) app.thumbWanted.add(v.path)
                }
            }
        }
    }
    topbar("视频库", right, icons = if (app.library.scanning) listOf("refresh") else emptyList(),
           center = center)
    // 右上角那块就是"重新扫描"的入口(触摸端没有 L1/R1 那种隐藏组合)
    hit((vw - 200).toFloat(), hintOff(), vw.toFloat(), hintOff() + Metrics.TOPBAR_H, "rescan",
        onTap = { if (!app.library.scanning) app.rescanAsync() })
    val top = app.viewportTop(); val bottom = app.viewportBottom()
    val step = Metrics.GROUP_ROW_H + Metrics.SET_GAP
    app.clampScroll(groups.size, step, 1)
    val (first, last) = app.scrollRange(groups.size, step)
    clip(0f, top, vw.toFloat(), bottom) {
        for (i in first until last) {
            val g = groups[i]
            val y = top + i * step - app.scrollPx
            groupCard(14f, y, (vw - 28).toFloat(), g, i == app.rowSel)
            val ht = maxOf(top, y); val hb = minOf(bottom, y + Metrics.GROUP_ROW_H)
            if (hb > ht) hit(14f, ht, (vw - 14).toFloat(), hb, "g$i",
                onTap = { app.openGroup(g) }, onLong = null)
        }
    }
    if (groups.isEmpty()) emptyHint(top, bottom, I18n.tr("还没扫到视频"))
    scrollbar(app, groups.size, step, top, bottom)
}

private fun Skin.groupCard(x: Float, y: Float, w: Float, g: Group, selected: Boolean) {
    val h = Metrics.GROUP_ROW_H
    val name = I18n.tr(g.name)
    if (selected) {
        rectR(x, y, x + w, y + h, 10f, pal.tint(pal.accent, 0.20f))
        rectR(x, y, x + w, y + h, 10f, outline = pal.accent, width = 2f)
    } else {
        rectR(x, y, x + w, y + h, 10f, pal.panel)
    }
    val cy = y + h / 2f
    icon(x + 26f, cy, g.icon, if (selected) pal.highlight else pal.textSub, 13f)
    text(x + 50f, cy, clip(name, 21f, w - 130f), 21f, pal.fg, "lm")
    if (g.sub.isNotEmpty()) {
        text(x + 50f, cy + 17f, clip(I18n.tr(g.sub), 13f, w - 130f), 13f, pal.textSub, "lm")
    }
    text(x + w - 14f, cy, "${g.n}", 19f, if (selected) pal.fg else pal.textSub, "rm")
}

private fun Skin.renderLibFolder(app: AppState) {
    val rows = app.library.videosOf(app.curGroup)
    topbar(app.groupTitle(), if (rows.isNotEmpty()) I18n.tr("%d 个视频", rows.size) else "",
           back = true, onBack = { app.backToRoot() })
    val top = app.viewportTop(); val bottom = app.viewportBottom()
    if (app.isGrid() && app.bool(app.settings["thumb"], true)) {
        renderLibGrid(app, rows, top, bottom)
        val d = app.gridDims(vw.toFloat())
        scrollbar(app, rows.size, app.gridStep(d), top, bottom, d.cols)
    } else {
        renderLibList(app, rows, top, bottom)
        scrollbar(app, rows.size, Metrics.VIDEO_ROW_H + 4f, top, bottom)
    }
    if (rows.isEmpty()) {
        emptyHint(top, bottom, I18n.tr("没有可播放的视频"))
    }
}

private fun Skin.renderLibGrid(app: AppState, rows: List<Video>, top: Float, bottom: Float) {
    if (rows.isEmpty()) return
    val d = app.gridDims(vw.toFloat())
    val step = app.gridStep(d)
    app.clampScroll(rows.size, step, d.cols)
    val totalUnits = (rows.size + d.cols - 1) / d.cols
    val firstU = (app.scrollPx / step).toInt().coerceAtLeast(0)
    val visU = (app.viewportH() / step).toInt() + 2
    clip(0f, top, vw.toFloat(), bottom) {
        for (u in firstU until minOf(totalUnits, firstU + visU)) {
            val y = top + u * step - app.scrollPx
            for (c in 0 until d.cols) {
                val i = u * d.cols + c
                if (i >= rows.size) break
                gridCell(app, d.gap + c * (d.cw + d.gap), y, d.cw, d.ch, i, rows[i], top, bottom)
            }
        }
    }
}

private fun Skin.gridCell(app: AppState, x: Float, y: Float, cw: Float, ch: Float,
                          i: Int, v: Video, top: Float, bottom: Float) {
    val ty0 = y
    val ty1 = y + ch
    val bmp = app.library.loadThumb(v, VideoLibrary.THUMB_W, VideoLibrary.THUMB_H)
    if (bmp != null) {
        fit(bmp, x, ty0, x + cw, ty1, 8f)
    } else {
        rectR(x, ty0, x + cw, ty1, 8f, pal.tint(pal.fg, 0.10f))
        icon(x + cw / 2f, ty0 + ch / 2f, "film", pal.tint(pal.fg, 0.30f), ch * 0.22f)
        app.thumbWanted.add(v.path)
    }
    val selected = i == app.rowSel
    if (selected) {
        rectR(x - 3f, ty0 - 3f, x + cw + 3f, ty1 + 3f, 10f, outline = pal.accent, width = 3f)
    }
    if (app.video?.path == v.path) {
        circle(x + cw / 2f, ty0 + ch / 2f, ch * 0.22f, pal.tint(Color.BLACK, 0.55f))
        icon(x + cw / 2f, ty0 + ch / 2f, "play", Color.WHITE, ch * 0.12f)
    }
    // 角标:收藏右上,时长右下,续播进度沿图底整条
    if (app.library.isFav(v.path)) {
        circle(x + cw - 14f, ty0 + 14f, 12f, Color.parseColor("#1b1f27"))
        icon(x + cw - 14f, ty0 + 14f, "heart", Color.parseColor("#ff6b6b"), 7f)
    }
    val dur = v.durText()
    val dw = measure(dur, 13f) + 12f
    rectR(x + cw - dw - 6f, ty1 - 22f, x + cw - 6f, ty1 - 5f, 4f, Color.parseColor("#12151b"))
    textCentered(x + cw - 6f - dw / 2f, ty1 - 13f, dur, 13f, Color.parseColor("#e6e9ef"))
    val rp = app.library.resumeOf(v.path)
    if (rp > 5 && v.dur > 0) {
        val frac = (rp / v.dur).toFloat().coerceIn(0f, 1f)
        rectR(x, ty1 - 4f, x + cw, ty1, 2f, Color.parseColor("#2a2f3a"))
        rectR(x, ty1 - 4f, x + cw * frac, ty1, 2f, pal.accent)
    }
    text(x + 2f, ty1 + 15f, clip(v.name, 16f, cw - 4f), 16f,
         if (selected) pal.fg else pal.textSub, "lm")
    val ht = maxOf(top, ty0 - 4f); val hb = minOf(bottom, ty1 + 24f)
    if (hb > ht) hit(x - 4f, ht, x + cw + 4f, hb, "cell$i",
        onTap = { app.playFromList(v) },
        onLong = { app.toggleFav(v) })
}

private fun Skin.renderLibList(app: AppState, rows: List<Video>, top: Float, bottom: Float) {
    if (rows.isEmpty()) return
    val step = Metrics.VIDEO_ROW_H + 4f
    app.clampScroll(rows.size, step, 1)
    val (first, last) = app.scrollRange(rows.size, step)
    clip(0f, top, vw.toFloat(), bottom) {
        for (i in first until last) {
            val y = top + i * step - app.scrollPx
            videoRow(app, 14f, y, (vw - 28).toFloat(), Metrics.VIDEO_ROW_H, i, rows[i])
            val ht = maxOf(top, y); val hb = minOf(bottom, y + Metrics.VIDEO_ROW_H)
            if (hb > ht) hit(14f, ht, (vw - 14).toFloat(), hb, "row$i",
                onTap = { app.playFromList(rows[i]) },
                onLong = { app.toggleFav(rows[i]) })
        }
    }
}

private fun Skin.videoRow(app: AppState, x: Float, y: Float, w: Float, hh: Float,
                          i: Int, v: Video) {
    val selected = i == app.rowSel
    if (selected) {
        rectR(x, y, x + w, y + hh, 9f, pal.tint(pal.accent, 0.20f))
        rectR(x, y, x + w, y + hh, 9f, outline = pal.accent, width = 2f)
    } else {
        rectR(x, y, x + w, y + hh, 9f, pal.panel)
    }
    // 缩略图区:没生成时先画胶片占位,不要留白
    val tx0 = x + 8f
    val ty0 = y + 7f
    val tx1 = tx0 + Metrics.THUMB_W
    val ty1 = ty0 + Metrics.THUMB_H
    val bmp = app.library.loadThumb(v, VideoLibrary.THUMB_W, VideoLibrary.THUMB_H)
    if (bmp != null) {
        fit(bmp, tx0, ty0, tx1, ty1, 5f)
    } else {
        rectR(tx0, ty0, tx1, ty1, 5f, pal.tint(pal.fg, 0.10f))
        icon((tx0 + tx1) / 2f, (ty0 + ty1) / 2f, "film", pal.tint(pal.fg, 0.30f), 13f)
        app.thumbWanted.add(v.path)
    }
    if (app.video?.path == v.path) {
        circle(tx0 + Metrics.THUMB_W - 12f, ty1 - 11f, 10f, pal.accent)
        icon(tx0 + Metrics.THUMB_W - 12f, ty1 - 11f, "play", Color.WHITE, 5f)
    }
    val lx = tx1 + 14f
    val cy = y + hh / 2f
    text(lx, cy - 10f, clip(v.name, 21f, w - Metrics.THUMB_W - 90f), 21f, pal.fg, "lm")
    val meta = listOf(v.ext.trimStart('.').uppercase(), v.sizeText(), v.durText())
        .filter { it.isNotEmpty() }.joinToString(" · ")
    text(lx, cy + 13f, clip(meta, 14f, w - Metrics.THUMB_W - 120f), 14f, pal.textSub, "lm")
    var rx = x + w - 12f
    if (app.library.isFav(v.path)) {
        icon(rx, cy, "heart", pal.heart, 9f)
        rx -= 26f
    }
    if (app.library.resumeOf(v.path) > 5) {
        icon(rx, cy, "recent", pal.tint(pal.fg, 0.55f), 9f)
    }
}

/** 触摸端"点一行就播"的入口:列表项 → 播放页。 */
fun AppState.playFromList(v: Video) {
    val rows = library.videosOf(curGroup)
    playVideo(v, rows, rows.indexOf(v).coerceAtLeast(0), fs = true)
    page = 1
    Log.log("触摸播放 ${v.name}")
}
