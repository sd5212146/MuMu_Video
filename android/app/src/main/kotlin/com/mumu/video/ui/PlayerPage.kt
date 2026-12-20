package com.mumu.video.ui

import android.graphics.Color
import com.mumu.video.AppState
import com.mumu.video.CTRL_HIDE_AFTER
import com.mumu.video.FS_CTRL
import com.mumu.video.FS_ICONS
import com.mumu.video.FS_LABELS
import com.mumu.video.SEEK_STEP
import com.mumu.video.core.Cfg
import com.mumu.video.core.I18n
import com.mumu.video.core.Log
import com.mumu.video.core.Video
import com.mumu.video.core.VideoLibrary
import com.mumu.video.core.fmtTime

/** 先把画面区算好。背景要在它之前铺,靠渲染回写会慢一帧。 */
fun AppState.syncBox(s: Skin) {
    // 不在播放页/未装载:什么都不动,保留上次的框(初始是 0×0,不会显示)。
    // 不能把它缩成 0:那会让 VLC 的 vout 丢掉 surface,回到播放页后在播却黑屏。
    if (page != 1 || !loaded) return
    val ox = box.x; val oy = box.y; val ow = box.w; val oh = box.h; val of = box.fullscreen
    if (fullscreen) {
        box.x = 0f; box.y = 0f
        box.w = s.vw.toFloat(); box.h = s.vh.toFloat()
        box.fullscreen = true
    } else {
        val g = windowGeom(s)
        box.x = g.wx; box.y = g.wy; box.w = g.ww; box.h = g.wh
        box.fullscreen = false
    }
    // 通知 PlayerSurface 重排不在这里做:draw 阶段写 snapshot state 不会触发重组。
    // 由 AppState.publishBox() 在 withFrameNanos 的动画阶段比对并发布。
    if (box.x != ox || box.y != oy || box.w != ow || box.h != oh || box.fullscreen != of) {
        box.dirty = true
    }
}

/** 画面区在屏幕上的位置(虚拟像素)。SurfaceView 要跟着它挪。 */
class VideoBox(var x: Float = 0f, var y: Float = 0f, var w: Float = 0f, var h: Float = 0f,
               var fullscreen: Boolean = false) {
    /** 本帧刚被改过(给 publishBox 当快速路径,不影响正确性)。 */
    var dirty = false
}

/**
 * 播放页三态:未装载=空提示,全屏=沉浸,小窗=画面+信息+右侧队列。
 * 对应 h700/ui/app.py 的 render_player / _render_windowed / _render_fullscreen。
 */
fun AppState.renderPlayer(s: Skin) {
    if (!loaded && video == null) {
        s.renderPlayerEmpty(this)
        s.navBar(this)
        s.topStrip(this)
        return
    }
    if (fullscreen) s.renderFullscreen(this) else s.renderWindowed(this)
}

private fun Skin.renderPlayerEmpty(app: AppState) {
    rect(0f, 0f, vw.toFloat(), vh.toFloat(), Color.parseColor("#05060a"))
    val cy = vh / 2f
    icon(vw / 2f, cy - 46f, "film", pal.tint(pal.fg, 0.30f), 30f)
    textCentered(vw / 2f, cy + 6f, I18n.tr("未在播放"), 26f, pal.fg)
    val hint = if (app.library.count() > 0) I18n.tr("在视频库里选一部开始")
    else I18n.tr("把视频放进卡上的 Video 目录后重新扫描")
    textCentered(vw / 2f, cy + 40f, hint, 17f, pal.textSub, (vw - 70).toFloat())
    app.video?.let {
        textCentered(vw / 2f, cy + 74f, clip(it.name, 16f, (vw - 80).toFloat()), 16f,
                     pal.tint(pal.fg, 0.45f))
    }
    // 空态也要能去别页,否则触摸用户会以为卡住了
    hit(0f, (vh - Metrics.NAV_H), vw.toFloat(), vh.toFloat(), "nav-empty") { }
}

/** 小窗几何(虚拟像素)。 */
class WinGeom(
    val wx: Float, val wy: Float, val ww: Float, val wh: Float,
    val qx: Float, val qy: Float, val qw: Float, val qh: Float,
    val metaY: Float, val metaH: Float,
)

/**
 * 小窗几何。
 *   横屏(掌机):左画面 + 左下信息 + 右侧播放队列(母体原样)
 *   竖屏(手机):上画面(满宽)+ 信息 + 下队列,铺满到导航栏
 *   1:1 方块屏:走横屏分支,但队列栏加宽(虚拟宽只 480,不改的话片名只剩两三个字)
 */
fun AppState.windowGeom(s: Skin): WinGeom {
    val top = s.hintOff() + 8f
    val bottom = s.vh - Metrics.NAV_H - 10f
    if (m.portrait) {
        val ww = s.vw - 20f
        val wh = ww * 9f / 16f
        val wy = top
        val metaY = wy + wh + 8f
        val metaH = 104f
        val qy = metaY + metaH + 2f
        val qh = (bottom - qy).coerceAtLeast(80f)
        return WinGeom(10f, wy, ww, wh, 10f, qy, ww, qh, metaY, metaH)
    }
    val qfrac = if (s.vw < 560) 0.42f else 0.315f
    val qw = s.vw * qfrac
    val qx = s.vw - qw - 10f
    val wx = 10f
    var ww = qx - 20f
    var wh = ww * 9f / 16f
    // 宽屏(16:9 / 5:3)按 16:9 撑满会把下方信息区挤没(母体 854×480 就有这毛病),
    // 给信息区保底高度,超了就把画面缩一点(VLC 在框内等比居中,不会变形)
    val totalH = bottom - top
    val maxWh = totalH - 112f
    if (wh > maxWh) {
        wh = maxWh
        ww = wh * 16f / 9f
    }
    val metaY = top + wh + 8f
    val metaH = totalH - wh - 8f
    return WinGeom(wx, top, ww, wh, qx, top, qw, bottom - top, metaY, metaH)
}

private fun Skin.renderWindowed(app: AppState) {
    val g = app.windowGeom(this)
    val wx = g.wx; val wy = g.wy; val ww = g.ww; val wh = g.wh
    app.box.x = wx; app.box.y = wy; app.box.w = ww; app.box.h = wh
    app.box.fullscreen = false

    // 未起播时用深色顶住;已起播时这里什么都不能画 —— Canvas 在 SurfaceView 之上,
    // 画了就把画面盖住(背景 bgHole 已留出透明洞)
    if (!app.loaded) rect(wx, wy, wx + ww, wy + wh, Color.parseColor("#0B0D12"))
    // 画面本体由 SurfaceView 出;这里只在没起播时用缩略图顶住,避免黑一块。
    // 没起播时点画面 = 开播(而不是进一个空的全屏,那只会看到黑屏)。
    if (!app.loaded && app.video != null) {
        val v = app.video!!
        val bmp = app.library.loadThumb(v, VideoLibrary.THUMB_W, VideoLibrary.THUMB_H)
        if (bmp != null) cover(bmp, wx, wy, wx + ww, wy + wh)
        else app.library.queueOne(v.path)
        hit(wx, wy, wx + ww, wy + wh, "video-thumb", onTap = { app.togglePlay() })
    } else {
        hit(wx, wy, wx + ww, wy + wh, "video", onTap = { app.enterFullscreen() })
    }
    rect(wx, wy, wx + ww, wy + wh,
         outline = if (app.focusArea == "video") pal.accent else pal.tint(pal.fg, 0.14f),
         width = if (app.focusArea == "video") 3f else 2f)
    if (!app.playing) {
        circle(wx + ww / 2f, wy + wh / 2f, 24f, outline = Color.parseColor("#96FFFFFF"), width = 2f)
        icon(wx + ww / 2f, wy + wh / 2f, "play", Color.parseColor("#C8FFFFFF"), 11f)
        hit(wx, wy, wx + ww, wy + wh, "play-toggle", onTap = { app.togglePlay() })
    }
    renderVideoMeta(app, wx, g.metaY, ww, g.metaH)
    renderQueuePanel(app, g.qx, g.qy, g.qw, g.qh)
    navBar(app)
    topStrip(app)
}

private fun Skin.renderVideoMeta(app: AppState, x: Float, y: Float, w: Float, h: Float) {
    val v = app.video ?: return
    val gap = 8f
    var yy = y + 2f
    text(x, yy, clip(v.name, 20f, w - 4f), 20f, pal.fg, "la")
    yy += lineH(20f) + gap
    val mid = yy + lineH(14f) / 2f
    val folder = v.folder.trimEnd('/', java.io.File.separatorChar)
        .substringAfterLast(java.io.File.separatorChar).ifEmpty { v.folder }
    val fclip = clip(folder, 14f, 120f)
    // 目录名前放个小文件夹图标:不加的话开头那个 Video 会被误读成文件类型
    icon(x + 7f, mid + 1f, "folder_video", pal.textSub, 7f)
    val fx = x + 18f
    text(fx, mid, fclip, 14f, pal.textSub, "lm")
    val rest = listOf(
        v.ext.trimStart('.').uppercase(),
        fmtTime(if (app.dur > 0) app.dur else v.dur),
        v.sizeText()).filter { it.isNotEmpty() }.joinToString(" · ")
    text(fx + measure(fclip, 14f) + 8f, mid, rest, 14f, pal.textSub, "lm")
    yy += lineH(14f) + gap
    // 状态小标签:分辨率 / 倍速 / 音轨数 / 字幕数
    val sp = Cfg.SPEEDS[app.speedIdx.coerceIn(0, Cfg.SPEEDS.size - 1)]
    val tags = ArrayList<String>()
    if (app.playerVideoW() > 0) tags.add("%d×%d".format(app.playerVideoW(), app.playerVideoH()))
    if (Math.abs(sp - 1.0) > 1e-6) tags.add("%.2gx".format(sp))
    if (app.auds.size > 1) tags.add(I18n.tr("音轨 %d", app.auds.size))
    if (app.subs.isNotEmpty()) tags.add(I18n.tr("字幕 %d", app.subs.size))
    var tx = x
    for (t in tags) {
        val tw = measure(t, 13f) + 14f
        if (tx + tw > x + w) break
        rectR(tx, yy, tx + tw, yy + 20f, 10f, pal.tint(pal.fg, 0.07f))
        textCentered(tx + tw / 2f, yy + 10f, t, 13f, pal.textSub)
        tx += tw + 6f
    }
    val by = y + h - 14f
    if (app.library.isFav(v.path)) {
        icon(x + 9f, by, "heart", pal.heart, 9f)
        text(x + 24f, by, I18n.tr("已收藏"), 14f, pal.heart, "lm")
    } else {
        icon(x + 9f, by, "heart_outline", pal.textSub, 9f)
        text(x + 24f, by, I18n.tr("收藏"), 14f, pal.textSub, "lm")
    }
    hit(x, by - 16f, x + 120f, by + 16f, "fav", onTap = { app.toggleFav() })
    val hint = when (app.focusArea) {
        "video" -> I18n.tr("点画面全屏")
        "queue" -> I18n.tr("点列表换集")
        else -> I18n.tr("点红心收藏")
    }
    text(x + w, by, hint, 14f, pal.highlight, "rm")
    hit(x, y - 6f, x + w, y + h, "meta", onTap = { app.toggleFav() })
}

private fun Skin.renderQueuePanel(app: AppState, x: Float, y: Float, w: Float, h: Float) {
    val items = app.queue
    rectR(x, y, x + w, y + h, 8f, pal.panel,
          outline = if (app.focusArea == "queue") pal.tint(pal.accent, 0.6f) else null,
          width = 2f)
    if (items.isEmpty()) {
        icon(x + w / 2f, y + h / 2f - 14f, "list", pal.tint(pal.fg, 0.25f), 18f)
        textCentered(x + w / 2f, y + h / 2f + 16f, I18n.tr("队列为空"), 15f, pal.textSub, w - 20f)
        app.queueItemCount = 0
        app.queueVisibleRows = 0
        return
    }
    val rowH = Metrics.QUEUE_ROW_H
    val rows = maxOf(1, ((h - 30f) / rowH).toInt())
    val cur = maxOf(0, app.queueIdx)
    val foc = if (app.focusArea == "queue") app.queueSel else cur
    val autoTop = maxOf(0, minOf(foc - rows / 2, maxOf(0, items.size - rows)))
    // 手势层要把"手指位移"换算成"行",这几项每帧回写(普通字段,不是 state)
    app.queueAutoTop = autoTop
    app.queueVisibleRows = rows
    app.queueItemCount = items.size
    // queueTop<0 = 自动跟随当前集;拖动过就用手动位置(钳进合法范围)
    val topI = if (app.queueTop < 0) autoTop
    else app.queueTop.coerceIn(0, maxOf(0, items.size - rows))
    text(x + 12f, y + 16f, I18n.tr("播放列表"), 15f, pal.textSub, "lm")
    text(x + w - 12f, y + 16f, "${cur + 1}/${items.size}", 15f, pal.textSub, "rm")
    // 整块面板先登记(行在后、优先级更高):落在行间隙/标题/滚动条上也能拖
    hit(x, y, x + w, y + h, "queue", onTap = { app.focusQueue() })
    var yy = y + 28f
    for (k in topI until minOf(items.size, topI + rows)) {
        queueRow(app, x + 14f, yy, w - 28f, rowH - 8f, items[k], k == cur,
                 k == foc && app.focusArea == "queue")
        hit(x + 5f, yy - 4f, x + w - 5f, yy + rowH - 12f, "q$k",
            onTap = { app.pickQueue(k) })
        yy += rowH
    }
    if (items.size > rows) {
        val barH = maxOf(14f, ((y + h - 6f - yy + rowH) * rows / items.size.toFloat()))
        val ty = y + 28f + ((yy - 6f - y - 28f - barH) * topI /
            maxOf(1, items.size - rows).toFloat())
        rectR(x + w - 5f, y + 28f, x + w - 2f, y + h - 6f, 1f, pal.tint(pal.fg, 0.06f))
        rectR(x + w - 5f, ty, x + w - 2f, ty + barH, 1f, pal.accent)
    }
}

private fun Skin.queueRow(app: AppState, x: Float, y: Float, w: Float, h: Float,
                          v: Video, current: Boolean, focused: Boolean) {
    val tw = 76f
    val th = tw * 9f / 16f
    val ty = y + (h - th) / 2f
    // 选中底色必须先画再画缩略图,反过来会把缩略图盖掉(母体踩过)
    if (focused) {
        rectR(x - 9f, y - 4f, x + w + 9f, y + h + 4f, 8f, pal.tint(pal.accent, 0.14f),
              outline = pal.accent, width = 2f)
    } else if (current) {
        rectR(x - 9f, y - 4f, x + w + 9f, y + h + 4f, 8f,
              outline = pal.tint(pal.accent, 0.55f), width = 2f)
    }
    val bmp = app.library.loadThumb(v, VideoLibrary.THUMB_W, VideoLibrary.THUMB_H)
    if (bmp != null) fit(bmp, x, ty, x + tw, ty + th, 4f)
    else {
        rectR(x, ty, x + tw, ty + th, 4f, pal.tint(pal.fg, 0.10f))
        icon(x + tw / 2f, ty + th / 2f, "film", pal.tint(pal.fg, 0.30f), 10f)
        app.thumbWanted.add(v.path)
    }
    val lx = x + tw + 9f
    text(lx, y + 9f, clip(v.name, 14f, w - tw - 12f), 14f,
         if (current || focused) pal.fg else pal.textSub, "lm")
    text(lx, y + 30f, v.durText(), 13f, pal.textSub, "lm")
    if (current) {
        icon(lx + measure(v.durText(), 13f) + 12f, y + 30f,
             if (app.playing) "pause" else "play", pal.accent, 6f)
        val ratio = if (app.dur > 0) (app.pos / app.dur).toFloat() else 0f
        val by = y + h - 1f
        rectR(x, by, x + w, by + 3f, 1f, pal.tint(pal.fg, 0.10f))
        rectR(x, by, x + maxOf(2f, w * ratio.coerceIn(0f, 1f)), by + 3f, 1f, pal.accent)
    }
}

private fun Skin.renderFullscreen(app: AppState) {
    // 还没起播(比如刚恢复上次影片、还在待命)却进了全屏:回空态提示页,
    // 否则看到的是一块黑屏 + 一条进度条(母体也是回 _render_player_empty)
    if (!app.loaded) {
        renderPlayerEmpty(app)
        navBar(app)
        topStrip(app)
        return
    }
    app.box.x = 0f; app.box.y = 0f; app.box.w = vw.toFloat(); app.box.h = vh.toFloat()
    app.box.fullscreen = true
    // 控件层:暂停时恒显;播放中只要最近有交互(showCtrl 未过期)也显。
    val showControls = !app.playing || app.ctrlShown()
    if (!showControls) {
        // 没有控件层时,底部只贴一条极细进度条
        if (!app.bool(app.settings["hide_progress"], false)) {
            val ratio = if (app.dur > 0) (app.pos / app.dur).toFloat() else 0f
            val bh = 3f
            rect(0f, vh - bh, vw.toFloat(), vh.toFloat(), Color.parseColor("#1A1D24"))
            if (ratio > 0) rect(0f, vh - bh, maxOf(2f, vw * ratio), vh.toFloat(), pal.accent)
        }
        // 顶部那条暗带只盖住细进度条描边,不遮画面
        overlay(-2f, -2f, (vw + 2).toFloat(), 5f, Color.parseColor("#05070c"), 0.45f)
    }
    // 整屏点按热区:先登记(优先级最低),让上层控件/进度条按钮优先命中。
    // 单击 = 显示控件,双击 = 暂停/继续(见 AppState.fsTap)。
    hit(0f, 5f, vw.toFloat(), vh.toFloat(), "fs-tap", onTap = { app.fsTap() })
    app.seekOsd?.let { if (app.now() < it.until) renderSeekOsd(app, it) }
    if (showControls) renderFsControls(app)
    if (app.bool(app.settings["show_fps"], false)) {
        text((vw - 16).toFloat(), 60f, "%.0f fps".format(app.fps), 13f,
             Color.parseColor("#c3cad6"), "rm")
    }
}

private fun Skin.renderSeekOsd(app: AppState, q: AppState.Quad) {
    val cx = vw / 2f
    val cy = vh / 2f
    val bw = 220f
    val bh = 104f
    overlayR(cx - bw / 2f, cy - bh / 2f, cx + bw / 2f, cy + bh / 2f, 14f,
             Color.parseColor("#0B0D12"), 0.72f)
    rectR(cx - bw / 2f, cy - bh / 2f, cx + bw / 2f, cy + bh / 2f, 14f,
          outline = pal.tint(Color.WHITE, 0.18f), width = 2f)
    icon(cx - 62f, cy - 24f, if (q.acc > 0) "forward" else "back2", pal.accent, 15f)
    text(cx - 38f, cy - 24f, I18n.tr("%+d 秒", q.acc.toInt()), 24f, Color.WHITE, "lm")
    val timeline = "%s → %s".format(fmtTime(app.seekFrom), fmtTime(q.target))
    textCentered(cx, cy + 12f, timeline, 17f, Color.parseColor("#C9CFDA"))
    val ratio = if (app.dur > 0) (q.target / app.dur).toFloat() else 0f
    val py = cy + 34f
    rectR(cx - bw / 2f + 24f, py, cx + bw / 2f - 24f, py + 5f, 2f,
          Color.parseColor("#333A46"))
    rectR(cx - bw / 2f + 24f, py,
          cx - bw / 2f + 24f + (bw - 48f) * ratio.coerceIn(0f, 1f), py + 5f, 2f, pal.accent)
    circle(cx - bw / 2f + 24f + (bw - 48f) * ratio.coerceIn(0f, 1f), py + 2f, 5f, Color.WHITE)
}

/** 全屏暂停时唤出的控件层:进度条 + 按钮行。 */
private fun Skin.renderFsControls(app: AppState) {
    val bh = 140f
    val y0 = vh - bh
    overlayR(-2f, y0, (vw + 2).toFloat(), (vh + 2).toFloat(), 0f,
             Color.parseColor("#080A0F"), 0.82f)
    overlayR(-2f, -2f, (vw + 2).toFloat(), 36f, 0f, Color.parseColor("#080A0F"), 0.78f)
    textCentered(vw / 2f, 18f,
                 if (app.gamepad) I18n.tr("方向键选择 · A 执行 · B 回小窗")
                 else I18n.tr("点按钮操作 · 拖进度条跳转 · 双击画面暂停/继续"),
                 14f, Color.parseColor("#C9CFDA"))
    val v = app.video
    if (v != null) {
        text(18f, y0 + 18f, clip(v.name, 19f, vw - 150f), 19f,
             Color.parseColor("#F2F4F8"), "lm")
        if (app.queue.isNotEmpty()) {
            text((vw - 18).toFloat(), y0 + 18f,
                 I18n.tr("%s - %d/%d", app.decodeLabel(),
                         app.queueIdx + 1, app.queue.size),
                 15f, Color.parseColor("#A8B0BE"), "rm")
        }
    }
    val ratio = if (app.dur > 0) (app.pos / app.dur).toFloat() else 0f
    val py = y0 + 46f
    val onProg = app.fsFocus == -1
    val bx0 = 92f
    val bx1 = vw - 92f
    rectR(bx0, py, bx1, py + (if (onProg) 8f else 5f), 3f, Color.parseColor("#3A414D"))
    val px = bx0 + (bx1 - bx0) * ratio.coerceIn(0f, 1f)
    rectR(bx0, py, maxOf(bx0 + 4f, px), py + (if (onProg) 8f else 5f), 3f, pal.accent)
    circle(px, py + 2f, if (onProg) 8f else 6f, Color.WHITE)
    if (onProg) {
        rectR(bx0 - 6f, py - 7f, bx1 + 6f, py + 15f, 6f, outline = pal.accent, width = 2f)
    }
    text(18f, py + 3f, fmtTime(app.pos), 15f, Color.parseColor("#F2F4F8"), "lm")
    text((vw - 18).toFloat(), py + 3f, fmtTime(app.dur), 15f, Color.parseColor("#A8B0BE"), "rm")
    // 拖进度条(触摸端最重要的一个手势)
    hit(bx0 - 20f, py - 16f, bx1 + 20f, py + 20f, "seek", onTap = { })

    val n = FS_CTRL.size
    val span = (vw - 60f) / n
    val cy = y0 + 96f
    // 8 个钮时 span 只有 52.5,圆钮得缩一点否则彼此贴上
    val rad = if (n >= 8) 21.5f else 24f
    val ir = if (n >= 8) 10f else 11f
    val hr = span / 2f
    FS_CTRL.forEachIndexed { i, key ->
        val cx = 30f + span * (i + 0.5f)
        val focused = app.fsFocus == i
        circle(cx, cy, rad, if (focused) pal.accent else Color.parseColor("#1C212B"))
        var col = if (focused) Color.WHITE else Color.parseColor("#C9CFDA")
        var icon = FS_ICONS[key] ?: "play"
        if (key == "play") icon = if (app.playing) "pause" else "play"
        if (key == "fav") {
            val fav = app.video?.let { app.library.isFav(it.path) } == true
            icon = if (fav) "heart" else "heart_outline"
            if (fav && !focused) col = pal.heart
        }
        this.icon(cx, cy, icon, col, ir)
        hit(cx - hr, cy - 26f, cx + hr, cy + 26f, "fs:$key",
            onTap = { app.fsAct(i) })
    }
    // 标题行不再单独吃掉点击:让整屏 fs-tap(单击唤控件/双击暂停)统一接管。
}

/** 全屏控件层的按钮动作。 */
fun AppState.fsAct(i: Int) {
    when (FS_CTRL.getOrNull(i) ?: "") {
        "prev" -> prevVideo()
        "play" -> togglePlay()
        "next" -> nextVideo()
        "sub" -> openSubPanel()
        "audio" -> openAudioPanel()
        "fav" -> toggleFav()
        "rotate" -> rotateScreen()
        "window" -> toggleFullscreen()
    }
    showCtrl()
}

/** 点队列某集。 */
fun AppState.pickQueue(k: Int) {
    queueIdx = k
    queueSel = k
    queueTop = -1          // 选完回到"自动跟随",不然手动滚的位置会把当前集顶出屏
    playCurrent()
}

/** 拖动进度条到某个比例位置。 */
fun AppState.seekToRatio(ratio: Float) {
    if (dur <= 0) return
    val p = player ?: return
    if (!loaded) return
    seekFrom = pos
    val target = (dur * ratio.coerceIn(0f, 1f)).toDouble()
    p.seekTo(target)
    pos = target
    resetEofIfMid(target)
    showCtrl()
    Log.log("seek 拖条 -> %.1f/%.1f".format(target, dur))
}

/** 拖回中间后要允许重新判"播完",否则自动下一集不再触发。 */
private fun AppState.resetEofIfMid(target: Double) {
    if (dur > 0 && target < dur - 1.0) resetEof()
}

fun AppState.decodeLabel(): String =
    if (str(settings["hwdec"], "auto") == "no") "软件解码" else "硬件解码"

fun AppState.playerVideoW(): Int = player?.videoW ?: 0
fun AppState.playerVideoH(): Int = player?.videoH ?: 0
