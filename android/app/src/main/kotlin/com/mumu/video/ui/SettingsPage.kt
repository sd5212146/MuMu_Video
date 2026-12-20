package com.mumu.video.ui

import com.mumu.video.AppState
import com.mumu.video.applyRow
import com.mumu.video.askExitApp
import com.mumu.video.currentGroup
import com.mumu.video.groupSummary
import com.mumu.video.optCurrent
import com.mumu.video.optList
import com.mumu.video.optPick
import com.mumu.video.settingGroups
import com.mumu.video.setValue
import com.mumu.video.core.Cfg
import com.mumu.video.core.I18n

/**
 * 设置页三层:分组首页 → 组内条目 → 选项列表。
 * 对应母体 _render_set_home / _render_set_rows / _render_set_options。
 */
fun AppState.renderSettings(s: Skin) {
    when (setLevel) {
        0 -> s.renderSetHome(this)
        1 -> s.renderSetRows(this)
        else -> s.renderSetOptions(this)
    }
}

private fun Skin.renderSetHome(app: AppState) {
    topbar("设置", "v" + Cfg.VERSION)
    val groups = app.settingGroups()
    val top = app.viewportTop(); val bottom = app.viewportBottom()
    val step = Metrics.GROUP_ROW_H + Metrics.SET_GAP
    app.clampScroll(groups.size, step, 1)
    val (first, last) = app.scrollRange(groups.size, step)
    clip(0f, top, vw.toFloat(), bottom) {
        for (i in first until last) {
            val g = groups[i]
            val y = top + i * step - app.scrollPx
            setGroupCard(app, 14f, y, (vw - 28).toFloat(), g, i == app.setSel)
            val ht = maxOf(top, y); val hb = minOf(bottom, y + Metrics.GROUP_ROW_H)
            if (hb > ht) hit(14f, ht, (vw - 14).toFloat(), hb, "sg$i",
                onTap = {
                    if (g["key"] == "__exit_app") app.askExitApp()
                    else { app.setTab = i; app.setLevel = 1; app.setSel = 0; app.resetScroll() }
                })
        }
    }
    scrollbar(app, groups.size, step, top, bottom)
    navBar(app)
    topStrip(app)
}

private fun Skin.setGroupCard(app: AppState, x: Float, y: Float, w: Float,
                              g: Map<String, Any?>, selected: Boolean) {
    val h = Metrics.GROUP_ROW_H
    val name = g["name"].toString()
    if (selected) {
        rectR(x, y, x + w, y + h, 10f, pal.tint(pal.accent, 0.20f))
        rectR(x, y, x + w, y + h, 10f, outline = pal.accent, width = 2f)
    } else {
        rectR(x, y, x + w, y + h, 10f, pal.panel)
    }
    val cy = y + h / 2f
    icon(x + 26f, cy, g["icon"].toString(), if (selected) pal.highlight else pal.textSub, 13f)
    val sum = app.groupSummary(g)
    if (sum.isEmpty()) {
        // 无摘要的分组(如最外层的“退出程序”): 文字垂直居中
        text(x + 50f, cy, clip(I18n.tr(name), 21f, w - 190f), 21f, pal.fg, "lm")
    } else {
        text(x + 50f, cy - 8f, clip(I18n.tr(name), 21f, w - 190f), 21f, pal.fg, "lm")
        text(x + 50f, cy + 13f, clip(sum, 13f, w - 130f), 13f, pal.textSub, "lm")
    }
    if (g["key"] != "__exit_app")
        icon(x + w - 20f, cy, "chevron", pal.tint(pal.fg, 0.40f), 9f)
}

private fun Skin.renderSetRows(app: AppState) {
    val g = app.currentGroup()
    val rows = g.optList("rows")
    topbar(g["name"].toString(), "", back = true,
           onBack = { app.setLevel = 0; app.resetScroll() })
    val top = app.viewportTop(); val bottom = app.viewportBottom()
    val step = Metrics.SET_ROW_H + Metrics.SET_GAP
    app.clampScroll(rows.size, step, 1)
    val (first, last) = app.scrollRange(rows.size, step)
    clip(0f, top, vw.toFloat(), bottom) {
        for (i in first until last) {
            @Suppress("UNCHECKED_CAST")
            val r = rows[i] as? Map<String, Any?> ?: continue
            val y = top + i * step - app.scrollPx
            setCard(app, 14f, y, (vw - 28).toFloat(), r, i == app.setSel)
            val ht = maxOf(top, y); val hb = minOf(bottom, y + Metrics.SET_ROW_H)
            if (hb > ht) hit(14f, ht, (vw - 14).toFloat(), hb, "sr$i",
                onTap = { app.setSel = i; app.applyRow(r) })
        }
    }
    scrollbar(app, rows.size, step, top, bottom)
    navBar(app)
    topStrip(app)
}

private fun Skin.setCard(app: AppState, x: Float, y: Float, w: Float,
                         r: Map<String, Any?>, selected: Boolean) {
    val h = Metrics.SET_ROW_H
    val desc = r["desc"] as? String
    if (selected) {
        rectR(x, y, x + w, y + h, 10f, pal.tint(pal.accent, 0.18f))
        rectR(x, y, x + w, y + h, 10f, outline = pal.accent, width = 2f)
    } else {
        rectR(x, y, x + w, y + h, 10f, pal.panel)
    }
    val label = I18n.tr(r["label"].toString())
    val val_ = app.setValue(r)
    val kind = r["kind"].toString()
    if (!desc.isNullOrEmpty()) {
        text(x + 16f, y + 18f, clip(label, 20f, w - 130f), 20f, pal.fg, "lm")
        text(x + 16f, y + 40f, clip(I18n.tr(desc), 13f, w - 40f), 13f, pal.textSub, "lm")
    } else {
        text(x + 16f, y + h / 2f, clip(label, 20f, w - 150f), 20f, pal.fg, "lm")
    }
    val rx = x + w - 16f
    if (kind == "action") {
        icon(rx - 6f, y + h / 2f, "chevron", pal.highlight, 10f)
    } else {
        text(rx, y + h / 2f, clip(val_, 18f, 120f), 18f,
             if (selected) pal.highlight else pal.textSub, "rm")
    }
}

private fun Skin.renderSetOptions(app: AppState) {
    val r = app.panelOpt ?: return
    val opts = r.optList("opts")
    topbar(r["label"].toString(), "", back = true,
           onBack = { app.setLevel = 1; app.resetScroll() })
    val top = app.viewportTop(); val bottom = app.viewportBottom()
    val step = Metrics.OPT_ROW_H + Metrics.SET_GAP
    app.clampScroll(opts.size, step, 1)
    val cur = app.optCurrent(r)
    // optSel / cur 现在都是全局序号(连续滚动),直接比即可
    val (first, last) = app.scrollRange(opts.size, step)
    clip(0f, top, vw.toFloat(), bottom) {
        for (g in first until last) {
            val name = opts[g].toString()
            val y = top + g * step - app.scrollPx
            optCard(14f, y, (vw - 28).toFloat(), name, g == app.optSel, g == cur)
            val ht = maxOf(top, y); val hb = minOf(bottom, y + Metrics.OPT_ROW_H)
            if (hb > ht) hit(14f, ht, (vw - 14).toFloat(), hb, "op$g",
                onTap = { app.optSel = g; app.optPick(r, g) })
        }
    }
    scrollbar(app, opts.size, step, top, bottom)
    navBar(app)
    topStrip(app)
}

private fun Skin.optCard(x: Float, y: Float, w: Float, name: String,
                         cursor: Boolean, used: Boolean) {
    val h = Metrics.OPT_ROW_H
    if (cursor) {
        rectR(x, y, x + w, y + h, 10f, pal.tint(pal.accent, 0.22f))
        rectR(x, y, x + w, y + h, 10f, outline = pal.accent, width = 2f)
    } else {
        rectR(x, y, x + w, y + h, 10f, pal.panel)
    }
    text(x + 18f, y + h / 2f, clip(I18n.tr(name), 20f, w - 150f), 20f, pal.fg, "lm")
    if (used) text(x + w - 18f, y + h / 2f, I18n.tr("使用中"), 16f, pal.highlight, "rm")
}
