package com.mumu.video

import com.mumu.video.core.Cfg
import com.mumu.video.core.I18n
import com.mumu.video.core.IconStyle
import com.mumu.video.core.Log
import com.mumu.video.core.Store
import com.mumu.video.core.Themes
import com.mumu.video.ui.Metrics
import com.mumu.video.ui.Pad

/**
 * 设置页的数据层:分组定义、取值/改值、生效联动。
 * 分组结构与母体 _setting_groups() 一一对应,只有两处按平台换掉了:
 *   · "屏幕比例" → "界面缩放"(安卓不需要猜分辨率,但小屏机器要能调字号)
 *   · 合盖背光/待机 → 移除(掌机没有霍尔开关,系统自己管休眠)
 */

@Suppress("UNCHECKED_CAST")
fun Map<String, Any?>.optList(key: String): List<Any> = (this[key] as? List<Any>) ?: emptyList()

fun AppState.settingGroups(): List<Map<String, Any?>> = listOf(
    mapOf(
        "key" to "ui", "name" to "界面设置", "icon" to "palette", "rows" to listOf(
            mapOf("key" to "theme_idx", "label" to "主题", "kind" to "cycle",
                  "opts" to Themes.ALL.map { if (I18n.isEn()) it.nameEn else it.name }),
            mapOf("key" to "lang_idx", "label" to "语言", "kind" to "cycle",
                  "opts" to I18n.LANGS),
            mapOf("key" to "ui_scale", "label" to "界面缩放", "kind" to "cycle",
                  "opts" to Cfg.SCALE_NAMES, "desc" to "字和行高整体放大/缩小,立即生效"),
            mapOf("key" to "icon_style", "label" to "桌面图标", "kind" to "cycle",
                  "opts" to Cfg.ICON_STYLE_NAMES,
                  "desc" to "各家启动器画法不同,挑一个在这台机器上好看的"),
            mapOf("key" to "hints", "label" to "按键提示", "kind" to "toggle",
                  "desc" to "顶部显示提示;关闭后该行显示时间/电量"),
            mapOf("key" to "show_fps", "label" to "显示帧率", "kind" to "toggle"),
            mapOf("key" to "__guide", "label" to "使用说明", "kind" to "action"),
            mapOf("key" to "__about", "label" to "关于", "kind" to "action"),
        )
    ),
    mapOf(
        "key" to "play", "name" to "播放设置", "icon" to "play", "rows" to listOf(
            mapOf("key" to "volume", "label" to "音量", "kind" to "cycle",
                  "opts" to Cfg.VOLS.map { "$it" }),
            mapOf("key" to "speed_idx", "label" to "倍速", "kind" to "cycle",
                  "opts" to Cfg.SPEED_NAMES, "desc" to "当前播放立即生效,重启后回到 1x"),
            mapOf("key" to "aspect", "label" to "默认画面比例", "kind" to "cycle",
                  "opts" to Cfg.ASPECT_NAMES),
            mapOf("key" to "auto_next", "label" to "自动下一集", "kind" to "toggle",
                  "desc" to "播完自动播放同目录下一个文件"),
            mapOf("key" to "auto_resume", "label" to "记住播放位置", "kind" to "toggle",
                  "desc" to "下次打开同一文件从上次位置继续"),
            mapOf("key" to "trig_double", "label" to "扳机双击切集", "kind" to "toggle"),
            mapOf("key" to "hwdec", "label" to "解码方式", "kind" to "cycle",
                  "opts" to Cfg.HWDEC_MODES.map { it.second },
                  "desc" to "硬解省电、解 1080p 更稳;软解兼容性最好。切换后需重新选片"),
        )
    ),
    mapOf(
        "key" to "sub", "name" to "字幕设置", "icon" to "subtitle", "rows" to listOf(
            mapOf("key" to "sub_visible", "label" to "字幕显示", "kind" to "toggle"),
            mapOf("key" to "sub_size", "label" to "字幕大小", "kind" to "cycle",
                  "opts" to Cfg.SUB_SIZE_NAMES, "desc" to "改后下一部片子生效"),
            mapOf("key" to "sub_delay_idx", "label" to "字幕延迟", "kind" to "cycle",
                  "opts" to Cfg.SUB_DELAY_NAMES),
            mapOf("key" to "sub_charset_idx", "label" to "字幕编码", "kind" to "cycle",
                  "opts" to Cfg.CHARSET_NAMES, "desc" to "乱码时才需要手动指定"),
        )
    ),
    mapOf(
        "key" to "feat", "name" to "功能设置", "icon" to "sliders", "rows" to listOf(
            mapOf("key" to "keep_screen_on", "label" to "播放时不休眠", "kind" to "toggle"),
            mapOf("key" to "hide_progress", "label" to "隐藏进度条", "kind" to "toggle",
                  "desc" to "隐去全屏播放时底部的细进度条"),
            mapOf("key" to "pad_layout", "label" to "手柄键位", "kind" to "cycle",
                  "opts" to Cfg.PAD_LAYOUTS,
                  "desc" to "Switch/NS 手柄交换 A/B、X/Y"),
            mapOf("key" to "__reset_settings", "label" to "恢复初始设置", "kind" to "action",
                  "desc" to "全部设置恢复默认值,不影响视频和收藏"),
        )
    ),
    mapOf(
        "key" to "scan", "name" to "扫描与缓存", "icon" to "film", "rows" to listOf(
            mapOf("key" to "scan_idx", "label" to "扫描范围", "kind" to "cycle",
                  "opts" to Cfg.SCAN_SCOPES, "desc" to "扫整张卡会慢一些"),
            mapOf("key" to "view_idx", "label" to "视频库视图", "kind" to "cycle",
                  "opts" to Cfg.VIEW_NAMES),
            mapOf("key" to "thumb", "label" to "缩略图", "kind" to "toggle"),
            mapOf("key" to "__rescan", "label" to "重新扫描", "kind" to "action"),
            mapOf("key" to "__clear_thumb", "label" to "清空缩略图缓存", "kind" to "action"),
            mapOf("key" to "__perm", "label" to "存储权限", "kind" to "action",
                  "desc" to "读不到 TF 卡时点这里"),
        )
    ),
    // 设置最外层的“退出程序”(放在分组列表最后, 不进二级菜单)
    mapOf("key" to "__exit_app", "name" to "退出程序", "icon" to "power",
          "rows" to emptyList<Any?>()),
)

fun AppState.currentGroup(): Map<String, Any?> {
    val g = settingGroups()
    return g[setTab.coerceIn(0, g.size - 1)]
}

fun AppState.optCurrent(r: Map<String, Any?>): Int {
    val key = r["key"] as? String ?: return 0
    val opts = r.optList("opts")
    if (opts.isEmpty()) return 0
    return when (key) {
        "theme_idx", "lang_idx", "speed_idx", "sub_size", "sub_delay_idx",
        "pad_layout", "sub_charset_idx", "icon_style" -> int(settings[key], 0).coerceIn(0, opts.size - 1)
        "aspect" -> Cfg.ASPECTS.indexOf(str(settings["aspect"], "keep")).coerceAtLeast(0)
        "hwdec" -> Cfg.HWDEC_MODES.indexOfFirst { it.first == str(settings["hwdec"], "auto") }
            .coerceAtLeast(0)
        "ui_scale" -> Cfg.SCALE_MODES.indexOf(str(settings["ui_scale"], "auto")).coerceAtLeast(0)
        "volume" -> Cfg.VOLS.indexOf(int(settings["volume"], 70)).coerceAtLeast(0)
        "scan_idx", "view_idx" -> int(settings[key], 0).coerceIn(0, opts.size - 1)
        else -> 0
    }
}

fun AppState.setValue(r: Map<String, Any?>): String {
    val key = r["key"] as? String ?: return ""
    if (r["kind"] == "toggle") {
        return I18n.tr(if (bool(settings[key], false)) "开" else "关")
    }
    val opts = r.optList("opts")
    val i = optCurrent(r)
    if (opts.isEmpty()) return ""
    val raw = opts[i].toString()
    return when (key) {
        "volume" -> "$raw%"
        else -> I18n.tr(raw)
    }
}

fun AppState.groupSummary(g: Map<String, Any?>): String {
    val parts = ArrayList<String>()
    for (r in g.optList("rows").take(3)) {
        @Suppress("UNCHECKED_CAST")
        val row = r as? Map<String, Any?> ?: continue
        if (row["kind"] == "action") continue
        val v = setValue(row)
        if (v.isNotEmpty()) parts.add("${I18n.tr(row["label"].toString())} $v")
    }
    return parts.joinToString(" · ")
}

/** A 键落在某一行上:开关翻转 / 进入选项列表 / 执行动作。 */
fun AppState.applyRow(r: Map<String, Any?>?) {
    r ?: return
    when (r["kind"]) {
        "toggle" -> {
            val key = r["key"] as? String ?: return
            val nv = !bool(settings[key], false)
            set(key, nv)
            onSettingChanged(key)
        }
        "action" -> doAction(r["key"] as? String ?: "")
        else -> {
            // optCurrent 是全局序号;连续滚动模型下 optSel 直接用全局序号,
            // 进选项页时把列表滚到当前值处(否则当前值可能在屏外)
            val g = optCurrent(r)
            val opts = r.optList("opts")
            setLevel = 2
            panelOpt = r
            optSel = g.coerceIn(0, maxOf(0, opts.size - 1))
            scrollToVisible(optSel, Metrics.OPT_ROW_H + Metrics.SET_GAP, 1)
        }
    }
}

fun AppState.optPick(r: Map<String, Any?>, idx: Int) {
    val key = r["key"] as? String ?: return
    val opts = r.optList("opts")
    if (idx < 0 || idx >= opts.size) return
    when (key) {
        "theme_idx" -> set("theme_idx", idx)
        "lang_idx" -> {
            set("lang_idx", idx)
            I18n.setLang(idx)
        }
        "speed_idx" -> set("speed_idx", idx)
        "pad_layout", "sub_size", "sub_delay_idx", "sub_charset_idx" -> set(key, idx)
        "aspect" -> set("aspect", Cfg.ASPECTS[idx.coerceIn(0, Cfg.ASPECTS.size - 1)])
        "hwdec" -> {
            val mode = Cfg.HWDEC_MODES[idx.coerceIn(0, Cfg.HWDEC_MODES.size - 1)].first
            set("hwdec", mode)
            if (player != null && loaded) toast("解码方式将在下一部生效")
        }
        "ui_scale" -> set("ui_scale", Cfg.SCALE_MODES[idx.coerceIn(0, Cfg.SCALE_MODES.size - 1)])
        "volume" -> set("volume", Cfg.VOLS[idx.coerceIn(0, Cfg.VOLS.size - 1)])
        "scan_idx" -> {
            set("scan_idx", idx)
            toast("已切换扫描范围,去「扫描与缓存 → 重新扫描」")
        }
        "view_idx" -> set("view_idx", idx)
        "icon_style" -> {
            set("icon_style", idx)
            applyIconStyle()
            toast("已切换桌面图标,回桌面看效果")
        }
    }
    onSettingChanged(key)
    setLevel = 1
    // 返回行列表时让当前行可见(不直接把滚动归零 —— 否则选到靠下的行时
    // 光标会跑到屏外,看着像“选中了别的行”;与母体 page_no 还原同一个坑)
    scrollToVisible(setSel, Metrics.SET_ROW_H + Metrics.SET_GAP, 1)
}

/** 改完设置后要把能立即生效的部分推给播放器/界面。 */
fun AppState.onSettingChanged(key: String) {
    when (key) {
        "theme_idx" -> pal.apply(int(settings["theme_idx"], 0))
        "lang_idx" -> {
            I18n.setLang(int(settings["lang_idx"], 0))
            pal.apply(int(settings["theme_idx"], 0))
        }
        "ui_scale" -> rescaleCb?.invoke()
        "volume" -> player?.setVolume(int(settings["volume"], 70))
        "aspect" -> player?.setAspect(str(settings["aspect"], "keep"))
        "sub_visible" -> player?.setSubVisible(bool(settings["sub_visible"], true))
        "sub_delay_idx" -> player?.setSubDelay(
            Cfg.SUB_DELAYS[int(settings["sub_delay_idx"], 3)
                .coerceIn(0, Cfg.SUB_DELAYS.size - 1)])
        "speed_idx" -> {
            // 母体:改设置时立刻下发 _speed_idx 并 set_speed,不用等下一部
            speedIdx = int(settings["speed_idx"], Cfg.SPEED_DEFAULT_IDX)
                .coerceIn(0, Cfg.SPEEDS.size - 1)
            player?.setRate(Cfg.SPEEDS[speedIdx])
            if (loaded) toast("倍速 %s", Cfg.SPEED_NAMES[speedIdx])
        }
        "keep_screen_on" -> keepScreenCb?.invoke(bool(settings["keep_screen_on"], true))
        "hwdec" -> {
            // 解码方式是建库时就定下的参数,只能拆掉重建(下一部生效)
            try {
                player?.release()
            } catch (e: Exception) {
                Log.error("重建播放器失败", e)
            }
            player = null
            loaded = false
            toast("已切换解码方式,重新选片生效")
        }
        "sub_size", "sub_charset_idx" -> {
            // 字幕字号/编码是装载时的媒体选项,改完只能下一部生效
            if (loaded) toast("下一部片子生效")
            Log.log("设置 $key 已保存(下次装载生效)")
        }
        "thumb", "scan_idx" -> Log.log("设置 $key 已保存")
    }
    Store.saveSettings(settings)
}

/** 把设置里的桌面图标样式落回系统(启用对应 activity-alias)。 */
fun AppState.applyIconStyle() {
    IconStyle.apply(ctx, int(settings["icon_style"], 0))
}

fun AppState.doAction(key: String) {
    when (key) {
        "__guide" -> panel = Panel("guide", emptyList(), "使用说明", guideSel)
        "__about" -> panel = Panel("about")
        "__rescan" -> {
            rescanAsync()
            setLevel = 0
        }
        "__clear_thumb" -> {
            val n = library.clearThumbCache()
            toast("已清空 %d 张缩略图", n)
        }
        "__perm" -> permCb?.invoke()
        "__reset_settings" -> askResetSettings()
        "__exit_app" -> askExitApp()
    }
}

/** 恢复初始设置前的确认框(防误触,默认停在“取消”)。 */
fun AppState.askResetSettings() {
    val items = listOf(
        mapOf("label" to I18n.tr("确认恢复(全部设置恢复默认)")),
        mapOf("label" to I18n.tr("取消")),
    )
    panel = Panel(kind = "tracks", items = items, title = "恢复初始设置？",
                  sel = 1, hint = "↑↓ 选择 · A 确认 · B 取消") { idx ->
        panel = null
        if (idx == 0) resetSettings()
    }
}

/** 恢复初始设置:全部设置回默认值并立即生效(不动视频库/收藏/播放记录)。 */
fun AppState.resetSettings() {
    val oldHw = str(settings["hwdec"], "auto")
    settings.clear()
    settings.putAll(Cfg.DEFAULTS)
    Store.saveSettings(settings)
    Log.log("恢复初始设置")
    // 立即生效(与 onSettingChanged 各分支同源)
    I18n.setLang(int(settings["lang_idx"], 0))
    pal.apply(int(settings["theme_idx"], 0))
    rescaleCb?.invoke()
    speedIdx = Cfg.SPEED_DEFAULT_IDX
    player?.setVolume(int(settings["volume"], 70))
    applySettingsToPlayer()
    keepScreenCb?.invoke(bool(settings["keep_screen_on"], true))
    // 解码方式变了:拆掉播放器,与选项切换一致(重新选片生效)
    if (str(settings["hwdec"], "auto") != oldHw) {
        try {
            player?.release()
        } catch (e: Exception) {
            Log.error("释放播放器失败", e)
        }
        player = null
        loaded = false
        toast("已恢复初始设置,重新选片生效")
    } else {
        toast("已恢复初始设置")
    }
}

/**
 * 系统层的「XBOX/NS 风格手柄」开关(安伯尼克固件 SystemUI 写的 Settings.System.joystick_mode):
 * 0 = NS(Switch) 风格, 1 = XBOX 风格。它会通过内核节点 remapkey_xbox_switch 把内置手柄
 * 上报的键码先按所选风格换好(物理印字 A 就是 BUTTON_A)。没这项设置的设备返回 -1。
 */
fun AppState.sysPadLayout(): Int = try {
    android.provider.Settings.System.getInt(ctx.contentResolver, "joystick_mode", -1)
} catch (e: Exception) {
    -1
}

/**
 * 手柄脸键是否交换 A↔B / X↔Y(让“印着 A 的键 = 确认”)。
 * 设置 pad_layout: 0 自动(按设备识别) / 1 Xbox / 2 Switch;默认 Switch。
 * ⚠ 必须与系统风格联动:固件内置手柄(singleadc-joypad)的键码已经被系统的
 *   「XBOX/NS 风格手柄」开关接过一次;系统风格 = 手柄印字风格时“印 A 就是 A”,
 *   软件再换一次反而成 Xbox 了(用户实测:系统 Switch + 软件 Switch → Xbox)。
 *   所以对内置手柄:只有「系统风格 ≠ 本设置」才需要软件补偿交换。
 *   外接蓝牙/USB 手柄不跑内核 remapkey,仍按本设置原语义。
 */
fun AppState.padSwap(dev: android.view.InputDevice?): Boolean {
    val sysRaw = sysPadLayout()
    val sys = if (Pad.isBuiltinPad(dev)) sysRaw else -1
    val swap = when (int(settings["pad_layout"], 2)) {
        2 -> if (sys >= 0) sys == 1 else true
        1 -> if (sys >= 0) sys == 0 else false
        else -> if (sys >= 0) sys == 1 else Pad.isNintendoDevice(dev)
    }
    // 设备/系统风格/设置变化时留一条现场,方便 logcat 核对按键布局
    val sig = "${dev?.name}|${dev?.vendorId}|$sysRaw|${settings["pad_layout"]}|$swap"
    if (sig != padLogSig) {
        padLogSig = sig
        Log.log("手柄布局 dev=${dev?.name}(v=${dev?.vendorId}) 系统风格=$sysRaw 设置=${settings["pad_layout"]} 交换=$swap")
    }
    return swap
}

private var padLogSig = ""

/** 把 Pad 归一化的键名按手柄布局换算(NS 交换脸键; 其它原样)。 */
fun AppState.padKeyName(name: String, dev: android.view.InputDevice?): String =
    if (padSwap(dev)) Pad.swapFace(name) else name

/** 退出程序前的确认框(防误触,默认停在“取消”)。 */
fun AppState.askExitApp() {
    val items = listOf(
        mapOf("label" to I18n.tr("确认退出")),
        mapOf("label" to I18n.tr("取消")),
    )
    panel = Panel(kind = "tracks", items = items, title = "退出程序？",
                  sel = 1, hint = "↑↓ 选择 · A 确认 · B 取消") { idx ->
        panel = null
        if (idx == 0) exitApp()
    }
}

/** 设置里确认退出: 请求 Activity finish → onDestroy 里 app.quit() 保存/释放。 */
fun AppState.exitApp() {
    quitRequested = true
    exitCb?.invoke()
}