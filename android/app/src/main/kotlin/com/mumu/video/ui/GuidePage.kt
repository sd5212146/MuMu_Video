package com.mumu.video.ui

import android.graphics.Color
import com.mumu.video.AppState
import com.mumu.video.Panel
import com.mumu.video.core.Cfg
import com.mumu.video.core.I18n
import com.mumu.video.core.Log

/**
 * 弹层:使用说明 / 关于 / 轨道面板 / 启动页。
 * 对应母体 _render_guide / _render_panel / _render_list_panel / render_splash。
 */

/** 使用说明。内容按安卓端实际可操作性重写(没有合盖、有触摸)。 */
fun guideSections(): List<Pair<String, List<Pair<String, String>>>> = listOf(
    "两种模式" to listOf(
        "小窗" to "左画面+下方信息+右侧播放列表",
        "全屏" to "纯净画面,底部一条贴边细进度条",
        "点画面" to "小窗 → 全屏播放",
        "返回键" to "全屏 → 小窗 → 视频库 逐级退出"),
    "触摸怎么用" to listOf(
        "点一下" to "选中并执行(进目录/播放/切页)",
        "左右滑" to "列表翻页,播放时快进快退",
        "上下滑" to "左半屏调亮度,右半屏调音量",
        "长按一行" to "收藏 / 取消收藏",
        "拖进度条" to "直接跳到那一秒"),
    "手柄怎么用" to listOf(
        "方向键" to "选元素 / 快进退 / 调亮度",
        "A / START" to "执行(小窗 ↔ 全屏)",
        "B / SELECT" to "返回 / 字幕面板",
        "L2/R2" to "上一集 / 下一集(默认双击)",
        "L1/R1" to "三个页面之间切换"),
    "播放与暂停" to listOf(
        "A / 点画面" to "播放 · 暂停",
        "全屏 Y" to "显示 / 收起控件, 不暂停",
        "全屏暂停后" to "弹出控件层,可点按钮",
        "自动下一集" to "同目录按文件名顺序续播"),
    "字幕与音轨" to listOf(
        "字幕按钮" to "列内嵌字幕轨,可直接选/关闭",
        "音轨按钮" to "多音轨文件切换",
        "同名外挂" to "自动加载,大小/延迟在设置里调",
        "乱码时" to "设置 → 字幕设置 → 字幕编码"),
    "扫描与缓存" to listOf(
        "重新扫描" to "换了卡/加了片子后点一下",
        "缩略图" to "后台抽帧,首次需要等一下",
        "读不到 TF 卡" to "设置 → 扫描与缓存 → 存储权限"),
)

fun AppState.renderGuide(s: Skin) {
    val w = s.vw.toFloat()
    val h = s.vh.toFloat()
    s.overlay(0f, 0f, w, h, Color.BLACK, 0.80f)
    val secs = guideSections()
    val head = 52f
    s.rect(0f, 0f, w, head + 4f, Color.parseColor("#12151b"))
    s.textCentered(w / 2f, head - 18f, I18n.tr("使用说明"), 24f, Color.parseColor("#f2f4f8"))
    val bottom = h - 40f
    // 1:1 方块屏/矮窗口一屏装不下 6 节:滚动窗口要跟着 guideSel 走,
    // 否则选中后面几节时它们早被 break 掉了,看不见也点不到
    val avail = bottom - (head + 8f)
    val heights = secs.map { 34f + it.second.size * 30f + 8f }
    var start = guideSel.coerceIn(0, secs.size - 1)
    var used = heights[start]
    while (start > 0 && used + heights[start - 1] <= avail) {
        start--
        used += heights[start]
    }
    var y = head + 8f
    for (i in start until secs.size) {
        val sec = secs[i]
        val hh = heights[i] - 8f
        if (y + hh > bottom) break
        val sel = i == guideSel
        s.rectR(16f, y, w - 16f, y + hh, 10f,
                if (!sel) pal.panel else pal.tint(pal.accent, 0.16f))
        if (sel) s.rectR(16f, y, w - 16f, y + hh, 10f, outline = pal.accent, width = 2f)
        s.text(30f, y + 17f, s.clip(I18n.tr(sec.first), 18f, w - 90f), 18f,
               if (sel) pal.highlight else pal.fg, "lm")
        var ry = y + 40f
        for ((btn, desc) in sec.second) {
            val b = I18n.tr(btn)
            val bw = maxOf(30f, s.measure(b, 14f) + 14f)
            s.rectR(30f, ry - 11f, 30f + bw, ry + 11f, 5f, pal.panelD)
            s.textCentered(30f + bw / 2f, ry, b, 14f, pal.highlight)
            s.text(30f + bw + 12f, ry, s.clip(I18n.tr(desc), 15f, w - 90f - bw - 20f),
                   15f, pal.textSub, "lm")
            ry += 30f
        }
        s.hit(16f, y, w - 16f, y + hh, "gd$i", onTap = { guideSel = i })
        y += hh + 8f
    }
    s.textCentered(w / 2f, h - 22f,
                   I18n.tr(if (gamepad) "↑↓ 翻看 · B 关闭" else "上下滑翻看 · 点空白关闭"),
                   15f, Color.parseColor("#c8cdd6"))
    // 点卡片外的空白处关闭
    s.hit(0f, y, w, h, "gd-close", onTap = { panel = null })
}

fun AppState.renderAbout(s: Skin) {
    val w = s.vw.toFloat()
    val h = s.vh.toFloat()
    s.overlay(0f, 0f, w, h, Color.BLACK, 0.60f)
    val bw = minOf(w - 48f, 468f)
    val bh = 356f
    val x0 = (w - bw) / 2f
    val y0 = (h - bh) / 2f
    val cx = x0 + bw / 2f
    s.rectR(x0, y0, x0 + bw, y0 + bh, 18f, pal.panel)
    s.rectR(x0, y0, x0 + bw, y0 + bh, 18f, outline = pal.tint(pal.fg, 0.12f), width = 2f)
    s.topBar(x0, y0, x0 + bw, y0 + bh, 18f, 8f, pal.accent)
    // 顶部放真 LOGO(与母体 _about 一致:72 虚拟像素居中,透明角透出卡片底);
    // 解码不出位图时才退回手绘占位图标
    val logo = splashLogo()
    if (logo != null) s.fit(logo, cx - 36f, y0 + 22f, cx + 36f, y0 + 94f)
    else s.icon(cx, y0 + 58f, "film", pal.accent, 34f)
    s.textCentered(cx, y0 + 112f, "MuMu Video", 27f, pal.fg)
    s.textCentered(cx, y0 + 138f, I18n.tr("为掌机而生的本地视频播放器"), 14f, pal.textSub)
    val ver = "v%s".format(Cfg.VERSION)
    val vw2 = s.measure(ver, 15f) + 28f
    s.rectR(cx - vw2 / 2f, y0 + 154f, cx + vw2 / 2f, y0 + 178f, 12f,
            pal.tint(pal.accent, 0.16f))
    s.textCentered(cx, y0 + 166f, ver, 15f, pal.highlight)
    s.line(x0 + 26f, y0 + 192f, x0 + bw - 26f, y0 + 192f, pal.tint(pal.fg, 0.10f), 1f)
    val rows = listOf(
        I18n.tr("作者") to "沐木SD (Hua Miller)",
        I18n.tr("设备") to "%s %s".format(android.os.Build.MANUFACTURER, android.os.Build.MODEL),
        I18n.tr("屏幕") to "%d×%d".format(s.vw, s.vh),
        I18n.tr("运行环境") to "Android %s · libVLC".format(android.os.Build.VERSION.RELEASE),
        I18n.tr("视频") to "%d".format(library.count()),
        I18n.tr("支持格式") to "mp4 mkv avi ts wmv rmvb",
    )
    var yy = y0 + 212f
    for ((k, v) in rows) {
        s.text(x0 + 28f, yy, k, 15f, pal.textSub, "lm")
        s.text(x0 + bw - 28f, yy, s.clip(v, 15f, bw - 150f), 15f, pal.fg, "rm")
        yy += 20f
    }
    s.textCentered(cx, y0 + bh - 18f, I18n.tr("点任意处关闭"), 14f, pal.textSub)
    s.hit(0f, 0f, w, h, "about-close", onTap = { panel = null })
}

/** 字幕/音轨选择面板。 */
fun AppState.renderTracksPanel(s: Skin, pn: Panel) {
    val w = s.vw.toFloat()
    val h = s.vh.toFloat()
    s.overlay(0f, 0f, w, h, Color.BLACK, 0.74f)
    val items = pn.items
    val rowh = 42f
    val head = 46f
    val maxrows = 8
    val bw = minOf(w - 40f, 460f)
    val x0 = (w - bw) / 2f
    val bh = head + minOf(items.size, maxrows) * rowh + 30f
    val y0 = (h - bh) / 2f
    s.rectR(x0, y0, x0 + bw, y0 + bh, 16f, pal.panel)
    s.rectR(x0, y0, x0 + bw, y0 + bh, 16f, outline = pal.tint(pal.fg, 0.12f), width = 2f)
    s.topBar(x0, y0, x0 + bw, y0 + bh, 16f, 8f, pal.accent)
    s.textCentered(x0 + bw / 2f, y0 + 26f, I18n.tr(pn.title), 19f, pal.fg)
    var start = 0
    if (pn.sel >= maxrows) start = pn.sel - maxrows + 1
    var yy = y0 + head
    var shown = 0
    var i = start
    while (i < items.size && shown < maxrows) {
        val it = items[i]
        if (it["header"] == true) {
            s.text(x0 + 22f, yy + rowh / 2f, it["label"].toString(), 15f, pal.accent, "lm")
        } else {
            val focused = i == pn.sel
            if (focused) {
                s.rectR(x0 + 10f, yy + 3f, x0 + bw - 10f, yy + rowh - 3f, 10f,
                        pal.tint(pal.accent, 0.22f))
            }
            val dis = it["disabled"] == true
            s.text(x0 + 26f, yy + rowh / 2f,
                   s.clip(it["label"].toString(), 18f, bw - 150f), 18f,
                   if (dis) pal.textSub else pal.fg, "lm")
            if (it["selected"] == true) s.circle(x0 + bw - 30f, yy + rowh / 2f, 6f, pal.accent)
            val idx = i
            s.hit(x0 + 10f, yy, x0 + bw - 10f, yy + rowh, "tr$idx",
                  onTap = { pn.sel = idx; pn.onPick?.invoke(idx) })
        }
        yy += rowh
        shown++
        i++
    }
    s.textCentered(x0 + bw / 2f, y0 + bh - 15f,
                   I18n.tr(pn.hint.ifEmpty { "↑↓ 选择 · A 切换 · B 关闭" }), 13f, pal.textSub)
    s.hit(0f, 0f, w, y0, "tr-close", onTap = { panel = null })
    s.hit(0f, y0 + bh, w, h, "tr-close2", onTap = { panel = null })
}

fun AppState.renderSplash(s: Skin) {
    val w = s.vw.toFloat()
    val h = s.vh.toFloat()
    // 品牌红渐变背景(参考 MuMuPlayer 启动页:亮→暗竖渐变)
    s.gradientV(0f, 0f, w, h, Color.parseColor("#e53935"), Color.parseColor("#7f1414"))
    // 四周收 2 物理像素黑边:别让亮红顶满屏幕四边(用户定稿 2px,1px 太细)。
    // 虚拟宽高是 ceil 出来的(可能比物理宽多不到 1px),所以按物理像素贴边画:
    // 右/下沿用 physW/scale 定位,不对着 vw 画。
    val sc = s.m.scale
    val e = 2f / sc
    val pw = if (physW > 0) (physW / sc).coerceAtMost(w) else w
    val ph = if (physH > 0) (physH / sc).coerceAtMost(h) else h
    s.rect(0f, 0f, pw, e, Color.BLACK)
    s.rect(0f, ph - e, pw, ph, Color.BLACK)
    s.rect(0f, 0f, e, ph, Color.BLACK)
    s.rect(pw - e, 0f, pw, ph, Color.BLACK)
    val logo = splashLogo()
    if (logo != null) {
        s.fit(logo, w / 2f - 100f, h / 2f - 130f, w / 2f + 100f, h / 2f + 70f)
    } else {
        s.icon(w / 2f, h / 2f - 30f, "film", Color.WHITE, 44f)
    }
    s.textCentered(w / 2f, h / 2f + 96f, Cfg.APP_NAME, 40f, Color.WHITE, bold = true)
    s.textCentered(w / 2f, h / 2f + 134f, I18n.tr("MuMu 视频 · Android 版"), 16f,
                   Color.parseColor("#ffe3e3"))
    s.textCentered(w / 2f, h - 20f, "v%s".format(Cfg.VERSION), 13f,
                   Color.parseColor("#ffd0d0"))
    if (library.scanning) {
        s.textCentered(w / 2f, h - 44f, I18n.tr("扫描视频中…"), 15f,
                       Color.parseColor("#ffe3e3"))
    }
}
