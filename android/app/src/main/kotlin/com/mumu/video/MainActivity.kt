package com.mumu.video

import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.SystemClock
import android.provider.Settings
import android.view.KeyEvent
import android.view.OrientationEventListener
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.viewinterop.AndroidView
import com.mumu.video.core.Cfg
import com.mumu.video.core.Log
import com.mumu.video.core.Storage
import com.mumu.video.ui.Metrics
import com.mumu.video.ui.Pad
import com.mumu.video.ui.PlayerSurface
import com.mumu.video.ui.RootCanvas
import kotlin.math.roundToInt

/**
 * 唯一入口 Activity。
 *
 * 结构刻意做薄:整屏由一个 Canvas 自绘(和母体一样),视频那一层是挂在
 * 同一个 Box 里的 VLCVideoLayout(SurfaceView),UI 在画到画面区时故意留空,
 * 让下面的 surface 透出来 —— 这就是母体"打透明洞"那招的安卓版。
 */
class MainActivity : ComponentActivity() {
    lateinit var app: AppState

    /**
     * 状态对象挂在进程上,不跟着 Activity 走。
     *
     * 真机撞到的:折叠屏开合会换显示屏,Activity 直接销毁重建(configChanges
     * 拦不住,那不是配置变化是显示变化);掌机接 HDMI / 切显示同理。
     * 以前 onDestroy 无条件 quit(),结果一开合盖正在放的就断了。
     */
    private object Holder { var state: AppState? = null }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Cfg.init(applicationContext)
        if (Holder.state == null) {
            Log.init(mapOf("device" to "${Build.MANUFACTURER} ${Build.MODEL}"))
            Holder.state = AppState(applicationContext)
        }
        app = Holder.state!!
        // 全屏由主题 windowFullscreen + 下面的 insets 隐藏共同保证,
        // 不用已废弃的 FLAG_FULLSCREEN
        hideSystemBars()
        hookCallbacks()
        applyKeepScreen()
        // 桌面图标样式:设置里的值是真相。APK 升级后 activity-alias 会回到清单
        // 默认(第一个),这里对齐一次;已经是目标状态则是空操作,不会闪桌面。
        app.applyIconStyle()
        maybeAskPermission()
        openFromIntent(intent)
        // 重建(旋屏/折叠屏换屏)时启动页早已结束:直接恢复黑底,别再闪回红色
        if (!app.splash) applyWindowBgBlack()
        setContent { Root(this, app) }
        // 播放器预热。LibVLC(ctx, args) + MediaPlayer(libVLC) 要 dlopen 那 45MB
        // 原生库并把输入/输出模块跑一遍(实测两三百 ms)。自从改成"启动不自动
        // 播"后,这笔开销被推迟到了用户按下播放那一刻 —— 就是"冷启后第一部特别
        // 慢、后面又正常"的来头。趁启动页那 1.6s 先建好。
        // attach 不冲突:宿主已存在时 startPlayer 自己会挂,宿主没建好则等
        // PlayerSurface 的 bindHost 再挂(两边都主动绑定)。已在播时它是空操作。
        window.decorView.post { if (!isFinishing) app.startPlayer() }
    }

    private fun hideSystemBars() {
        try {
            androidx.core.view.WindowCompat.setDecorFitsSystemWindows(window, false)
            androidx.core.view.WindowInsetsControllerCompat(window, window.decorView).apply {
                hide(androidx.core.view.WindowInsetsCompat.Type.systemBars())
                systemBarsBehavior =
                    androidx.core.view.WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } catch (e: Exception) {
            Log.error("隐系统栏失败", e)
        }
    }

    private fun hookCallbacks() {
        app.brightnessCb = { v ->
            try {
                val lp = window.attributes
                lp.screenBrightness = v
                window.attributes = lp
            } catch (e: Exception) {
                Log.error("调亮度失败", e)
            }
        }
        app.keepScreenCb = { _ -> applyKeepScreen() }
        app.permCb = { requestAllFiles() }
        app.rescaleCb = { /* 下一帧 Canvas 会按新档重算 Metrics */ }
        app.rotateCb = { toggleOrientation() }
        app.autoOrientCb = { releaseOrientation() }
        app.exitCb = { finish() }
        app.splashDoneCb = { applyWindowBgBlack() }
    }

    /**
     * 启动页结束后把窗口底色从 mu_bg(红)换成黑。
     *
     * 红色只给“冷启动首帧 → 启动页渐变”做过渡(见 colors.xml);运行期窗口底色
     * 应当是黑:万一画面层实际像素/绘制范围没盖满(取整、挖孔、旋屏过渡),
     * 露出来的是黑而不是一条红线。
     */
    private var bgBlacked = false
    private fun applyWindowBgBlack() {
        if (bgBlacked) return
        bgBlacked = true
        try {
            window.setBackgroundDrawable(
                android.graphics.drawable.ColorDrawable(0xFF05060A.toInt()))
        } catch (e: Exception) {
            bgBlacked = false
            Log.error("切换窗口底色失败", e)
        }
    }

    /**
     * 全屏里手动切横竖屏。
     * 优先请求系统旋转(requestedOrientation);有些屏幕(三星折叠屏外屏这类方块屏)
     * 根本不转、只把窗口缩成信箱 —— 800ms 没转成就算了,改用【应用内旋转】:
     * UI 画布整体转 90° + 触摸逆变换 + VLC transform 滤镜转视频,
     * 全程不依赖系统。退出全屏/切走页面时 releaseOrientation() + setRot90(false) 收掉。
     */
    private var orientLock = 0        // 0=自动 1=锁横 2=锁竖 (系统旋转)
    private var orientConfirmed = false
    private var sysRotateBroken = false   // 系统旋转不支持的屏:本进程内记住,以后直接应用内转
    
    /**
     * 自动旋转。
     *
     * 规则:设备支持(有姿态传感器)且用户没锁方向(系统"自动旋转"开关开着、
     * 也没在播放里按过"切换方向"钉死)时,播放跟着物理方向转。
     *   1) 先当系统的事 —— manifest 就是 fullSensor,系统会把窗口转到位;
     *   2) 稳定偏离超阈值还不见配置跟着变 → 这台屏转不动(折叠屏外屏那类方块屏),
     *      记进 sysRotateBroken,之后改走我们的应用内强制旋转(整幅 UI + 画面层转 90°)。
     *
     * 两条限制不是偷懒:
     *   · 只在竖屏窗口上插手 —— 横屏掌机的窗口本来就是横的,转它只会把竖屏布局
     *     塞进横屏壳;顺带也不会把"系统不给转"误判成"系统坏了"。
     *   · 应用内旋转只在全屏生效 —— 换画面层要重载媒体,代价大;小窗那套排版是
     *     竖屏专用的。进全屏后下一跳会自己补正,不用等再转一次设备。
     */
    private var orientWatcher: OrientationEventListener? = null
    private var orientAuto = true        // false = 用户按"切换方向"手动钉死了
    private var physLand: Boolean? = null
    private var offSince = 0L
    private val orientTick = object : Runnable {
        override fun run() {
            evalAutoOrient()
            window.decorView.postDelayed(this, ORIENT_TICK_MS)
        }
    }

    private fun startOrientWatch() {
        if (orientWatcher != null) return
        if (!systemAutoRotate()) return                       // 用户锁了系统方向
        if (app.physW == 0 || app.physW > app.physH) {
            // 首帧还没量到画布尺寸,稍后再试(量到了就能判竖屏/横屏)
            if (app.physW == 0) window.decorView.postDelayed({ startOrientWatch() }, 1500L)
            return
        }
        val l = object : OrientationEventListener(this) {
            override fun onOrientationChanged(deg: Int) {
                if (deg == ORIENTATION_UNKNOWN) return        // 平放/颠簸
                val land = classifyLand(deg) ?: return
                if (land != physLand) {
                    physLand = land
                    offSince = 0L                             // 方向刚变,重新开始计时
                }
            }
        }
        if (!l.canDetectOrientation()) return
        orientWatcher = l
        l.enable()
        window.decorView.postDelayed(orientTick, ORIENT_TICK_MS)
        Log.log("自动旋转监听已开启 系统开关=开 窗口=${app.physW}x${app.physH}")
    }

    private fun stopOrientWatch() {
        orientWatcher?.disable()
        orientWatcher = null
        window.decorView.removeCallbacks(orientTick)
        offSince = 0L
    }

    /** 系统"自动旋转"开关。读不到时按开着处理(交给 manifest 的 fullSensor)。 */
    private fun systemAutoRotate(): Boolean = try {
        Settings.System.getInt(contentResolver, Settings.System.ACCELEROMETER_ROTATION, 0) == 1
    } catch (e: Exception) {
        true
    }

    /** 倾角 → 是否横着拿。中间地带返回 null 维持上次判定(防在临界角来回抖)。 */
    private fun classifyLand(deg: Int): Boolean? = when {
        deg in 55..125 || deg in 235..305 -> true
        deg < 25 || deg > 335 || deg in 155..205 -> false
        else -> null
    }

    /** 现在"看起来"是横屏吗:系统转了看配置,应用内转过要看 rot90 后的转置结果。 */
    private fun logicalLandscape(): Boolean =
        if (app.rot90) resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE
        else resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE

    private fun evalAutoOrient() {
        if (app.splash || !orientAuto) { offSince = 0L; return }
        // 只有竖屏窗口归我们管:横屏掌机的窗口本来就是横的,转它只会把竖屏布局塞进横屏壳,
        // 而且会把"系统不给转"误判成"系统坏了"
        if (app.physW == 0 || app.physW > app.physH) { offSince = 0L; return }
        val land = physLand ?: return
        if (logicalLandscape() == land) { offSince = 0L; return }
        val t = SystemClock.uptimeMillis()
        if (offSince == 0L) { offSince = t; return }
        if (t - offSince < ORIENT_STABLE_MS) return
        offSince = t                                          // 每跳一次重新计,避免连着叠
        if (!sysRotateBroken) {
            sysRotateBroken = true
            Log.log("自动旋转:系统未跟随物理方向,改用应用内强制旋转")
            return
        }
        // 应用内旋转只在播放页全屏有意义(横屏窗口已在上面过场拦住)
        if (app.page != PAGE_PLAYER || !app.fullscreen) return
        if (app.rot90 != land) {
            Log.log("自动旋转(应用内)→ ${if (land) "横屏" else "竖屏"}")
            app.setRot90(land)
        }
    }

    private fun toggleOrientation() {
        orientAuto = false      // 手动钉方向之后自动跟随让路,直到退出全屏/离开播放页
        val land = resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
        // 已经是应用内旋转:再按一次转回物理方向
        if (app.rot90) {
            releaseOrientation()
            app.setRot90(false)
            app.toast(if (land) "已切为横屏" else "已切为竖屏")
            Log.log("全屏切换方向 → 物理方向")
            return
        }
        val toPortrait = when (orientLock) {
            1 -> true
            2 -> false
            else -> land      // 第一次按:切到当前相反的方向
        }
        val label = if (toPortrait) "竖屏" else "横屏"
        if (sysRotateBroken) {
            // 已知系统转不了:直接应用内转 90°(逻辑方向 = 物理方向的反面)
            app.setRot90(true)
            app.toast(if (toPortrait) "已切为竖屏" else "已切为横屏")
            Log.log("全屏切换方向 → $label(应用内)")
            return
        }
        orientLock = if (toPortrait) 2 else 1
        orientConfirmed = false
        requestedOrientation = if (toPortrait) ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
                              else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        Log.log("全屏切换方向 → $label")
        app.toast(if (toPortrait) "已切为竖屏" else "已切为横屏")
        // 兜底:请求系统旋转,800ms 后看是否真的转了
        window.decorView.postDelayed({ verifyOrientation(toPortrait) }, 800)
    }
    
    private fun verifyOrientation(toPortrait: Boolean) {
        if (orientLock == 0 || orientConfirmed) return
        val nowLand = resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
        if (nowLand != toPortrait) return   // 系统真的转成功了
        // 系统没转:撤销系统请求(把可能被缩成信箱的窗口恢复),改用应用内旋转
        sysRotateBroken = true
        orientLock = 0
        orientConfirmed = false
        requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR
        Log.log("系统旋转未生效,改用应用内旋转")
        window.decorView.postDelayed({
            if (app.fullscreen && app.page == PAGE_PLAYER) {
                app.setRot90(true)
                app.toast(if (toPortrait) "已切为竖屏" else "已切为横屏")
                Log.log("全屏切换方向 → ${if (toPortrait) "竖屏" else "横屏"}(应用内)")
            }
        }, 150)
    }
    
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        val ok = (orientLock == 1 && newConfig.orientation == Configuration.ORIENTATION_LANDSCAPE) ||
                 (orientLock == 2 && newConfig.orientation == Configuration.ORIENTATION_PORTRAIT)
        if (ok) orientConfirmed = true
    }
    
    /** 退出全屏/离开播放页:恢复 fullSensor 自动旋转。 */
    private fun releaseOrientation() {
        orientAuto = true       // 重新交回传感器
        if (orientLock == 0) return
        orientLock = 0
        orientConfirmed = false
        requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR
        Log.log("恢复自动旋转")
    }

    private fun applyKeepScreen() {
        val on = app.bool(app.settings["keep_screen_on"], true)
        if (on) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    /** 从文件管理器"用其他应用打开"进来时,直接播那一个。 */
    private fun openFromIntent(i: Intent?) {
        i ?: return
        if (i.action != Intent.ACTION_VIEW) return
        val data = i.data ?: return
        try {
            app.skipSplash()   // 从文件管理器直接打开视频:不走 1.6s 启动页
            app.startPlayer()
            app.playUri(this, data)
        } catch (e: Exception) {
            Log.error("按 URI 播放失败", e)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openFromIntent(intent)
    }

    // ---- 按键 ----
    override fun dispatchKeyEvent(ev: KeyEvent): Boolean {
        if (app.splash) {
            // 启动页期间任意键只做“跳过”,不进页面逻辑
            if (ev.action == KeyEvent.ACTION_DOWN) app.skipSplash()
            return true
        }
        if (ev.action == KeyEvent.ACTION_DOWN && ev.keyCode == KeyEvent.KEYCODE_BACK) {
            if (ev.repeatCount == 0) onBackKey()
            return true
        }
        val name = Pad.onKey(ev)
        if (name != null) {
            app.gamepad = true
            // NS(Switch) 布局手柄系统按物理位上报, 脸键与 Xbox 相反 → 按标签换回来
            val k = app.padKeyName(name.name, ev.device)
            when (name.phase) {
                "down" -> {
                    app.handleKey(k)
                    // 连按两次 B 确认退出:exitRequest 第二次会置 quitRequested,
                    // 必须真的 finish,否则只有系统返回键那条路会退出
                    if (app.quitRequested) finish()
                }
                "repeat" -> if (k in Pad.DIRS) app.dirRepeat(k)
                "up" -> if (k in Pad.DIRS) app.dirUp()
                "hold" -> app.handleKey(k + "_HOLD")
            }
            return true
        }
        return super.dispatchKeyEvent(ev)
    }

    private fun onBackKey() {
        when {
            app.panel != null -> app.panel = null
            app.page == PAGE_PLAYER && app.fullscreen -> app.toggleFullscreen()
            // 回上层必须连带复位页码,否则还停在上一层的第 2 页→空白
            app.page == PAGE_PLAYER -> { app.page = PAGE_LIBRARY; app.backToRoot() }
            app.page == PAGE_SETTINGS && app.setLevel > 0 -> {
                app.setLevel--
                app.resetScroll()
            }
            else -> app.exitRequest()
        }
        if (app.quitRequested) finish()
    }

    override fun onGenericMotionEvent(ev: android.view.MotionEvent): Boolean {
        val dir = Pad.onStick(ev)
        if (dir != null) {
            app.gamepad = true
            app.handleKey(dir)
            return true
        }
        return super.onGenericMotionEvent(ev)
    }

    /** onStop 后 SurfaceView 的 surface 会被销毁,libvlc 会在那之后 detachViews。 */
    private var surfaceLost = false

    override fun onResume() {
        super.onResume()
        app.gamepad = Pad.hasGamepad()
        // 方向跟随只在亮屏时跑,后台关掉省电(也避免糊里糊涂把播放转了)
        window.decorView.post { startOrientWatch() }
        // QA:sim_size.txt 可能在后台时被改过,回来重读一次
        Cfg.loadSimSize(applicationContext)
        // 从权限页/后台回来要把亮度恢复(系统会把窗口亮度带歪)
        if (app.brightness >= 0f) app.brightnessCb?.invoke(app.brightness)
        // 后台回来时 surface 已重建但 libvlc 不会自己接回画面,必须重挂
        // (稍等一下让窗口/surface 就绪;attachViews 本身也能等 surfaceCreated)
        if (surfaceLost) {
            surfaceLost = false
            window.decorView.postDelayed({
                try {
                    app.reattachVideo()
                } catch (e: Exception) {
                    com.mumu.video.core.Log.error("重挂画面失败", e)
                }
            }, 300)
        }
    }

    override fun onStop() {
        super.onStop()
        surfaceLost = true
    }

    override fun onPause() {
        super.onPause()
        stopOrientWatch()
        Pad.reset()
        app.saveState()
        app.savePos()
        // 写盘改成异步了,切后台要同步落干净 —— 安卓随时可能直接杀进程
        com.mumu.video.core.Store.flush()
        com.mumu.video.core.Log.flush()
    }

    override fun onDestroy() {
        super.onDestroy()
        // 只有真退出(返回键走完 / 用户划掉任务)才拆播放器;
        // 配置变化、折叠屏换显示导致的重建要留着,回来继续放
        if (isFinishing) {
            app.quit()
            Holder.state = null
        } else {
            app.saveState()
            Log.log("Activity 销毁但非退出,保留播放器与状态")
        }
    }

    // ---- 权限 ----
    private fun maybeAskPermission() {
        if (!Storage.hasAllAccess(this)) requestAllFiles()
    }

    private fun requestAllFiles() {
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                if (Environment.isExternalStorageManager()) return
                val i = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                               Uri.parse("package:$packageName"))
                startActivity(i)
            } else {
                requestPermissions(
                    arrayOf(android.Manifest.permission.READ_EXTERNAL_STORAGE,
                            android.Manifest.permission.WRITE_EXTERNAL_STORAGE), 42)
            }
        } catch (e: Exception) {
            Log.error("跳存储权限失败", e)
            try {
                startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                     Uri.parse("package:$packageName")))
            } catch (e2: Exception) {
                Log.error("跳应用详情页失败", e2)
            }
        }
    }
}

@Composable
fun Root(act: MainActivity, app: AppState) {
    /*
     * 帧驱动。⚠ 计数器必须在 Canvas 的绘制块里读,不能在 Root 里读:
     * Compose 按"读取集"判定跳过,Root 读了而 Canvas 没读,Canvas 就会被
     * 直接 skip,界面画完第一帧就冻住(真机实测 gfxinfo 帧数永远停在 2)。
     */
    val frame = androidx.compose.runtime.remember {
        androidx.compose.runtime.mutableLongStateOf(0L)
    }
    androidx.compose.runtime.LaunchedEffect(Unit) {
        while (true) {
            withFrameNanos { ns ->
                frame.longValue = ns
                // 在帧的动画阶段发布画面框变化。绝不能在 Canvas 绘制块里写
                // boxRev:draw 阶段写 snapshot state 不会让 PlayerSurface 重组,
                // 画面层会永远停在首次组合时的 0×0(有声音没图像)。
                app.publishBox()
            }
        }
    }
    // 这里不能铺背景:SurfaceView 在窗口下面,窗口一旦不透明视频就看不见了。
    // 刘海/挖孔屏(手机竖屏)把内容让开:没刘海时 insets 为 0,不影响掌机。
    Box(
        Modifier.fillMaxSize()
            .windowInsetsPadding(WindowInsets.displayCutout)
    ) {
        // 画面层常驻:其它页面也留着,避免 surface 销毁打断后台播放
        PlayerSurface(app)
        RootCanvas(app, frame)
    }
}

/** 亮度那档的百分比显示。 */
fun AppState.brightnessPct(): Int =
    if (brightness < 0f) -1 else (brightness * 100).roundToInt()

private const val ORIENT_TICK_MS = 700L
private const val ORIENT_STABLE_MS = 1200L
