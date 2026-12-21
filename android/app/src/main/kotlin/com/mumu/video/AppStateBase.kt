package com.mumu.video

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.BatteryManager
import android.os.Build
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.mumu.video.core.Cfg
import com.mumu.video.core.Group
import com.mumu.video.core.I18n
import com.mumu.video.core.Log
import com.mumu.video.core.Palette
import com.mumu.video.core.Storage
import com.mumu.video.core.Store
import com.mumu.video.core.Video
import com.mumu.video.core.VideoLibrary
import com.mumu.video.core.VlcPlayer
import com.mumu.video.core.fmtTime
import com.mumu.video.ui.Metrics
import com.mumu.video.ui.Skin
import org.json.JSONObject

/** 页面常量,与母体 PAGE_LIBRARY/PAGE_PLAYER/PAGE_SETTINGS 同序。 */
const val PAGE_LIBRARY = 0
const val PAGE_PLAYER = 1
const val PAGE_SETTINGS = 2
const val PAGE_LABELS_COUNT = 3

const val LEVEL_ROOT = 0
const val LEVEL_FOLDER = 1

/** 全屏控件层那八个按钮(顺序即焦点顺序)。 */
val FS_CTRL = listOf("prev", "play", "next", "sub", "audio", "fav", "rotate", "window")
val FS_ICONS = mapOf("prev" to "prev", "play" to "play", "next" to "next",
                     "sub" to "subtitle", "audio" to "audio", "fav" to "heart",
                     "rotate" to "rotate", "window" to "fullscreen")
val FS_LABELS = listOf("上一集", "播放/暂停", "下一集", "字幕", "音轨", "收藏", "切换方向", "回小窗")

const val SEEK_STEP = 10f
const val VOL_STEP = 5
const val BRIGHT_STEP = 10f
const val FF_DELAY = 0.5f
const val FF_MAX_STEP = 120f
const val FF_RATE = 1.3f
const val FF_INTERVAL_MIN = 0.12f
const val FF_INTERVAL0 = 0.35f
const val TOGGLE_DEBOUNCE = 0.35f
const val TRIG_DBL_WINDOW = 1.0f
/** 全屏画面双击判定窗口(秒)。0.35s 对触摸太短,抬手稍慢就凑不成双击。 */
const val FS_DBL_WINDOW = 0.55f
const val CTRL_HIDE_AFTER = 3.5f

/** 启动页停留时长(秒,任意键/触摸可跳过)。 */
const val SPLASH_HOLD = 1.6

/** 弹层:使用说明 / 关于 / 轨道面板。 */
class Panel(var kind: String = "", var items: List<Map<String, Any?>> = emptyList(),
            var title: String = "", var sel: Int = 0, var hint: String = "",
            var onPick: ((Int) -> Unit)? = null)

/**
 * 应用状态机 —— h700/ui/app.py 里那个 App 类的安卓对应物。
 *
 * 刻意保持"一个可变对象 + 每帧读它"的模型(而不是把每个字段包成 State):
 * 界面是整屏自绘、每帧重画的,细粒度重组在这里没有收益,反而会让移植时
 * 两边代码对不上。真正需要跨帧的东西都集中在这一处,方便对着母体核。
 */
class AppState(val ctx: Context) {
    val pal = Palette()
    var m: Metrics = Metrics.of(1280, 720, "auto", 320)
    var skin: Skin = Skin(m, pal)

    val settings: MutableMap<String, Any?> = Store.loadSettings()
    val library = VideoLibrary(ctx)
    var player: VlcPlayer? = null
    var playerErr = ""

    // ---- 启动页 ----
    /** 冷启动时展示启动页(SPLASH_HOLD 秒后自动结束,任意键/触摸跳过)。 */
    var splash = true
    private var bootAt = 0.0
    /** 启动页结束(到点或被跳过)时通知一次:Activity 借此把窗口底色从红换成黑。 */
    var splashDoneCb: (() -> Unit)? = null
    fun skipSplash() {
        if (!splash) return
        splash = false
        splashDoneCb?.invoke()
    }

    private var splashLogoTried = false
    private var splashLogoBmp: Bitmap? = null
    /** 启动页 logo(应用图标);解码失败返回 null,由渲染层退回矢量图标。 */
    fun splashLogo(): Bitmap? {
        if (!splashLogoTried) {
            splashLogoTried = true
            splashLogoBmp = try {
                // 用 drawable-nodpi 的 512px 大图:启动页要画 200 虚拟像素,
                // 按 dpi 分桶的 ic_brand 在低密度屏上只有 72px(hdpi),放大就糊。
                // 不用 ic_launcher:它在 API 26+ 会被 mipmap-anydpi-v26 的
                // 自适应图标 XML 接管,decodeResource 返回 null。
                BitmapFactory.decodeResource(ctx.resources, R.drawable.ic_splash)
            } catch (e: Exception) {
                null
            }
        }
        return splashLogoBmp
    }

    // ---- 页面 ----
    var page = PAGE_PLAYER
    var level = LEVEL_ROOT
    var rowSel = 0
    /** 列表连续滚动偏移(虚拟像素);视频库/设置页共用,切页/换层时复位。 */
    var scrollPx = 0f
    var curGroup = "__all__"
    var focusNav = false
    var navSel = PAGE_PLAYER

    var setTab = 0
    var setLevel = 0
    var setSel = 0
    var optSel = 0
    var panelOpt: Map<String, Any?>? = null
    var panel: Panel? = null
    var guideSel = 0

    // ---- 播放 ----
    var video: Video? = null
    val queue = ArrayList<Video>()
    var queueIdx = -1
    var loaded = false
    var playing = false
    var fullscreen = false
    var pos = 0.0
    var dur = 0.0
    var speedIdx = Cfg.SPEED_DEFAULT_IDX
    var focusArea = "video"
    var queueSel = 0
    /**
     * 小窗播放列表的手动滚动首行索引;-1 = 自动跟随当前集。
     * 下面三项由 renderQueuePanel 每帧回写,手势层拿它们把手像素换算成行。
     */
    var queueTop = -1
    var queueAutoTop = 0
    var queueVisibleRows = 0
    var queueItemCount = 0
    private var queueDragTop0 = 0
    var fsFocus = -2                 // -2=无焦点 -1=进度条 0..n=按钮
    var ctrlUntil = 0.0
    /** 画面区几何(渲染时回写),MainActivity 拿它摆 SurfaceView。 */
    val box = com.mumu.video.ui.VideoBox()

    /**
     * 画面框/虚拟度量的版本号。PlayerSurface 在组合阶段读它。
     */
    var boxRev by mutableStateOf(0)
        private set

    /**
     * 把 box / 度量 / 旋转的变化发布成快照状态。**必须在 withFrameNanos 的回调里调
     * (帧的动画阶段),绝不能在 Canvas 绘制块里写** —— draw 阶段写 snapshot state
     * 不会让读它的其它控件重组,结果 PlayerSurface 永远停在首次组合时的 0×0:
     * Canvas 已经在正确位置留了透明洞,而画面层仍是 0×0,洞透出来的是窗口底色
     * (真机表现:有声音没图像,顶部一块砖红)。
     */
    private var pubX = -1f
    private var pubY = -1f
    private var pubW = -1f
    private var pubH = -1f
    private var pubFs = false
    private var pubScale = -1f
    private var pubRot = false
    private var pubPW = -1
    private var pubPH = -1

    fun publishBox() {
        if (box.x == pubX && box.y == pubY && box.w == pubW && box.h == pubH &&
            box.fullscreen == pubFs && m.scale == pubScale && rot90 == pubRot &&
            physW == pubPW && physH == pubPH) return
        pubX = box.x; pubY = box.y; pubW = box.w; pubH = box.h
        pubFs = box.fullscreen; pubScale = m.scale; pubRot = rot90
        pubPW = physW; pubPH = physH
        boxRev++
    }

    /**
     * 应用内旋转(仅全屏用):不依赖系统旋转,整幅 UI 与视频内容一起顺时针转 90°。
     * rot90=true 时逻辑屏幕 = 物理屏幕转置(Metrics 用交换后的宽高算)。
     */
    var rot90 = false
        private set

    /**
     * 画面层被 TextureView↔SurfaceView 切过(应用内旋转)。切过后 MediaCodec 容易
     * 认死旧 surface:暂停再继续只剩声音 —— 这种状态下 resume 走重载路径(reloadCurrentAt)。
     */
    private var surfaceRestless = false

    /** 物理画布像素(绘制块每帧回写);全屏自转时 SurfaceView 要铺满整个物理窗口。 */
    var physW = 0
    var physH = 0

    /** 旋转重载后要接回去的轨道(重载会回到默认轨)。 */
    private var pendingSub: Int? = null
    private var pendingAudio: Int? = null
    var toastMsg = ""
    var toastUntil = 0.0
    var seekOsd: Quad? = null
    var seekFrom = 0.0
    var subs: List<com.mumu.video.core.Track> = emptyList()
    var auds: List<com.mumu.video.core.Track> = emptyList()
    var lastErr = ""
    var pendingVideo: String? = null
    private var pendingPos = 0.0
    private val pendingQueue = ArrayList<String>()

    /**
     * 画面宿主(SurfaceView 容器)。
     * ⚠ 不能靠 AndroidView.update 的时机来挂:Root 不再每帧重组后 update
     *   可能永不触发;而且"启动不自动播"后 player 是后创建的。
     *   所以两边都主动绑定:UI 建好 View 时 bindHost(),player 建好时 attach。
     */
    var vlcHost: org.videolan.libvlc.util.VLCVideoLayout? = null
        private set

    fun bindHost(host: org.videolan.libvlc.util.VLCVideoLayout) {
        vlcHost = host
        try {
            // 应用内旋转:转 View。TextureView 模式生效(自转时切过去),SurfaceView 模式无影响
            host.rotation = if (rot90) 90f else 0f
            // attach 必须无条件做:attachViews 的职责是**创建**那个画面 SurfaceView,
            // 不挂它画面层就永远不存在(表现:有声音没图像)。
            player?.attach(host)
            // ⚠ 但 refreshSurfaces 只能在尺寸真了之后调:libVLC 的
            //   VideoHelper.updateVideoSurfaces() 在 getWidth()==0 时走的是
            //   setVideoSurface(null, 0, 0) —— 不是"暂不挂",而是把已有表面反过来
            //   清掉(日志 "Invalid surface size"),vout 建不起来 → 媒体停在
            //   "已解析但没播"(time=-1),连音频也不输出。
            if (host.width <= 0 || host.height <= 0) return
            player?.refreshSurfaces()
            // 装载那一刻表面还是 0×0 → 当时那次 play() 白打了。现在表面真了,
            // 立刻补一次把它拉起来(这种状态下本来就没播出去,不丢位置)。
            if (startPending) {
                startPending = false
                Log.log("表面就绪(${host.width}x${host.height}),补起播")
                player?.play()
            }
        } catch (e: Exception) {
            Log.error("绑画面宿主失败", e)
        }
    }

    /** 画面层是否已经有真实尺寸(能不能挂表面)。 */
    private fun surfaceReady(): Boolean =
        vlcHost?.let { it.width > 0 && it.height > 0 } == true

    /**
     * Compose 改了画面框尺寸(小窗↔全屏、以及最重要的 0×0→实)时调。
     * 走 bindHost 重新挂一次:它自己会区分"attach 无条件做"与"refresh 只在有尺寸时做"。
     */
    fun onVideoSizeChanged(w: Int = 0, h: Int = 0) {
        if (w != lastHostPx || h != lastHostPx2) {
            lastHostPx = w; lastHostPx2 = h
            Log.log("画面层尺寸 ${w}x${h} (view ${vlcHost?.width}x${vlcHost?.height})")
        }
        vlcHost?.let { bindHost(it) }
    }

    private var lastHostPx = -1
    private var lastHostPx2 = -1

    /** 切后台回来:surface 销毁时 libvlc 已解绑画面,需要重挂。 */
    fun reattachVideo() {
        player?.reattach()
    }

    /**
     * 播放器事件队列。
     * ⚠ VLC 的回调跑在它自己的事件线程里,在里面再调播放器方法
     *   (取轨道 / 切下一集)会自锁 —— 所以只入队,统一在 onFrame 里消费。
     */
    private val events = java.util.concurrent.ConcurrentLinkedQueue<String>()
    private var eofFired = false

    // 长按方向键连续快进
    var ffDir: String? = null
    var ffT0 = 0.0
    var ffLast = 0.0

    // 扳机双击切集
    val trigAt = HashMap<String, Double>()

    // 亮度(0..1,-1 表示跟随系统)
    var brightness = -1f
    var gamepad = false
    var battery = -1
    var charging = false
    var netOn = true
    var fps = 0f

    private var lastFrameNanos = 0L
    private var fpsCount = 0
    private var fpsT = 0.0
    private var stateT = 0.0
    private var lastBeat = 0.0
    private var batT = 0.0
    private var loadAt = 0.0
    private var lastToggle = 0.0
    /** 起播看门狗计数(见 onFrame 里的注释)。 */
    private var stuckKicks = 0
    private var stuckAt = 0.0
    private var loadStartAt = 0.0
    /**
     * 装载时刻。单独一个字段而不是复用 loadAt:loadAt 会被下面"起播后补探轨道"
     * 每 1.5s 重置一次,复用会让看门狗的 t-loadAt>1.5 永远不成立(真机实负:
     * 看门狗一次都没触发过)。
     */
    private var startAt = 0.0
    /** 装载时画面层还是 0×0 → 等表面就绪后补一次 play()。 */
    private var startPending = false

    /** 四元组:累计秒/消失时刻/本次时刻/目标位置。 */
    data class Quad(val acc: Float, val until: Double, val t0: Double, val target: Double)

    init {
        bootAt = now()
        I18n.setLang(int(settings["lang_idx"], 0))
        pal.apply(int(settings["theme_idx"], 0))
        Storage.refresh(ctx)
        // 启动先异步扫一次:扫描要遍历整张卡,不能挡首帧
        Thread { scanNow() }.start()
        restoreState()
    }

    fun startPlayer() {
        if (player != null) return
        val p = VlcPlayer(ctx, int(settings["volume"], 70),
                          str(settings["hwdec"], "auto"))
        p.bindSettings(settings)
        p.textureMode = rot90     // 自转期间重建播放器也要用可旋转的 TextureView
        val (ok, info) = p.start()
        if (!ok) {
            playerErr = info
            Log.error("播放后端启动失败: $info")
            return
        }
        p.listener = { what -> onPlayerEvent(what) }
        player = p
        // 宿主已存在就立即挂上(启动不自动播时,player 是后建的,不能等 update)。
        // 走 bindHost 而不是直接 attach:它带 0×0 保护。
        try {
            vlcHost?.let { bindHost(it) }
        } catch (e: Exception) {
            Log.error("挂载画面失败", e)
        }
        Log.log("播放后端=libVLC 解码方式=${settings["hwdec"]}")
    }

    private fun onPlayerEvent(what: String) {
        events.add(what)
    }

    /** 消费播放器事件:全部在主线程帧循环里跑。 */
    private fun drainEvents() {
        while (true) {
            val ev = events.poll() ?: break
            when (ev) {
                "playing" -> {
                    playing = true
                    loaded = true
                    startPending = false
                    stuckKicks = 0
                    refreshTracks()
                }
                "paused" -> playing = false
                "error" -> lastErr = "播放失败"
                "tracks" -> refreshTracks()
                "end" -> if (!eofFired) { eofFired = true; onFinished() }
            }
        }
    }

    // ---- 工具 ----
    fun now(): Double = SystemClock.elapsedRealtime() / 1000.0

    fun int(v: Any?, d: Int): Int = when (v) {
        is Int -> v
        is Number -> v.toInt()
        is String -> v.toIntOrNull() ?: d
        else -> d
    }

    fun bool(v: Any?, d: Boolean): Boolean = when (v) {
        is Boolean -> v
        is Number -> v.toInt() != 0
        is String -> v == "true" || v == "1"
        else -> d
    }

    fun str(v: Any?, d: String): String = v as? String ?: d

    fun toast(msg: String, vararg args: Any?) = toastFor(2.0, msg, *args)

    fun toastFor(dur: Double, msg: String, vararg args: Any?) {
        toastMsg = if (args.isEmpty()) I18n.tr(msg) else I18n.tr(msg, *args)
        toastUntil = now() + dur
    }

    fun set(key: String, value: Any?) {
        settings[key] = value
        Store.saveSettings(settings)
    }

    // ---- 扫描 ----
    var dirty = true

    /**
     * 本帧画面上缺缩略图的路径(渲染时回写)。
     *
     * ⚠ 不在渲染处直接排生成任务:抽一帧要几百 ms,一屏十几行×每帧一次
     *   = 滚动全程后台线程都在 MMR 上转,把 CPU 吃光,前台就掉帧。
     *   改成"可见集合稳定 300ms 才按可见顺序排一次",滚动途中不生成。
     */
    val thumbWanted = ArrayList<String>()
    private var thumbWantedSig = ""
    private var thumbSettleAt = 0.0

    /** 每帧绘制开头清一次,让渲染处往里塞。 */
    fun beginThumbCollect() { thumbWanted.clear() }

    private fun settleThumbs(t: Double) {
        if (thumbWanted.isEmpty()) { thumbWantedSig = ""; return }
        // 签名只取数量+首尾:可见窗口一变就够察觉,又不用每帧拼整串路径
        val sig = "${thumbWanted.size}:${thumbWanted.firstOrNull()}:${thumbWanted.lastOrNull()}"
        if (sig != thumbWantedSig) {
            thumbWantedSig = sig
            thumbSettleAt = t + 0.30
            return
        }
        if (t < thumbSettleAt) return
        library.queueThumbs(ArrayList(thumbWanted))
    }

    /** 后台重扫。扫完把提示打出来,界面靠帧循环自然刷新。 */
    fun rescanAsync() {
        toast("开始扫描…")
        Thread {
            scanNow()
            toastFor(2.5, "扫描完成 %d 个视频", library.count())
        }.start()
    }

    fun scanNow() {
        val full = int(settings["scan_idx"], 0) == 1
        library.scan(full)
        // 扫描完成后才能把上次退出时那部找回来。
        // ⚠ 只恢复"小窗待命"(视频/队列/进度),**不自动开播** ——
        //   母体 _restore_state 也是 _loaded=False/_playing=False;开机就出声很吓人。
        pendingVideo?.let { path ->
            pendingVideo = null
            val v = library.findByPath(path) ?: return@let
            video = v
            if (queue.isEmpty()) {
                queue.addAll(restoreQueue(path, v))
            }
            queueIdx = queue.indexOfFirst { it.path == path }.coerceAtLeast(0)
            queueSel = queueIdx
            pos = pendingPos
            dur = if (v.dur > 0) v.dur else 0.0
            loaded = false
            playing = false
            fullscreen = false
            Log.log("恢复上次影片 ${v.name} 位置=${"%.1f".format(pos)}s(未自动播放)")
        }
        dirty = true
    }

    private fun restoreQueue(path: String, v: Video): List<Video> {
        // 优先用存档里的队列(可能跨目录),队内路径已不在库里的丢掉
        if (pendingQueue.isNotEmpty()) {
            val items = pendingQueue.mapNotNull { library.findByPath(it) }
            if (items.any { it.path == path }) return items
        }
        val sib = library.videosOf(v.folder)
        return if (sib.isNotEmpty()) sib else listOf(v)
    }

    // ---- 状态恢复 ----
    private fun restoreState() {
        val o = Store.loadState() ?: return
        // 启动一律落在中间的"播放"页 + 小窗模式 + 不自动播(等用户操作)。
        // 不按 state.json 恢复上次页面:上次停在设置/视频库的话,启动就会跑那里去
        // (用户确认过要的就是"启动后打开中间的播放页"这个行为)。
        // 队列/断点/所在分组照旧恢复,所以进播放页就能看到上次那部片子。
        page = PAGE_PLAYER
        fullscreen = false
        level = o.optInt("level", LEVEL_ROOT)
        curGroup = o.optString("group", "__all__")
        pendingPos = o.optDouble("pos", 0.0)
        o.optJSONArray("queue")?.let { a ->
            for (i in 0 until a.length()) pendingQueue.add(a.optString(i))
        }
        val path = o.optString("video", "")
        if (path.isNotEmpty()) pendingVideo = path
        Log.log("启动进播放页 分组=$curGroup 待恢复=${pendingVideo?.takeLast(24)}")
    }

    fun saveState() {
        val o = JSONObject()
        o.put("page", page)
        o.put("level", level)
        o.put("group", curGroup)
        video?.let {
            o.put("video", it.path)
            o.put("pos", Math.round(pos * 10.0) / 10.0)
            o.put("dur", Math.round(dur * 10.0) / 10.0)
        }
        o.put("queueIdx", queueIdx)
        if (queue.isNotEmpty()) {
            val a = org.json.JSONArray()
            queue.take(400).forEach { a.put(it.path) }
            o.put("queue", a)
        }
        Store.saveState(o)
    }

    // ---- 分组与列表 ----
    fun groups(): List<Group> = library.folderGroups()

    fun rows(): List<Any> = when (level) {
        LEVEL_ROOT -> groups()
        else -> library.videosOf(curGroup)
    }

    fun groupTitle(): String = when (curGroup) {
        "__all__" -> "全部视频"
        "__fav__" -> "我的收藏"
        "__recent__" -> "最近播放"
        else -> curGroup.trimEnd('/', java.io.File.separatorChar)
            .substringAfterLast(java.io.File.separatorChar).ifEmpty { curGroup }
    }

    fun isGrid(): Boolean = int(settings["view_idx"], 1) == 1

    data class Grid(val cols: Int, val gap: Float, val cw: Float, val ch: Float)

    fun gridDims(w: Float): Grid {
        val cols = if (w >= 1000f) 4 else if (w >= 620f) 3 else 2
        val gap = 10f
        val cw = (w - gap * (cols + 1)) / cols
        return Grid(cols, gap, cw, cw * 9f / 16f)
    }

    // ---------- 连续滚动模型(视频库 + 设置页共用) ----------
    // 旧版列表按"整页"翻,手指上下拖一下整屏换页,看着不像滚动。改成:
    // 列表是一个起点为 scrollPx、可视高为 viewportH 的连续窗口,拖动直接改
    // scrollPx(逐帧重画时行 y = top + i*step - scrollPx);光标是绝对序号,
    // 移动时自动滚到可见。宫格以"行"为单位滚(一行 = 若干个 item)。

    /** 内容区上下边界(虚拟像素)。 */
    fun viewportTop(): Float = Metrics.HINT_H + Metrics.TOPBAR_H + 6f
    fun viewportBottom(): Float = (m.vh - Metrics.NAV_H - 10).toFloat()
    fun viewportH(): Float = (viewportBottom() - viewportTop()).coerceAtLeast(1f)

    /** 宫格一行(缩略图 + 片名)的步进。 */
    fun gridStep(d: Grid): Float = d.ch + 26f + d.gap

    /** 当前页/层对应的行步进(必须与各渲染处一致)。 */
    fun currentStep(): Float = when {
        page == PAGE_SETTINGS -> when (setLevel) {
            0 -> Metrics.GROUP_ROW_H + Metrics.SET_GAP
            1 -> Metrics.SET_ROW_H + Metrics.SET_GAP
            else -> Metrics.OPT_ROW_H + Metrics.SET_GAP
        }
        page == PAGE_LIBRARY && level == LEVEL_FOLDER ->
            if (isGrid() && bool(settings["thumb"], true)) gridStep(gridDims(m.vw.toFloat()))
            else Metrics.VIDEO_ROW_H + 4f
        else -> Metrics.GROUP_ROW_H + Metrics.SET_GAP
    }

    /** 当前页每行几个 item(宫格 >1,其余为 1)。 */
    fun currentCols(): Int =
        if (page == PAGE_LIBRARY && level == LEVEL_FOLDER && isGrid() && bool(settings["thumb"], true))
            gridDims(m.vw.toFloat()).cols else 1

    /** 当前页要展示的条目列表(视频库分组/目录、设置三层)。 */
    fun currentRows(): List<Any> = when {
        page == PAGE_SETTINGS -> when (setLevel) {
            0 -> settingGroups()
            1 -> currentGroup().optList("rows")
            else -> panelOpt?.optList("opts") ?: emptyList()
        }
        page == PAGE_LIBRARY && level == LEVEL_FOLDER -> library.videosOf(curGroup)
        else -> groups()
    }

    /** 把绝对序号写入当前页/层对应的光标字段。 */
    fun setSelField(v: Int) {
        when {
            page == PAGE_SETTINGS && setLevel == 2 -> optSel = v
            page == PAGE_SETTINGS -> setSel = v
            else -> rowSel = v
        }
    }

    /** 当前页/层的光标绝对序号。 */
    fun selAbs(): Int = when {
        page == PAGE_SETTINGS && setLevel == 2 -> optSel
        page == PAGE_SETTINGS -> setSel
        else -> rowSel
    }

    fun scrollToVisible(index: Int, step: Float, cols: Int) {
        val unit = if (cols > 1) index / cols else index
        val y = unit * step
        if (y < scrollPx) scrollPx = y
        else if (y + step > scrollPx + viewportH()) scrollPx = y + step - viewportH()
    }

    /** 按总 item 数把滚动钳进合法范围。 */
    fun clampScroll(n: Int, step: Float, cols: Int) {
        val units = if (cols > 1) (n + cols - 1) / cols else n
        val maxScroll = maxOf(0f, units * step - viewportH())
        if (scrollPx < 0f) scrollPx = 0f
        if (scrollPx > maxScroll) scrollPx = maxScroll
    }

    /** 触摸拖动:把 scrollPx 设成"起始 - 手指位移(虚拟像素)"并钳制。 */
    fun setScrollFromDrag(startPx: Float, dyVirtual: Float) {
        scrollPx = startPx - dyVirtual
        clampScroll(currentRows().size, currentStep(), currentCols())
    }

    fun resetScroll() {
        scrollPx = 0f
        queueTop = -1
    }

    /** 可视行区间 [first, last):供渲染处只画落在窗口内的行。 */
    fun scrollRange(n: Int, step: Float): Pair<Int, Int> {
        if (n <= 0) return 0 to 0
        val first = (scrollPx / step).toInt().coerceIn(0, n - 1)
        val vis = (viewportH() / step).toInt() + 2
        return first to minOf(n, first + vis)
    }

    /** 光标 +delta 个 item,并滚到可见(宫格上下传 cols、左右传 1)。 */
    fun moveSel(delta: Int, n: Int, step: Float = currentStep(), cols: Int = currentCols()) {
        if (n <= 0) return
        setSelField((selAbs() + delta).coerceIn(0, n - 1))
        scrollToVisible(selAbs(), step, cols)
        queueThumbs()
    }

    /** 翻"一屏":光标跳约一屏 item(触摸左右滑 / 键盘←→ / L1R1 在列表页用)。 */
    fun turnPage(dir: Int) {
        val n = currentRows().size
        if (n <= 0) return
        val step = currentStep(); val cols = currentCols()
        val jump = maxOf(cols, (viewportH() / step).toInt()) * cols
        setSelField((selAbs() + dir * jump).coerceIn(0, n - 1))
        scrollToVisible(selAbs(), step, cols)
        queueThumbs()
    }

    fun queueThumbs() {
        if (level != LEVEL_FOLDER || !bool(settings["thumb"], true)) return
        val rows = library.videosOf(curGroup)
        if (rows.isEmpty()) return
        val cols = currentCols()
        if (cols > 1) {
            val d = gridDims(m.vw.toFloat()); val gs = gridStep(d)
            val first = (scrollPx / gs).toInt().coerceAtLeast(0)
            val visR = maxOf(1, (viewportH() / gs).toInt()) + 1
            val from = (first * d.cols).coerceAtMost(rows.size)
            val to = ((first + visR) * d.cols).coerceAtMost(rows.size)
            if (to > from) library.queueThumbs(rows.subList(from, to).map { it.path })
        } else {
            val step = currentStep()
            val first = (scrollPx / step).toInt().coerceAtLeast(0)
            val vis = maxOf(1, (viewportH() / step).toInt()) + 1
            val from = first.coerceAtMost(rows.size)
            val to = (first + vis).coerceAtMost(rows.size)
            if (to > from) library.queueThumbs(rows.subList(from, to).map { it.path })
        }
    }

    fun openGroup(g: Group) {
        curGroup = g.key
        level = LEVEL_FOLDER
        rowSel = 0
        resetScroll()
        queueThumbs()
        Log.log("进入分组 ${g.name}(${g.n})")
    }

    fun backToRoot() {
        level = LEVEL_ROOT
        resetScroll()
        rowSel = 0
        // 回库一定不在全屏了:把应用内旋转也收掉
        if (rot90) setRot90(false)
    }

    fun switchPage(dir: Int) {
        goPage(((page + dir) % PAGE_LABELS_COUNT + PAGE_LABELS_COUNT) % PAGE_LABELS_COUNT)
    }

    /**
     * 切到指定页。导航栏点击与 L1/R1 都走这里。
     * 点当前页签 = 回本页顶层(设置退回分组页 / 视频库退回分组页)。
     * 每次切页/回顶层都复位滚动窗口,免得停在半页位置看着像空白。
     */
    fun goPage(i: Int) {
        if (i == page) {
            if (page == PAGE_SETTINGS && setLevel > 0) setLevel = 0
            if (page == PAGE_LIBRARY && level > 0) level = LEVEL_ROOT
            resetScroll()
            rowSel = 0
            setSel = 0
            optSel = 0
            return
        }
        page = ((i % PAGE_LABELS_COUNT) + PAGE_LABELS_COUNT) % PAGE_LABELS_COUNT
        navSel = page
        resetScroll()
        val n = currentRows().size
        setSelField(if (n > 0) minOf(selAbs(), n - 1) else 0)
        showCtrl()
        if (page == PAGE_LIBRARY) queueThumbs()
        // 离开播放页时把全屏里手动锁的方向放开,回到跟随传感器
        if (page != PAGE_PLAYER) {
            if (rot90) setRot90(false)
            autoOrientCb?.invoke()
        }
        Log.log("切页 → ${PAGE_LABELS[page]}")
    }

    fun toggleView() {
        set("view_idx", if (isGrid()) 0 else 1)
        val n = library.videosOf(curGroup).size
        if (n > 0) setSelField(minOf(rowSel, n - 1))
        resetScroll()
        queueThumbs()
        toast("视频库视图 %s", Cfg.VIEW_NAMES[int(settings["view_idx"], 1)])
    }

    // ---------- 播放 ----------
    fun playVideo(v: Video, items: List<Video>? = null, index: Int = 0, fs: Boolean = true) {
        startPlayer()
        val p = player ?: run {
            toast("播放器不可用"); return
        }
        // 换片前先把上一部的位置存下来(母体: pause / 换片 / 播完 / 退出 才写库,
        // 不是每帧写—— 闪存也受不了)
        if (loaded && video != null && video?.path != v.path) {
            savePos()
            Log.log("停止 ${video?.name}")
        }
        video = v
        if (items != null && items.isNotEmpty()) {
            // ⚠ items 可能就是 queue 自己(playCurrent / nextVideo 就是这么传的):
            //   先 clear 再 addAll 会把队列清成空,切集后队列就没了。
            if (items !== queue) {
                queue.clear()
                queue.addAll(items)
            }
            queueIdx = index.coerceIn(0, maxOf(0, queue.size - 1))
        } else {
            val sib = library.videosOf(v.folder)
            if (sib.isNotEmpty()) {
                queue.clear(); queue.addAll(sib)
                queueIdx = maxOf(0, sib.indexOfFirst { it.path == v.path })
            }
        }
        val resume = if (bool(settings["auto_resume"], true)) library.resumeOf(v.path) else 0.0
        p.bindSettings(settings)
        p.setVolume(int(settings["volume"], 70))
        val ok = p.load(v.path, resume)
        loaded = ok
        playing = ok
        fullscreen = fs
        focusArea = "video"
        queueSel = queueIdx
        queueTop = -1
        page = PAGE_PLAYER          // 选片即跳播放页(母体 play_video 里就有这句)
        fsFocus = -2
        pos = resume
        dur = if (v.dur > 0) v.dur else 0.0
        eofFired = false
        events.clear()
        loadAt = now()
        startAt = now()
        stuckKicks = 0
        stuckAt = 0.0
        loadStartAt = resume
        startPending = ok && !surfaceReady()
        if (startPending) Log.log("装载时画面层还没有真实尺寸,等表面就绪再补起播")
        seekOsd = null
        if (ok) {
            // 母体 _play_current 末尾的 _apply_settings_to_player:
            // 音量/倍速/比例/字幕开关/延迟 都在这里下发,不调的话设置里的
            // "默认画面比例""默认倍速""字幕延迟" 起播时全不生效。
            applySettingsToPlayer()
            // ⚠ 小窗里切集画面框不变(boxRev 不自增),PlayerSurface 不会重组,
            //   新解码器输出的 surface 就没人推一把 → 有声无画面。全屏切集之所以
            //   正常,是因为从库页进来时 box 从旧位置变成全屏 → 重组走了
            //   bindHost→refreshSurfaces。这里显式补一次,小窗/全屏都覆盖。
            //   但只能在表面有尺寸时补 —— 0×0 时补等于把表面清掉(见 bindHost)。
            if (surfaceReady()) player?.refreshSurfaces()
            saveState()
            Log.log("播放 ${v.name} 续播=${"%.1f".format(resume)}s")
        } else {
            toast("打不开这个文件")
        }
        showCtrl()
    }

    fun playCurrent() {
        val v = queue.getOrNull(queueIdx) ?: return
        playVideo(v, queue, queueIdx, fullscreen)
    }

    /**
     * 应用内旋转(仅全屏)。系统旋转不支持的屏上由 Activity 调这里。
     * 只是翻一个标记:UI 画布在 RootCanvas 里绕转,画面层(SurfaceView)
     * 在 PlayerSurface 里旋转 90° —— 视频与字幕都在那一个 surface 上,
     * 跟着一起转;不用重建播放器/不丢轨道/不丢进度。
     */
    fun setRot90(on: Boolean) {
        if (rot90 == on) return
        rot90 = on
        boxRev++
        val p = player
        try {
            // 画面层换 TextureView(能跟 View 一起转)/ 换回 SurfaceView。
            // MediaCodec 认死旧 surface,换层后必须重开当前媒体(否则 -38 不出画)。
            p?.switchTexture(on)
            surfaceRestless = true
            vlcHost?.rotation = if (on) 90f else 0f
        } catch (e: Exception) {
            Log.error("切换画面层失败", e)
        }
        val v = video
        if (p != null && v != null && loaded) {
            val ok = reloadCurrentAt(pos, playing)
            Log.log("旋转重载 ${v.name} @${"%.1f".format(pos)}s ok=$ok 层=${if (on) "TextureView" else "SurfaceView"}")
        }
        Log.log("应用内旋转 → ${if (on) "90°" else "0°"}")
    }

    /**
     * 在当前画面层上重新装载当前媒体并回到指定位置。用于:
     *   · 应用内旋转换层(MediaCodec 认死旧 surface,必须重开)
     *   · 换层之后暂停→继续(新解码器仍绑旧 surface → 有声音没画面,只能靠重载重建 vout)
     * 会保留当前音轨/字幕轨(重载后由 refreshTracks 接回)。
     */
    private fun reloadCurrentAt(at: Double, play: Boolean): Boolean {
        val p = player ?: return false
        val v = video ?: return false
        pendingSub = p.currentSub()
        val aid = p.currentAudio()
        pendingAudio = if (aid >= 0) aid else null
        p.bindSettings(settings)
        val ok = p.load(v.path, at, play)
        if (ok) {
            applySettingsToPlayer()
            resetEof()
            loadAt = now()
            startAt = now()
            stuckKicks = 0
            stuckAt = 0.0
            startPending = !surfaceReady()
            if (surfaceReady()) p.refreshSurfaces()
        }
        return ok
    }

    /** 外部 URI 拉起播放(文件管理器“用其他应用打开”)。 */
    fun playUri(ctx: Context, uri: android.net.Uri) {
        startPlayer()
        val p = player ?: return
        p.bindSettings(settings)
        fullscreen = true
        loaded = p.loadUri(uri)
        page = PAGE_PLAYER
        if (loaded) applySettingsToPlayer()
    }

    fun applySettingsToPlayer() {
        val p = player ?: return
        p.bindSettings(settings)
        p.setVolume(int(settings["volume"], 70))
        p.setRate(Cfg.SPEEDS[speedIdx.coerceIn(0, Cfg.SPEEDS.size - 1)])
        p.setAspect(str(settings["aspect"], "keep"))
        p.setSubVisible(bool(settings["sub_visible"], true))
        p.setSubDelay(Cfg.SUB_DELAYS[int(settings["sub_delay_idx"], 3)
            .coerceIn(0, Cfg.SUB_DELAYS.size - 1)])
    }

    fun togglePlay() {
        // 解码方式改过之后 player 会被拆掉重建,这里直接重起后接着放
        if (player == null) {
            startPlayer()
            if (queue.isNotEmpty()) playCurrent()
            return
        }
        val p = player ?: return
        val t = now()
        if (t - lastToggle < TOGGLE_DEBOUNCE) return
        lastToggle = t
        if (!loaded) { if (queue.isNotEmpty()) playCurrent(); return }
        if (playing) {
            p.pause()
            playing = false
            savePos()
            showCtrl()
            if (fullscreen) fsFocus = 1
            Log.log("暂停 @%.1f".format(pos))
        } else {
            if (surfaceRestless && video != null) {
                // 画面层被旋转换过(TextureView↔SurfaceView):普通 play() 的新解码器
                // 仍会绑到旧 surface → 有声无画(真机复现)。重新装载当前媒体(回到
                // 原位置)把 vout 重建在当前层上。
                val ok = reloadCurrentAt(pos, true)
                playing = ok
                if (ok) loaded = true
                fsFocus = -2
                Log.log("继续播放(换层后重载) @%.1f ok=$ok".format(pos))
                if (!ok) toast("恢复播放失败")
            } else {
                p.play()
                playing = true
                fsFocus = -2
                Log.log("继续播放 @%.1f".format(pos))
            }
        }
    }

    /**
     * 全屏里点画面(热区 "fs-tap" 的单击回调)。
     *   · 双击窗口内两下 → 暂停/继续(最先判;成功后清记录,连点三下不会再触发)
     *   · 播放中控件已显示时的单击 → 收起(挂起到窗口过期再执行,见 settleFsTap)
     *   · 其余单击 → 立即唤出控件
     * ⚠ 以前控件显示中的第一下就 hideCtrl + 清记录,双击永远凑不成;而且窗口
     *   只有 0.35s,触摸抬手稍慢就判不成双击 → 暂停极难点出。
     * 热区整屏先登记,上层按钮优先命中,所以落在按钮上的点不会走到这。
     * 暂停时控件恒显(renderFullscreen: !playing || ctrlShown()),不给单点收起。
     */
    private var lastFsTap = 0.0
    private var fsTapPending = false

    fun fsTap() {
        val t = now()
        if (lastFsTap > 0.0 && t - lastFsTap < FS_DBL_WINDOW) {
            lastFsTap = 0.0
            fsTapPending = false
            togglePlay()
            return
        }
        lastFsTap = t
        if (playing && ctrlShown()) {
            // 可能是"单击收起控件",也可能是双击的第一下:先挂起,等窗口过期再收
            fsTapPending = true
            return
        }
        fsTapPending = false
        showCtrl()
    }

    /** 双击窗口过期仍没有第二下:把挂起的单击兑现成"收起控件"。 */
    private fun settleFsTap(t: Double) {
        if (!fsTapPending) return
        if (page != PAGE_PLAYER || !fullscreen) { fsTapPending = false; return }
        if (t - lastFsTap < FS_DBL_WINDOW) return
        fsTapPending = false
        lastFsTap = 0.0
        if (playing && ctrlShown()) hideCtrl()
    }

    /**
     * 切下一集。auto=true 是播完自动续播:队列到尾就停(母体 playlist.next(wrap=not auto)),
     * 不能回绕到第一集循环放;手动切才回绕。
     */
    fun nextVideo(auto: Boolean = false) {
        if (queue.isEmpty()) return
        if (queueIdx + 1 < queue.size) {
            queueIdx += 1
        } else if (auto) {
            playing = false
            Log.log("队列到尾,停止")
            return
        } else {
            queueIdx = 0
        }
        playCurrent()
    }

    fun prevVideo() {
        if (queue.isEmpty()) return
        queueIdx = if (queueIdx - 1 >= 0) queueIdx - 1 else queue.size - 1
        playCurrent()
    }

    fun seekRel(delta: Float) {
        val p = player ?: return
        if (!loaded) return
        val np = (pos + delta).coerceIn(0.0, maxOf(0.0, dur - 0.5))
        seekFrom = pos
        p.seekTo(np)
        pos = np
        // 跳回中间后要允许再次判"播完",否则自动下一集不再触发
        if (dur > 0 && np < dur - 1.0) eofFired = false
        val t = now()
        val acc = (seekOsd?.acc ?: 0f) + delta
        seekOsd = Quad(if (delta > 0) maxOf(0f, acc) else minOf(0f, acc), t + 1.2, t, np)
        markSeek()
        Log.log("seek %+.0fs -> %.1f/%.1f".format(delta, np, dur))
    }

    private fun markSeek() {
        seekOsd?.let { seekOsd = it.copy(until = now() + 1.2) }
    }

    fun startFf(dir: String) {
        ffDir = dir
        ffT0 = now()
        ffLast = 0.0
    }

    fun stopFf() {
        ffDir = null
    }

    /** 手柄方向键自动重复:走加速曲线,不是每跳 10 秒。 */
    fun dirRepeat(dir: String) {
        if (page != PAGE_PLAYER || !loaded) {
            if (dir == "LEFT" || dir == "RIGHT") turnPage(if (dir == "RIGHT") 1 else -1)
            return
        }
        if (fullscreen && playing && (dir == "LEFT" || dir == "RIGHT")) {
            if (ffDir != dir) startFf(dir)
            watchFf(true)
        } else if (!fullscreen) {
            handleKey(dir)
        }
    }

    fun dirUp() {
        stopFf()
    }

    /** 按住方向键不放:越按步进越大(与母体 _watch_ff 同一套曲线)。 */
    fun watchFf(holding: Boolean) {
        val d = ffDir ?: return
        if (!holding) { stopFf(); return }
        val t = now()
        val held = (t - ffT0).toFloat()
        if (held < FF_DELAY) return
        val interval = maxOf(FF_INTERVAL_MIN, FF_INTERVAL0 - (held - FF_DELAY) * 0.12f)
        if (t - ffLast < interval) return
        ffLast = t
        val step = minOf(FF_MAX_STEP, 1f + (held - FF_DELAY) * FF_RATE * 4f)
        seekRel(if (d == "RIGHT") step else -step)
    }

    fun changeVolume(delta: Int) {
        val v = (int(settings["volume"], 70) + delta).coerceIn(0, 130)
        set("volume", v)
        player?.setVolume(v)
        toast("音量 %d%%", v)
    }

    fun cycleSpeed(step: Int = 1) {
        speedIdx = (speedIdx + step).coerceIn(0, Cfg.SPEEDS.size - 1)
        player?.setRate(Cfg.SPEEDS[speedIdx])
        toast("倍速 %s", Cfg.SPEED_NAMES[speedIdx])
    }

    fun cycleAspect() {
        val cur = Cfg.ASPECTS.indexOf(str(settings["aspect"], "keep")).coerceAtLeast(0)
        val next = (cur + 1) % Cfg.ASPECTS.size
        set("aspect", Cfg.ASPECTS[next])
        player?.setAspect(Cfg.ASPECTS[next])
        toast("画面比例 %s", Cfg.ASPECT_NAMES[next])
    }

    fun toggleSub() {
        val on = !bool(settings["sub_visible"], true)
        set("sub_visible", on)
        player?.setSubVisible(on)
        toast("字幕显示 %s", if (on) "开" else "关")
    }

    fun cycleAudio() {
        val list = auds.ifEmpty { player?.audioTracks().orEmpty().also { auds = it } }
        if (list.size < 2) { toast("只有一条音轨"); return }
        val cur = player?.currentAudio() ?: list.first().id
        val i = list.indexOfFirst { it.id == cur }
        val nx = list[(if (i < 0) 1 else i + 1) % list.size]
        player?.selectAudio(nx.id)
        toast("音轨 %s", nx.name.ifEmpty { "#${nx.id}" })
    }

    fun openSubPanel() {
        val list = player?.subTracks().orEmpty()
        subs = list
        val items = ArrayList<Map<String, Any?>>()
        items.add(mapOf("header" to true, "label" to "字幕"))
        items.add(mapOf("label" to "关闭", "id" to -1,
                        "selected" to ((player?.currentSub() ?: -1) < 0)))
        list.forEach { t ->
            items.add(mapOf(
                "label" to t.name.ifEmpty { "字幕 ${t.id}" },
                "id" to t.id,
                "selected" to (t.id == (player?.currentSub() ?: -1))))
        }
        panel = Panel("tracks", items, "字幕", pickIndex(items, player?.currentSub() ?: -1),
            "↑↓ 选择 · A 切换 · B 关闭") { idx -> pickSub(items.getOrNull(idx)?.get("id")) }
    }

    fun openAudioPanel() {
        val list = player?.audioTracks().orEmpty()
        auds = list
        val items = ArrayList<Map<String, Any?>>()
        items.add(mapOf("header" to true, "label" to "音轨"))
        list.forEach { t ->
            items.add(mapOf("label" to t.name.ifEmpty { "音轨 ${t.id}" }, "id" to t.id,
                "selected" to (t.id == (player?.currentAudio() ?: -1))))
        }
        panel = Panel("tracks", items, "音轨",
            pickIndex(items, player?.currentAudio() ?: -1),
            "↑↓ 选择 · A 切换 · B 关闭") { idx ->
            val id = items.getOrNull(idx)?.get("id") as? Int
            if (id != null) {
                player?.selectAudio(id)
                panel = null
            }
        }
    }

    private fun pickIndex(items: List<Map<String, Any?>>, id: Int): Int {
        val i = items.indexOfFirst { (it["id"] as? Int) == id }
        return if (i < 0) 0 else i
    }

    private fun pickSub(idAny: Any?) {
        val id = idAny as? Int ?: return
        player?.selectSub(id)
        set("sub_visible", id >= 0)
        panel = null
        toast(if (id < 0) "字幕关闭" else "字幕已切换")
    }

    fun toggleFav(v: Video? = video) {
        val x = v ?: return
        val on = library.toggleFav(x.path)
        toast(if (on) "已收藏" else "已取消收藏")
    }

    fun showCtrl() {
        ctrlUntil = now() + CTRL_HIDE_AFTER
    }

    /** 立即收起全屏控件层(再点画面一次就走这)。fsFocus 一并复位,下次唤出从头开始。 */
    fun hideCtrl() {
        ctrlUntil = 0.0
        fsFocus = -2
    }

    fun ctrlShown(): Boolean = now() < ctrlUntil

    /**
     * 全屏播放中按 Y:唤出 / 收起控件层(不暂停,母体同规则)。
     * 唤出后不操作,到 CTRL_HIDE_AFTER 后 ctrlShown() 自然变假 → 自动收起。
     */
    fun toggleFsCtrl() {
        if (ctrlShown()) {
            hideCtrl()
            Log.log("全屏控件收起(Y)")
        } else {
            showCtrl()
            Log.log("全屏控件唤出(Y)")
        }
    }

    fun enterFullscreen() {
        fullscreen = true
        fsFocus = -2
        lastFsTap = 0.0
        fsTapPending = false
        showCtrl()
    }

    fun toggleFullscreen() {
        lastFsTap = 0.0
        fsTapPending = false
        if (fullscreen) {
            fullscreen = false
            fsFocus = -2
            focusArea = "video"
            if (rot90) setRot90(false)   // 回小窗:先转回物理方向
            autoOrientCb?.invoke()   // 退出全屏恢复自动旋转
        } else {
            enterFullscreen()
        }
        saveState()
    }

    // ---------- 每帧 ----------
    fun onFrame(nanos: Long) {
        lastFrameNanos = nanos
        fpsCount++
        val t = now()
        if (splash && t - bootAt >= SPLASH_HOLD) {
            splash = false
            splashDoneCb?.invoke()
        }
        if (t - fpsT >= 1.0) {
            fps = (fpsCount / (t - fpsT)).toFloat()
            fpsCount = 0
            fpsT = t
        }
        // 调试用心跳:每 3s 一条现场(页/模式/进度/播放态/fps/队列/旋转),
        // `adb logcat -s MuMuVideo` 能直接看到卡在哪一步。
        if (t - lastBeat >= 3.0) {
            lastBeat = t
            Log.heartbeat(mapOf(
                "page" to page, "mode" to if (fullscreen) "fs" else "win",
                "pos" to "%.1f".format(pos), "dur" to "%.1f".format(dur),
                "play" to playing, "load" to loaded, "fps" to "%.0f".format(fps),
                "idx" to queueIdx, "rot" to rot90, "err" to lastErr))
        }
        drainEvents()
        val pl = player
        if (pl != null && loaded) {
            pos = pl.position()
            val d = pl.duration()
            if (d > 0 && Math.abs(d - dur) > 0.5) {
                dur = d
                library.setDur(video?.path ?: "", d)
            }
            playing = pl.isPlaying()
            // 部分固件不发 EndReached,位置到点再兑一次
            if (!eofFired && dur > 0 && playing && pos >= dur - 0.4) {
                eofFired = true
                onFinished()
            }
            // 轨道表要解析完才有,起播后补探一次
            if (t - loadAt > 1.5 && subs.isEmpty() && auds.isEmpty()) {
                loadAt = t
                refreshTracks()
            }
            /**
             * 起播看门狗:bindHost 里的 0×0 判断只能防住大部分,但布局与 play() 之间
             * 始终有竞态。libVLC 一旦因 vout 建不起来而停下,后面再推表面也不会
             * 自己重开 —— 所以分两步兜底:先推一把表面 + play(),再不行就重载当前媒体。
             * 判据用 rawTime()<0(VLC 报不出位置),不能拿 pos<=0 —— 那会把用户
             * 正当停在 0 秒的情况也拉起。
             */
            if (!playing && pl.rawTime() < 0L && video != null &&
                t - startAt > 1.5 && t - stuckAt > 1.5) {
                stuckAt = t
                if (stuckKicks == 0) {
                    stuckKicks = 1
                    Log.log("起播看门狗:重挂画面层 + play()")
                    vlcHost?.let { bindHost(it) }   // 内部已带 0×0 判断,不要再裸调 refreshSurfaces
                    startPending = false
                    pl.play()
                } else if (stuckKicks < 3) {
                    stuckKicks++
                    Log.log("起播看门狗:重载当前媒体(第 ${stuckKicks} 次)")
                    reloadCurrentAt(loadStartAt, true)
                }
            } else if (playing || pl.rawTime() >= 0L) {
                stuckKicks = 0
            }
        }
        // 每 10 秒存一次"看到哪了"(state.json,小文件);断点库(library.json)
        // 只在暂停/换片/播完/退出时写 —— 母体就是这么分的,每 5 秒写一次
        // library.json 是在磨闪存。
        if (t - stateT > 10.0) {
            stateT = t
            saveState()
        }
        if (t - batT > 20.0) {
            batT = t
            readBattery()
        }
        settleThumbs(t)
        settleFsTap(t)
        seekOsd?.let { if (t > it.until) seekOsd = null }
    }

    private fun onFinished() {
        savePos()
        if (bool(settings["auto_next"], true)) {
            nextVideo(true)       // 到队列尾会自己停(母体语义)
        } else {
            playing = false
            Log.log("播放结束(未开自动下一集)")
        }
    }

    /** 断点写库。暂停/换片/播完/退出时调,不是每帧调。 */
    fun savePos() {
        val v = video ?: return
        if (dur <= 0) return
        library.remember(v.path, pos, dur)
    }

    /** 拖回中间 / 手动 seek 后允许重新判"播完"。 */
    fun resetEof() {
        eofFired = false
    }

    private fun refreshTracks() {
        val p = player ?: return
        try {
            subs = p.subTracks()
            auds = p.audioTracks()
        } catch (e: Exception) {
            Log.error("取轨道失败", e)
            return
        }
        // 旋转重载后把用户原来选的音轨/字幕轨接回去
        pendingSub?.let { id ->
            if (id == -1 || subs.any { it.id == id }) {
                try {
                    if (p.currentSub() != id) p.selectSub(id)
                } catch (e: Exception) {
                    // 轨道没了就算了
                }
                pendingSub = null
            }
        }
        pendingAudio?.let { id ->
            if (auds.any { it.id == id }) {
                try {
                    if (p.currentAudio() != id) p.selectAudio(id)
                } catch (e: Exception) {
                    // 轨道没了就算了
                }
                pendingAudio = null
            }
        }
    }

    private fun readBattery() {
        try {
            val bm = ctx.getSystemService(Context.BATTERY_SERVICE) as? BatteryManager
            if (bm != null) {
                battery = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
                charging = bm.isCharging
            }
        } catch (e: Exception) {
            battery = -1
        }
    }

    /**
     * 连按两次 B 退出(视频库首页 / 设置首页同规则)。
     * ⚠ 第二次确认必须真的走 exitCb(finish):以前只置 quitRequested,而只有
     *   系统返回键那条路径会查它,手柄 B 键这条路没人消费 → 提示了也退不掉。
     * ⚠ 设置首页(setLevel==0)以前落进第一个 if 直接 return,按 B 毫无反应。
     */
    fun exitRequest() {
        if (page == PAGE_LIBRARY && level != LEVEL_ROOT) { backToRoot(); return }
        if (page == PAGE_SETTINGS && setLevel > 0) { setLevel--; resetScroll(); return }
        if (page == PAGE_PLAYER) return
        val t = now()
        if (exitAt > 0.0 && t - exitAt < 2.0) {
            quitRequested = true
            exitCb?.invoke()
            return
        }
        exitAt = t
        toastFor(1.8, "再按一次 B 退出")
    }

    private var exitAt = 0.0
    var quitRequested = false

    // ---------- 按键 ----------
    /** 处理一个归一化事件(UP/DOWN/A/B/…/A_HOLD)。返回 true 表示已消费。 */
    fun handleKey(e: String): Boolean {
        Log.key(e)
        val base = e.removeSuffix("_HOLD")
        val hold = e.endsWith("_HOLD")
        // 安卓端没有任何长按动作;长按松手补送的 *_HOLD 若剥掉后缀照常分发,
        // 会在松手时多触发一次(例:按住 L2 松开会凑成"双击"切集)。这里直接吃掉。
        if (hold) return true
        if (panel != null) { handlePanel(base, e); return true }
        when (page) {
            PAGE_LIBRARY -> handleLibrary(base)
            PAGE_SETTINGS -> handleSettings(base)
            else -> handlePlayer(base, e, hold)
        }
        return true
    }

    private fun handlePanel(e: String, raw: String) {
        val pn = panel ?: return
        val n = pn.items.count { it["header"] != true }
        when (e) {
            "UP" -> pn.sel = maxOf(0, pn.sel - 1)
            "DOWN" -> pn.sel = minOf(maxOf(0, n - 1), pn.sel + 1)
            "A", "ENTER" -> pn.onPick?.invoke(pn.sel)
            "B", "MENU", "BACK" -> panel = null
        }
    }

    private fun handleLibrary(e: String) {
        if (level == LEVEL_ROOT) {
            val rows = groups()
            when (e) {
                "UP" -> moveSel(-1, rows.size)
                "DOWN" -> moveSel(1, rows.size)
                "LEFT" -> turnPage(-1)
                "RIGHT" -> turnPage(1)
                "A", "START" -> rows.getOrNull(rowSel)?.let { openGroup(it) }
                "B" -> exitRequest()
                "L1" -> switchPage(-1)
                "R1" -> switchPage(1)
            }
        } else {
            val rows = library.videosOf(curGroup)
            val cols = currentCols()
            when (e) {
                "UP" -> moveSel(if (cols > 1) -cols else -1, rows.size)
                "DOWN" -> moveSel(if (cols > 1) cols else 1, rows.size)
                "LEFT" -> if (cols > 1) moveSel(-1, rows.size) else turnPage(-1)
                "RIGHT" -> if (cols > 1) moveSel(1, rows.size) else turnPage(1)
                "A", "START" -> rows.getOrNull(rowSel)?.let {
                    playVideo(it, rows, rows.indexOf(it))
                }
                "X" -> rows.getOrNull(rowSel)?.let { toggleFav(it) }
                "Y" -> toggleView()
                "B" -> backToRoot()
                "L1" -> switchPage(-1)
                "R1" -> switchPage(1)
            }
        }
    }

    @Suppress("UNCHECKED_CAST")
    private fun handleSettings(e: String) {
        when (setLevel) {
            0 -> {
                val g = settingGroups()
                when (e) {
                    "UP" -> moveSel(-1, g.size)
                    "DOWN" -> moveSel(1, g.size)
                    "A", "START" -> {
                        val gi = setSel.coerceIn(0, g.size - 1)
                        if (g[gi]["key"] == "__exit_app") askExitApp()
                        else { setLevel = 1; setTab = gi; setSel = 0; resetScroll() }
                    }
                    "B" -> exitRequest()
                    "L1" -> switchPage(-1)
                    "R1" -> switchPage(1)
                }
            }
            1 -> {
                val rows = currentGroup().optList("rows")
                when (e) {
                    "UP" -> moveSel(-1, rows.size)
                    "DOWN" -> moveSel(1, rows.size)
                    "A", "START" -> applyRow(rows.getOrNull(setSel) as? Map<String, Any?>)
                    "B" -> { setLevel = 0; resetScroll() }
                    "LEFT" -> turnPage(-1)
                    "RIGHT" -> turnPage(1)
                    // 母体 _handle_set_rows 同规则:二级菜单里 L1/R1 也能切页
                    "L1" -> switchPage(-1)
                    "R1" -> switchPage(1)
                }
            }
            else -> {
                val r = panelOpt
                val opts = r?.optList("opts") ?: emptyList<Any>()
                when (e) {
                    "UP" -> moveSel(-1, opts.size)
                    "DOWN" -> moveSel(1, opts.size)
                    "A", "START" -> r?.let { optPick(it, optSel) }
                    "B" -> { setLevel = 1; resetScroll() }
                    // 母体 _handle_set_options 同规则:选项页里 L1/R1 也能切页
                    "L1" -> switchPage(-1)
                    "R1" -> switchPage(1)
                }
            }
        }
    }

    private fun handlePlayer(e: String, raw: String, hold: Boolean) {
        if (!loaded && video == null) {
            when (e) {
                "B" -> { page = PAGE_LIBRARY; backToRoot() }
                "L1" -> switchPage(-1)
                "R1" -> switchPage(1)
                "A", "START" -> if (queue.isNotEmpty()) playCurrent()
            }
            return
        }
        if (fullscreen) {
            if (!playing) {
                // 暂停 = 控件层焦点(母体 _nav_focus_fs)
                when (e) {
                    "LEFT" -> fsFocus = if (fsFocus <= -1) FS_CTRL.size - 1 else fsFocus - 1
                    "RIGHT" -> fsFocus = if (fsFocus >= FS_CTRL.size - 1) -1 else fsFocus + 1
                    "UP" -> fsFocus = -1
                    "DOWN" -> if (fsFocus == -1) fsFocus = 1
                    "A", "Y" -> if (fsFocus == -2) togglePlay() else activateFs()
                    "B" -> toggleFullscreen()
                    "START" -> toggleFullscreen()
                    "L1", "R1" -> toastFor(1.4, "全屏中 · 按 B 出小窗")
                    "L2" -> trigPrev()
                    "R2" -> trigNext()
                    "X" -> toggleFav()
                    "SELECT" -> toggleSub()
                    "MENU" -> cycleAudio()
                }
            } else {
                when (e) {
                    "A" -> togglePlay()
                    // 播放中按 Y = 唤出/收起控件层,不暂停(母体同规则)
                    "Y" -> toggleFsCtrl()
                    "LEFT" -> { seekRel(-SEEK_STEP); startFf("LEFT") }
                    "RIGHT" -> { seekRel(SEEK_STEP); startFf("RIGHT") }
                    "UP" -> changeBrightness(BRIGHT_STEP)
                    "DOWN" -> changeBrightness(-BRIGHT_STEP)
                    "L2" -> trigPrev()
                    "R2" -> trigNext()
                    "B" -> { savePos(); toggleFullscreen() }
                    "START" -> toggleFullscreen()
                    // 全屏下切页会遮住画面,母体直接拦住并提示
                    "L1", "R1" -> toastFor(1.4, "全屏中 · 按 B 出小窗")
                    "SELECT" -> toggleSub()
                    "MENU" -> cycleAudio()
                    "X" -> toggleFav()
                }
            }
        } else {
            when (e) {
                "UP", "DOWN", "LEFT", "RIGHT" -> navFocusWin(e)
                "A" -> when (focusArea) {
                    "video" -> winVideoAction()
                    "queue" -> { queueIdx = queueSel; playCurrent() }
                    else -> toggleFav()
                }
                "START" -> winVideoAction()
                "Y" -> togglePlay()
                "B" -> {
                    // 母体:列表焦点时先退回画面焦点,再按才回视频库
                    if (focusArea == "queue") {
                        focusArea = "video"
                    } else {
                        savePos()
                        page = PAGE_LIBRARY
                        backToRoot()
                        Log.log("小窗 → 视频库(音频继续)")
                    }
                }
                "L1" -> switchPage(-1)
                "R1" -> switchPage(1)
                "L2" -> trigPrev()
                "R2" -> trigNext()
                "SELECT" -> toggleSub()
                "MENU" -> cycleAudio()
                "X" -> toggleFav()
            }
        }
    }

    /**
     * 小窗画面焦点按 A / START:恢复到小窗还没起的影片先起播(和点缩略图一致),
     * 已起播再按才进全屏。以前直接 enterFullscreen() → 停在全屏“未在播放”空页,
     * 要再按一下 A 才播(用户:需按两下 A 才播放;而那页里 L1/R1 又被拦,像“切不了页”)。
     */
    private fun winVideoAction() {
        if (!loaded && video != null) {
            if (queue.isEmpty()) video?.let { playVideo(it) } else togglePlay()
        } else {
            enterFullscreen()
        }
    }

    /**
     * 小窗方向键:四个方向只在元素之间移动焦点(与母体 _nav_focus_win 同规则)。
     * 布局是「画面左上 / 信息左下 / 列表右侧」:
     *   video → 右去 queue、下去 meta、↑/← 提示先进全屏
     *   meta  → ↑/← 回 video、右去 queue
     *   queue → ← 回 video,↑ 在首项越界也回 video,↑↓ 在列表内选片
     * 以前 queue 聚焦时 ←→ 被拿去移动队列光标、没有回头路,按左永远选不回播放框。
     */
    private fun navFocusWin(e: String) {
        when (focusArea) {
            "queue" -> when (e) {
                "LEFT" -> focusArea = "video"
                "UP" -> if (queueSel <= 0 || queue.isEmpty()) focusArea = "video"
                        else { queueSel -= 1; queueTop = -1 }
                "DOWN" -> if (queue.isNotEmpty()) {
                    queueSel = minOf(queue.size - 1, queueSel + 1)
                    queueTop = -1
                }
            }
            "meta" -> when (e) {
                "UP", "LEFT" -> focusArea = "video"
                "RIGHT" -> if (queue.isNotEmpty()) focusQueue()
            }
            else -> when (e) {
                "RIGHT" -> if (queue.isNotEmpty()) focusQueue()
                "DOWN" -> focusArea = "meta"
                "UP", "LEFT" -> toastFor(1.4, "按 A 进全屏后再用方向键")
            }
        }
    }

    /** 点列表面板空白处:把光标焦点换到队列并对齐当前集。 */
    fun focusQueue() {
        focusArea = "queue"
        queueSel = queueIdx
        queueTop = -1
        showCtrl()
    }

    /**
     * 开始拖播放列表。条目没超出可视区就返回 false —— 不接管手势,
     * 否则短队列上竖拖会被吃掉又滚不动(表现为"拖了没反应")。
     */
    fun beginQueueDrag(): Boolean {
        if (queueItemCount <= queueVisibleRows) return false
        if (queueTop < 0) queueTop = queueAutoTop
        queueDragTop0 = queueTop
        return true
    }

    /** 拖动中:dyVirtual 是手指竖直位移(虚拟像素,向下为正),按行吸附。 */
    fun dragQueue(dyVirtual: Float) {
        val maxTop = maxOf(0, queueItemCount - queueVisibleRows)
        val rows = Math.round(dyVirtual / Metrics.QUEUE_ROW_H).toInt()
        val t = (queueDragTop0 - rows).coerceIn(0, maxTop)
        if (t != queueTop) queueTop = t
    }

    private fun activateFs() {
        if (fsFocus == -1) {
            fsFocus = 0
            return
        }
        if (fsFocus == -2) {
            togglePlay()
            return
        }
        when (FS_CTRL.getOrNull(fsFocus) ?: "") {
            "prev" -> prevVideo()
            "play" -> togglePlay()
            "next" -> nextVideo()
            "sub" -> openSubPanel()
            "audio" -> openAudioPanel()
            "fav" -> toggleFav()
            "rotate" -> rotateScreen()
            "window" -> toggleFullscreen()
        }
    }

    /** 扳机切集(母体 _ltrig):默认要双击确认(设置里可关),防止走路时误切。 */
    private fun trigPrev() = trigDouble("L2") { prevVideo() }

    private fun trigNext() = trigDouble("R2") { nextVideo() }

    /**
     * 扳机双击确认。⚠ 双击成功后必须清掉记录:以前成功后还留着时刻,
     * 1 秒内再按一下就被当成又一次双击 → 表现为"有时候单击 L2/R2 也切集"。
     */
    private fun trigDouble(key: String, action: () -> Unit) {
        if (!bool(settings["trig_double"], true)) { action(); return }
        val t = now()
        val prev = trigAt[key] ?: 0.0
        if (prev > 0.0 && t - prev < TRIG_DBL_WINDOW.toDouble()) {
            trigAt[key] = 0.0
            action()
        } else {
            trigAt[key] = t
            toastFor(1.0, "双击才切集,再按一次 %s 确认", key)
        }
    }

    fun changeBrightness(delta: Float) {
        val cur = if (brightness < 0f) 0.5f else brightness
        brightness = (cur + delta / 100f).coerceIn(0.05f, 1f)
        brightnessCb?.invoke(brightness)
        toast("亮度 %d%%", (brightness * 100).toInt())
    }

    /** 由 Activity 注入:改窗口亮度要动 WindowManager,状态层不直接碰。 */
    var brightnessCb: ((Float) -> Unit)? = null

    /** 全屏手动切横竖屏 / 回自动旋转:要动 requestedOrientation,由 Activity 注入。 */
    var rotateCb: (() -> Unit)? = null
    var autoOrientCb: (() -> Unit)? = null

    /** 全屏里切方向(横↔竖)。 */
    fun rotateScreen() {
        rotateCb?.invoke()
        showCtrl()
    }

    /** 同样由 Activity 注入:换缩放档要重算 Metrics,改常亮要重设 Flag。 */
    var rescaleCb: (() -> Unit)? = null
    var keepScreenCb: ((Boolean) -> Unit)? = null
    var permCb: (() -> Unit)? = null
    /** 设置里确认“退出程序”时由 Activity 注入(调 finish,走 onDestroy 里的 app.quit)。 */
    var exitCb: (() -> Unit)? = null

    fun quit() {
        savePos()
        saveState()
        Store.saveSettings(settings)
        Store.flush()      // 写盘改成异步了,退出前必须把队列里的同步落干净
        try {
            player?.release()
        } catch (e: Exception) {
            Log.error("释放播放器失败", e)
        }
        player = null
        Log.log("结束 stats=${Log.stats()}")
        Log.flush()
    }

    companion object {
        val PAGE_LABELS = listOf("视频库", "播放", "设置")
    }
}
