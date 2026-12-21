package com.mumu.video.core

import android.content.Context
import java.io.File

/**
 * 集中配置:版本、路径、格式表、默认设置。
 *
 * 与 h700 版的差别只有一处原理性的:母体要"猜"屏幕分辨率(设备上是
 * 640×480~1280×720 不等,靠 board.ini 对照表),安卓直接拿真实屏幕,
 * 所以这里没有 RESOLUTIONS/BOARD_RES,取而代之的是"界面缩放"一档。
 * 布局仍然全部按虚拟宽高相对计算 —— 基准高度固定 480,和母体同源。
 */
object Cfg {
    const val APP_NAME = "MuMu Video"   // 显示名(启动页/关于页);包名、APK 文件名仍无空格

    /** 版本号：0.3.3a（三端统一）。 */
    const val VERSION = "0.3.3a"

    /** 横屏布局基准高度(虚拟像素)。所有尺寸常量都是相对它的 720×480 原值。 */
    const val BASE_H = 480f

    /** 竖屏布局基准宽度(虚拟像素)。竖屏以宽为短边,高按比例延伸(480×~853 起)。 */
    const val BASE_W = 480f

    const val MAX_ELEM = 9

    // ---- 主流视频格式(与母体同一张表:libVLC 全都吃得下) ----
    val VIDEO_EXTS = setOf(
        ".mp4", ".mkv", ".avi", ".mov", ".flv", ".f4v", ".wmv", ".asf",
        ".ts", ".mts", ".m2ts", ".vob", ".mpg", ".mpeg", ".m4v", ".mpe",
        ".webm", ".rm", ".rmvb", ".3gp", ".3g2", ".ogv", ".ogg", ".divx",
        ".xvid", ".mp2", ".mpv", ".qt", ".nsv", ".sty", ".mxf",
    )
    val SUB_EXTS = setOf(
        ".srt", ".ass", ".ssa", ".sub", ".smi", ".idx", ".vtt", ".psb", ".ssb", ".usf",
    )
    val SUB_DIR_NAMES = listOf(
        "subs", "Subs", "SUBS", "subtitles", "Subtitles", "SUBTITLES", "sub", "Sub",
        "caption", "Caption",
    )
    // 扫描时跳过的目录:系统/模拟器/别的 App 的地盘,不是我们的视频
    val SKIP_DIR_NAMES = setOf(
        "android", "data", "obb", "roms", "save", "saves", "states", "bezels", "bios",
        "thumbnails", ".config", "system volume information", "emulators", "ports",
        "retroarch", "ruffle", "steam", "wine", "tmp", "cache", "logs", "tombstones",
        "mu_music", "mu_video", "imgs", "themes", "music", "ringtone", "notifications",
        "alarms", "pictures", "download_tmp", "lost+found", "miui", "whatsapp",
    )

    val SPEEDS = doubleArrayOf(0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
    val SPEED_NAMES = SPEEDS.map { "%.2gx".format(it) }
    const val SPEED_DEFAULT_IDX = 2

    val ASPECTS = listOf("keep", "fill", "stretch", "16:9", "4:3")
    val ASPECT_NAMES = listOf("保持原比例", "铺满裁边", "拉伸填满", "16:9", "4:3")

    val SUB_SIZES = intArrayOf(60, 80, 100, 130, 170)
    val SUB_SIZE_NAMES = listOf("小", "默认", "大", "特大", "超大")
    val SUB_DELAYS = doubleArrayOf(-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)
    val SUB_DELAY_NAMES = SUB_DELAYS.map { if (it == 0.0) "不同步" else "%+.1f 秒".format(it) }
    val CHARSETS = listOf("auto", "gbk", "big5", "utf-8", "shift_jis", "iso-8859-1")
    val CHARSET_NAMES = listOf("自动", "GBK 简体", "Big5 繁体", "UTF-8", "日文", "西欧")

    val SCAN_SCOPES = listOf("只扫常见目录", "扫整张卡")
    /** 手柄脸键键位: 自动(按设备识别 NS) / Xbox / Switch。默认 Switch(掌机多为 NS 布局)。 */
    val PAD_LAYOUTS = listOf("自动", "Xbox", "Switch")
    val VIEW_NAMES = listOf("列表", "宫格")

    /** 桌面图标样式(对应 AndroidManifest 里的三个 activity-alias,见 IconStyle.kt)。 */
    val ICON_STYLE_NAMES = listOf("大图形", "小图形", "整图")

    /** 替代母体"屏幕比例"的那一档:掌机屏幕物理尺寸/dpi 差异大,给个手动缩放。 */
    val SCALE_MODES = listOf("auto", "small", "normal", "large")
    val SCALE_NAMES = listOf("自动", "紧凑", "标准", "宽松")

    /** 解码方式:安卓上 auto/hw 都走 MediaCodec 硬解,no 走 ffmpeg 软解。 */
    val HWDEC_MODES = listOf("auto" to "自动", "hw" to "硬解", "no" to "软解")

    val VOLS = intArrayOf(0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130)

    val DEFAULTS: Map<String, Any> = linkedMapOf(
        "theme_idx" to 0,
        "lang_idx" to 0,
        "ui_scale" to "auto",
        "hints" to false,
        "volume" to 70,
        "keep_screen_on" to true,
        "auto_resume" to true,
        "auto_next" to true,
        "aspect" to "keep",
        "sub_visible" to true,
        "sub_size" to 2,
        "sub_delay_idx" to 3,
        "sub_charset_idx" to 0,
        "hwdec" to "auto",
        "speed_idx" to SPEED_DEFAULT_IDX,
        "trig_double" to true,
        "scan_idx" to 0,
        "view_idx" to 1,
        "thumb" to true,
        "hide_progress" to false,
        "show_fps" to false,
        "pad_layout" to 2,
        "icon_style" to 0,
    )

    // ---- 运行时目录(init() 之后才有值) ----
    lateinit var runtimeDir: File
        private set
    lateinit var thumbDir: File
        private set
    lateinit var logDir: File
        private set
    lateinit var settingsFile: File
        private set
    lateinit var stateFile: File
        private set
    lateinit var favFile: File
        private set
    lateinit var dbFile: File
        private set
    lateinit var logFile: File
        private set
    var externalRoot: File? = null
        private set

    /**
     * QA 用:按指定比例预览布局,不改系统。
     * 往 `/sdcard/Android/data/<包名>/files/sim_size.txt` 写一行 "480x854"
     * 就能在这台机器上看到那种屏幕的排版效果(等比缩放到当前画布内)。
     * 文件不存在时完全无影响。在 onResume 里重读,改完切后台再回来即生效。
     */
    var simSize: Pair<Int, Int>? = null
        private set

    fun loadSimSize(ctx: Context) {
        simSize = null
        try {
            val dir = ctx.getExternalFilesDir(null) ?: return
            val f = File(dir, "sim_size.txt")
            if (!f.isFile) return
            val m = Regex("(\\d+)\\s*x\\s*(\\d+)", RegexOption.IGNORE_CASE)
                .find(f.readText().trim()) ?: return
            val w = m.groupValues[1].toInt()
            val h = m.groupValues[2].toInt()
            if (w in 200..4000 && h in 200..4000) simSize = w to h
        } catch (e: Exception) {
            // 没有外部目录/写保护都无所谓,当作没开
        }
    }

    /**
     * 数据落在应用私有目录:不需要额外权限,卸载即干净。
     * 文件名与母体一致(settings.json / library.json / favorites.json / state.json),
     * 结构也一致,所以从卡上备份目录里手动搬库是可行的。
     */
    fun init(ctx: Context) {
        val base = File(ctx.filesDir, "mu_video")
        runtimeDir = base
        thumbDir = File(base, "cache/thumbs")
        logDir = File(base, "log")
        settingsFile = File(base, "settings.json")
        stateFile = File(base, "state.json")
        favFile = File(base, "favorites.json")
        dbFile = File(base, "library.json")
        logFile = File(logDir, "mu_video.log")
        externalRoot = Storage.primaryDir(ctx)
        listOf(base, thumbDir, logDir).forEach { if (!it.exists()) it.mkdirs() }
        // 建一下外部私有目录,方便 adb 推进 sim_size.txt 做比例验收
        try {
            ctx.getExternalFilesDir(null)?.mkdirs()
        } catch (e: Exception) {
            // 无外部存储的设备忽略
        }
        loadSimSize(ctx)
    }
}
