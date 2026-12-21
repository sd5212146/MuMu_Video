package com.mumu.video.ui

import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.mumu.video.AppState
import com.mumu.video.PAGE_LIBRARY
import com.mumu.video.PAGE_PLAYER
import com.mumu.video.PAGE_SETTINGS
import com.mumu.video.core.Log
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.videolan.libvlc.util.VLCVideoLayout
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor

/**
 * 宿主层:视频 SurfaceView + 自绘 UI 画布 + 触摸手势。
 *
 * 为什么用 SurfaceView 而不是 Compose 里画视频:VLC 的输出必须落到一个
 * 独立 surface 上,自己取帧再贴图会把 CPU 烧在色彩转换上。SurfaceView 在
 * 窗口下面,UI 层在它上面 —— 只要 UI 在画面区"不画东西",视频就透出来,
 * 这正是母体给 PIL 画布打透明洞的同一条思路。
 */

/** 画面层:位置跟随 app.box(渲染时回写)。 */
@Composable
fun PlayerSurface(app: AppState) {
    // 必须在组合阶段读一个快照状态:界面由绘制块驱动、Root 不每帧重组,
    // 只有 boxRev 变化(小窗↔全屏、旋屏、比例变化)才能触发重组重排 SurfaceView
    app.boxRev
    // 用当前 Activity 的 context 建 View(AppState 持的是 applicationContext,
    // 拿它建带主题的 View 不可靠);LocalContext 只能在 composable 体里取,
    // 不能塞进 remember 的 lambda
    val viewCtx = androidx.compose.ui.platform.LocalContext.current
    val host = remember { VLCVideoLayout(viewCtx) }
    val dens = LocalDensity.current.density
    val b = app.box
    val s = app.m.scale
    val rot = app.rot90
    // 画面层的像素矩形。
    // ⚠ 不能直接拿 box * scale 当尺寸:虚拟宽高是 round(physPx / scale) 反推的,
    //   乘回去会差零点几像素(例 720x720@480dpi:extra 1.08 → scale 1.62、vw 444,
    //   444*1.62=719.28 → Compose roundToPx 取 719,比屏幕少 1px)。全屏时 Canvas
    //   不铺底(透明洞透视频),缺的这 1px 就露出窗口底色 mu_bg(红)——真机表现
    //   为屏幕右边一条贯穿全高的红线。
    //   全屏直接用画布真实像素铺满;小窗按像素向外取整(多出的部分被 Canvas 的
    //   不透明背景盖住,不会露缝)。
    val fw = if (rot) app.physH else app.physW
    val fh = if (rot) app.physW else app.physH
    val wp: Float
    val hp: Float
    val px: Float
    val py: Float
    if (b.fullscreen && fw > 0 && fh > 0) {
        wp = fw.toFloat()
        hp = fh.toFloat()
        px = if (rot) (app.physW - wp) / 2f else 0f
        py = if (rot) (app.physH - hp) / 2f else 0f
    } else {
        val x0 = floor(b.x * s)
        val y0 = floor(b.y * s)
        wp = (ceil((b.x + b.w) * s) - x0).coerceAtLeast(0f)
        hp = (ceil((b.y + b.h) * s) - y0).coerceAtLeast(0f)
        px = x0
        py = y0
    }
    // 应用内旋转:视图按逻辑尺寸建,再绕自身中心转 90°;摆位让旋转后的
    // 包围盒恰好铺满整个物理窗口。SurfaceView 的 surface 不跟 View 转,
    // 所以自转时画面层已换成 TextureView(见 AppState.setRot90)。
    val wDp = wp / dens
    val hDp = hp / dens
    val xDp = px / dens
    val yDp = py / dens
    AndroidView(
        factory = {
            // 显式绑定:AndroidView.update 不能被依赖(Root 不每帧重组后它可能不跑)
            app.bindHost(host)
            host
        },
        update = { app.bindHost(it) },
        modifier = Modifier.size(wDp.dp, hDp.dp).offset(xDp.dp, yDp.dp)
            // 把真实尺寸带过去:画面框从 0×0 变实的那一刻是唯一可靠的
            // "现在可以挂表面了"时机(见 AppState.bindHost 的注释)
            .onSizeChanged { app.onVideoSizeChanged(it.width, it.height) },
    )
}

/** UI 画布:每帧重建 Skin 内容,同时登记触摸热区。 */
@Composable
fun RootCanvas(app: AppState, frame: androidx.compose.runtime.MutableLongState) {
    val densityDpi = with(LocalDensity.current) { density * 160f }
    val skin = remember(app) { Skin(app.m, app.pal) }
    app.skin = skin
    Canvas(
        modifier = Modifier.fillMaxSize().gestures(app, skin, rememberCoroutineScope())
    ) {
        // ⚠ 就在绘制块里读帧计数:这样 Canvas 才会每帧失效重画。
        //   读到 Root 里会让 Compose 跳过本控件,界面永远停在第一帧。
        val ns = frame.longValue
        if (ns > 0L) app.onFrame(ns)
        val physW = size.width.toInt()
        val physH = size.height.toInt()
        if (app.physW != physW || app.physH != physH) {
            app.physW = physW
            app.physH = physH
        }
        val mode = app.str(app.settings["ui_scale"], "auto")
        val rot = app.rot90
        // 应用内旋转:逻辑屏幕 = 物理屏幕转置 → 宽高交换后再算虚拟像素
        val mm = Metrics.of(if (rot) physH else physW, if (rot) physW else physH,
                            mode, densityDpi.toInt())
        // 度量变了(旋屏/比例变化/缩放设置):通知 PlayerSurface 重排画面框。
        // 只改 app.m;boxRev 由 Root 里的 publishBox() 在动画阶段统一发布。
        skin.m = mm
        app.m = mm
        if (rot) {
            // 内容顺时针转 90°:(lx,ly) → (physW - ly, lx),逻辑(0,0) 落在物理右上角。
            // 这个映射 = 绕原点转 90° 再平移 (physW,0),等价于绕 pivot=(physW/2, physW/2) 转 90°
            rotate(90f, pivot = Offset(physW / 2f, physW / 2f)) { drawUi(app, skin) }
        } else {
            drawUi(app, skin)
        }
    }
}

/** 画一帧 UI(单独提出来:应用内旋转时要在 rotate 块里调)。 */
private fun androidx.compose.ui.graphics.drawscope.DrawScope.drawUi(app: AppState, skin: Skin) {
    skin.begin(this)
    try {
        paint(app, skin)
    } catch (e: Exception) {
        Log.error("渲染异常", e)
    }
    skin.end()
}

private fun paint(app: AppState, s: Skin) {
    // 每帧重新收集"缺缩略图"的行(列表停稳后才批量排生成队列)
    app.beginThumbCollect()
    // 启动页:整屏盖住,不画常规页面(也不动画面框)
    if (app.splash) {
        app.renderSplash(s)
        return
    }
    app.syncBox(s)
    // 背景:播放页要留出画面区(透明洞),其余页面整屏铺底
    when {
        app.page == PAGE_PLAYER && app.loaded && app.fullscreen -> Unit
        app.page == PAGE_PLAYER && app.loaded -> s.bgHole(app.box)
        else -> s.rect(0f, 0f, s.vw.toFloat(), s.vh.toFloat(), s.pal.bg)
    }
    when (app.page) {
        PAGE_LIBRARY -> app.renderLibrary(s)
        PAGE_SETTINGS -> app.renderSettings(s)
        else -> app.renderPlayer(s)
    }
    app.panel?.let { p ->
        when (p.kind) {
            "guide" -> app.renderGuide(s)
            "about" -> app.renderAbout(s)
            "tracks" -> app.renderTracksPanel(s, p)
        }
    }
    s.toast(app)
}

/** 整屏铺底但绕开画面区。 */
fun Skin.bgHole(b: VideoBox) {
    val w = vw.toFloat()
    val h = vh.toFloat()
    rect(0f, 0f, w, b.y, pal.bg)
    rect(0f, b.y + b.h, w, h, pal.bg)
    rect(0f, b.y, b.x, b.y + b.h, pal.bg)
    rect(b.x + b.w, b.y, w, b.y + b.h, pal.bg)
}

/**
 * 触摸手势。规则尽量与手柄对齐:
 *   轻点 = A(执行命中的热区)     长按 = 收藏
 *   左右滑 = 翻页 / 播放时快进退   上下滑 = 选行 / 播放时亮度音量
 */
private const val HOLD_MS = 480L
private const val SLOP_PX = 26f

private fun Modifier.gestures(app: AppState, skin: Skin,
                            cs: kotlinx.coroutines.CoroutineScope): Modifier = this.then(
    Modifier.pointerInput(app) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            // 启动页:任意触摸跳过,不往下走命中/手势
            if (app.splash) {
                app.skipSplash()
                down.consume()
                return@awaitEachGesture
            }
            // 应用内旋转时物理触点和逻辑画布差一个 90° 逆变换(见 RootCanvas 的 rotate)
            val d0 = toLogical(app, down.position.x, down.position.y)
            val sx = d0.x
            val sy = d0.y
            val t0 = SystemClock.uptimeMillis()
            var cx = sx
            var cy = sy
            val hit0 = skin.hitTest(sx, sy)
            Log.log("touch down px=(%.0f,%.0f) vp=(%.1f,%.1f) scale=%.2f hits=%d -> %s".format(
                sx, sy, sx / skin.m.scale, sy / skin.m.scale, skin.m.scale,
                skin.hits.size, hit0?.tag ?: "无"), "T")
            var longFired = false
            var moved = false
            val draggingProg = hit0?.tag == "seek"
            // 列表页(视频库/设置)无弹层时:竖直拖动 = 连续滞动(逐帧改 scrollPx),
            // 不再是整页翻。弹层/播放页的竖滑仍走 vertical()。
            val scrollPage = (app.page == PAGE_LIBRARY || app.page == PAGE_SETTINGS) &&
                app.panel == null
            // 小窗播放页落在播放列表上的竖直拖动 = 滚列表。以前没这一支,松手才会掉进
            // vertical() 的亮度/音量(那是全屏手势),竖屏机队列铺满整宽 → 一拖就调亮度。
            val dragQueue = app.page == PAGE_PLAYER && !app.fullscreen &&
                !draggingProg && isQueueTag(hit0?.tag) && app.beginQueueDrag()
            val scrollStartPx = app.scrollPx
            if (draggingProg) applySeek(app, skin, sx)
            // 长按靠独立协程定时:手指按着不动时不会再有指针事件,不能靠事件驱动
            val holdJob = if (hit0?.onLong != null && !draggingProg) {
                cs.launch {
                    delay(HOLD_MS)
                    if (!moved && !longFired) {
                        longFired = true
                        Log.log("touch long -> ${hit0?.tag}", "T")
                        hit0?.onLong?.invoke()
                    }
                }
            } else null
            try {
                while (true) {
                    val ev = awaitPointerEvent()
                    val ch = ev.changes.firstOrNull() ?: break
                    if (!ch.pressed) break
                    val cur = toLogical(app, ch.position.x, ch.position.y)
                    cx = cur.x
                    cy = cur.y
                    if (abs(cx - sx) > 12 || abs(cy - sy) > 12) moved = true
                    if (draggingProg) applySeek(app, skin, cx)
                    else if (dragQueue) app.dragQueue((cy - sy) / skin.m.scale)
                    else if (scrollPage) app.setScrollFromDrag(
                        scrollStartPx, (cy - sy) / skin.m.scale)
                    ch.consume()
                }
            } finally {
                holdJob?.cancel()
            }
            val dt = SystemClock.uptimeMillis() - t0
            val dx = cx - sx
            val dy = cy - sy
            val kind = when {
                longFired -> "长按"
                draggingProg -> "拖进度条"
                abs(dx) < SLOP_PX && abs(dy) < SLOP_PX && dt < HOLD_MS -> "轻点"
                // 按久了但该元素没有长按动作:什么都不做,不能当滑动(否则列表会跳一行)
                abs(dx) < SLOP_PX && abs(dy) < SLOP_PX -> "按久无动作"
                dragQueue -> "拖列表"
                abs(dx) > abs(dy) -> "横滑"
                else -> "竖滑"
            }
            Log.log("touch up dt=${dt}ms d=(%.0f,%.0f) 判定=$kind".format(dx, dy), "T")
            when {
                // 长按已经执行过动作、或按久了但没长按动作:松手都不能再当轻点/滑动
                longFired || draggingProg -> Unit
                abs(dx) < SLOP_PX && abs(dy) < SLOP_PX && dt < HOLD_MS -> {
                    if (hit0?.onTap == null) Log.log("轻点但无动作: tag=${hit0?.tag ?: "没命中热区"}", "T")
                    hit0?.onTap?.invoke()
                }
                abs(dx) < SLOP_PX && abs(dy) < SLOP_PX -> Unit
                abs(dx) > abs(dy) -> horizontal(app, dx)
                // 列表已在逐帧里滚过了,松手不能再被当成竖滑吃一遍
                else -> if (dragQueue) Unit else vertical(app, skin, dy, sx)
            }
        }
    }
)

/** 物理触点 → 逻辑画布像素。应用内旋转时做逆变换:逻辑 = (y, physW - x)。 */
private fun toLogical(app: AppState, x: Float, y: Float): Offset =
    if (app.rot90) Offset(y, app.physW - x) else Offset(x, y)

/** 落在播放列表面板上的热区:整块 "queue",行是 "q0"/"q1"…(与 renderQueuePanel 同步)。 */
private fun isQueueTag(tag: String?): Boolean =
    tag == "queue" || (tag != null && tag.length > 1 && tag[0] == 'q' && tag[1].isDigit())

private fun applySeek(app: AppState, skin: Skin, px: Float) {
    val b = app.box
    val vw = skin.vw.toFloat()
    val ratio = ((px / skin.m.scale) / vw).coerceIn(0f, 1f)
    app.seekToRatio(ratio)
}

private fun horizontal(app: AppState, dx: Float) {
    if (app.page == PAGE_PLAYER && app.loaded) {
        val span = if (app.dur > 0) minOf(app.dur, 180.0) else 120.0
        // 右滑(dx>0)=快进、左滑(dx<0)=快退(与主流播放器一致; 以前写成 -dx 是反的)
        val sec = (dx / app.m.scale / app.m.vw.toFloat() * span).toFloat()
        app.seekRel(sec)
        app.toast("%+d 秒", sec.toInt())
        return
    }
    app.turnPage(if (dx < 0) 1 else -1)
}

private fun vertical(app: AppState, skin: Skin, dy: Float, downX: Float) {
    // 弹层优先:说明书靠上下滑翻节
    val pn = app.panel
    if (pn != null) {
        if (pn.kind == "guide") {
            val n = guideSections().size
            app.guideSel = (app.guideSel + (if (dy < 0) 1 else -1)).coerceIn(0, n - 1)
        } else if (pn.kind == "tracks") {
            pn.sel = (pn.sel + (if (dy < 0) 1 else -1)).coerceIn(0, maxOf(0, pn.items.size - 1))
        }
        return
    }
    // 小窗里落在"能滚的列表"上的竖拖已被 gestures() 按帧接管,走不到这。
    // 列表装不满一屏时没什么可滚的,仍按亮度/音量处理,不拆掌机老习惯。
    if (app.page == PAGE_PLAYER && app.loaded) {
        if (downX > skin.m.px(skin.vw.toFloat()) / 2f) {
            app.changeVolume(if (dy < 0) 5 else -5)
        } else {
            app.changeBrightness(if (dy < 0) 10f else -10f)
        }
        return
    }
    // 列表页 / 小窗播放页的竖直滚动已在 gestures() 里逐帧处理,这里不再整页翻。
}
