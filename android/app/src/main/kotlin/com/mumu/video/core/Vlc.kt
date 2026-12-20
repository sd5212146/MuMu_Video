package com.mumu.video.core

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.view.SurfaceView
import org.videolan.libvlc.LibVLC
import org.videolan.libvlc.Media
import org.videolan.libvlc.MediaPlayer
import org.videolan.libvlc.util.VLCVideoLayout
import java.io.File

/** 一条可选轨道(字幕/音轨)。id=-1 表示"关闭"。 */
data class Track(val id: Int, val name: String)

/**
 * libVLC 封装。
 *
 * 母体那边是"进程内 libmpv + 每帧取 NV21 贴到 PIL 画布",安卓不需要这么绕:
 * 视频走独立的 SurfaceView,UI 叠在上面,由系统合成器混合 —— 比我们自己逐帧
 * 合成省一大截 CPU。所以这里的职责只是把 mpv 那套参数语义翻译给 VLC。
 *
 * 参数对照(母体 → 这里):
 *   hwdec=auto/hw/no → Media.setHWDecoderEnabled + :avcodec-hw
 *   sub-delay        → setSpuDelay(微秒)
 *   sub-scale        → :sub-text-scale(百分比,装载时生效)
 *   sub-codepage     → :sub-codepage
 *   aspect/panscan   → setVideoScale(ScaleType)  ← VLC 直接给了这组枚举
 *   speed            → setRate
 *   volume           → setVolume(0..200,和母体一样能过 100)
 */
class VlcPlayer(private val ctx: Context, private var volume: Int, private var hwdec: String) {
    private var libVLC: LibVLC? = null
    private var player: MediaPlayer? = null
    private var media: Media? = null
    private var layout: VLCVideoLayout? = null

    /**
     * 真=用 TextureView 出画面(应用内旋转时必须:SurfaceView 的 surface 不跟着 View 转),
     * 假=SurfaceView(硬解直通、字幕正常的主路径)。切换要重新 attachViews。
     */
    var textureMode = false

    @Volatile var loaded = false
        private set
    @Volatile var alive = false
        private set
    var listener: ((String) -> Unit)? = null

    private var pendingSeek = -1.0
    private var lastTimeMs = 0L
    private var lastLenMs = 0L

    /**
     * 元数据探到的宽高要回填到界面,而探的那条线程不是主线程 —— 不加 volatile
     * 渲染线程可能一直读到旧值。loadGen 防止后台探完把新片的尺寸盖掉。
     */
    @Volatile var videoW = 0
        private set
    @Volatile var videoH = 0
        private set
    @Volatile private var loadGen = 0
    private val probeExec = java.util.concurrent.Executors.newSingleThreadExecutor()

    /**
     * 给 libass 的 fontconfig 安个家。
     *
     * 真机踩到的:libvlc-all 里 `LibVLC.buildFontCache()` 是空转(返回 true 但
     * 什么文件都不生成),系统也没装 VLC App → fontconfig 无配置、无字体 →
     * libass 不报错但 ASS 一个字也画不出来(SRT 走 subsdec 不受影响)。
     * libvlc.so 里带了 FONTCONFIG_FILE / FONTCONFIG_PATH 环境变量支持,
     * 所以自己写一份指向 /system/fonts 的 fonts.conf,在建库前设进去。
     */
    private fun prepareFontConfig() {
        try {
            val dir = java.io.File(ctx.filesDir, "fontconfig")
            dir.mkdirs()
            val cache = java.io.File(dir, "cache")
            cache.mkdirs()
            val conf = java.io.File(dir, "fonts.conf")
            val xml = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>/system/fonts</dir>
  <dir>/system/font</dir>
  <dir>/product/fonts</dir>
  <cachedir>${cache.absolutePath}</cachedir>
</fontconfig>
"""
            if (!conf.exists() || conf.readText() != xml) conf.writeText(xml)
            android.system.Os.setenv("FONTCONFIG_FILE", conf.absolutePath, true)
            android.system.Os.setenv("FONTCONFIG_PATH", dir.absolutePath, true)
        } catch (e: Throwable) {
            Log.error("准备字体配置失败", e)
        }
    }

    fun start(): Pair<Boolean, String> {
        if (alive) return true to "已在运行"
        prepareFontConfig()
        // 只放确定的全局选项。libvlc_new 对认不出的参数是直接拒建实例的
        // (真机实测 --sub-autosave=0 就把整个后端干挂了),所以宁少勿多,
        // 模块级参数一律走 Media.addOption。
        val args = ArrayList(listOf(
            "--no-osd",
            "--network-caching=600"
        ))
        if (hwdec == "no") args.add("--avcodec-hw=none")
        // 逐次剔除尾部参数重试:某个固件/VLC 版本不认某条时,宁可丢缓存策略
        // 也不能落到"完全不能播"。
        var lastErr: Throwable? = null
        while (args.isNotEmpty() || lastErr == null) {
            try {
                libVLC = LibVLC(ctx, ArrayList(args))
                val p = MediaPlayer(libVLC)
                p.setEventListener { ev -> onEvent(ev) }
                player = p
                alive = true
                // ⚠ 嵌入 libVLC 必做:ASS 靠 libass + fontconfig,而字库缓存要由
                //   调用方自己生成(VLC 安卓 App 也是首次启动时自己跑这一步)。
                //   不跑的话 libass 找不到任何字体:不报错、但 ASS 一个字都不画
                //   (SRT 走 subsdec 不受影响,容易误判为"只有 ASS 不显示")。
                val lib = libVLC
                Thread {
                    try {
                        val t0 = System.currentTimeMillis()
                        val ok = lib?.buildFontCache() == true
                        // 把 cacheDir 里的东西列出来:fontconfig 的缓存目录到底建没建
                        val names = try {
                            val a = ctx.cacheDir.walkTopDown().take(30)
                                .joinToString(",") { it.name }
                            val b = ctx.filesDir.walkTopDown().take(30)
                                .joinToString(",") { it.name }
                            "cache[$a] files[$b]"
                        } catch (e: Exception) {
                            "?"
                        }
                        Log.log("buildFontCache=$ok 耗时${System.currentTimeMillis() - t0}ms $names")
                    } catch (e: Throwable) {
                        Log.error("建字体缓存失败", e)
                    }
                }.start()
                Log.log("libVLC ${LibVLC.version()} 就绪 hwdec=$hwdec args=$args")
                return true to "ok"
            } catch (e: Throwable) {
                lastErr = e
                Log.error("LibVLC 建库失败(参数 ${if (args.isEmpty()) "无" else args.last()})", e)
                try {
                    libVLC?.release()
                } catch (e2: Exception) {
                    // 建都建失败了,释放不了就算了
                }
                libVLC = null
                if (args.isEmpty()) break
                args.removeAt(args.size - 1)
            }
        }
        val msg = lastErr?.message ?: "LibVLC 初始化失败"
        Log.error("播放后端不可用", lastErr)
        return false to msg
    }

    private fun onEvent(ev: MediaPlayer.Event) {
        when (ev.type) {
            MediaPlayer.Event.EndReached -> { listener?.invoke("end") }
            MediaPlayer.Event.Playing -> {
                listener?.invoke("playing")
                if (pendingSeek > 0) {
                    val s = pendingSeek
                    pendingSeek = -1.0
                    seekTo(s)
                }
            }
            MediaPlayer.Event.Paused -> listener?.invoke("paused")
            MediaPlayer.Event.Stopped -> listener?.invoke("stopped")
            MediaPlayer.Event.EncounteredError -> {
                listener?.invoke("error")
                Log.error("VLC 播放出错")
            }
            MediaPlayer.Event.TimeChanged -> lastTimeMs = ev.timeChanged
            MediaPlayer.Event.LengthChanged -> lastLenMs = ev.lengthChanged
            MediaPlayer.Event.ESAdded, MediaPlayer.Event.ESDeleted,
            MediaPlayer.Event.ESSelected -> listener?.invoke("tracks")
            MediaPlayer.Event.SeekableChanged -> listener?.invoke("seekable")
            MediaPlayer.Event.Vout -> listener?.invoke("vout")
        }
    }

    /** 把画面挂到哪个 VLCVideoLayout 上。小窗/全屏切换由 UI 层负责挪动它。 */
    fun attach(host: VLCVideoLayout) {
        if (layout === host) return
        layout = host
        try {
            // attachViews(host, dm, enableSubtitles, useTextureView) 实测结论:
            //   · (false, false)  SurfaceView 直出:SRT 正常;ASS 看不到(另案)
            //   · (true,  false)  启用专用字幕 SurfaceView:在 Compose 里层序
            //                     对不上,开了反而 SRT/ASS 都不显示
            //   · (false, true)   TextureView:SRT/ASS 都不显示(纹理路径不下发字)
            // 所以先保持唯一能出字的组合。
            player?.attachViews(host, null, false, textureMode)
        } catch (e: Exception) {
            Log.error("attachViews 失败", e)
        }
    }

    /**
     * 应用内旋转时换成 TextureView(能被 Compose 的 graphicsLayer 旋转);
     * 转回来换回 SurfaceView。MediaPlayer.attachViews 内部会先 release 旧
     * VideoHelper,布局里的两个 stub 只实例化对应那个。
     */
    fun switchTexture(on: Boolean) {
        if (textureMode == on) return
        textureMode = on
        val h = layout ?: return
        val p = player ?: return
        try {
            // 已挂在 vout 上时直接 attachViews 会抛 "Can't set view when already attached"
            if (p.vlcVout.areViewsAttached()) p.vlcVout.detachViews()
            p.attachViews(h, null, false, on)
            p.updateVideoSurfaces()
            Log.log("画面层切换 → ${if (on) "TextureView(可旋转)" else "SurfaceView"}")
        } catch (e: Exception) {
            Log.error("切换画面层失败", e)
        }
    }

    fun detach() {
        try {
            player?.detachViews()
        } catch (e: Exception) {
            Log.error("detachViews 失败", e)
        }
        layout = null
    }

    /**
     * 把视频层/字幕层的布局参数刷成 MATCH_PARENT 并告诉 VLC 窗口尺寸。
     * ⚠ 不能指望 VideoHelper 自己的 onLayoutChange 监听:尺寸是 Compose 改的,
     *   而且字幕层(ViewStub 默认 1dp)不刷这一下就永远是 1×1,ASS 一个字都看不见。
     */
    fun refreshSurfaces() {
        try {
            player?.updateVideoSurfaces()
        } catch (e: Exception) {
            Log.error("刷新画面层尺寸失败", e)
        }
    }

    /**
     * 切后台回来重挂画面。
     * libvlc 的 AWindow.onSurfaceDestroyed() 会主动 detachViews(),回前台后它
     * 自己不会接回来 —— 不重挂就一直报 "video output creation failed /
     * window: request 1 not implemented",表现就是有进度有声但黑屏。
     * 做法:已挂着先摘(attachViews 在已 attach 时会抛 IllegalStateException),
     * 再走一次与首次 attach 相同的 attachViews + updateVideoSurfaces。
     */
    fun reattach() {
        val h = layout ?: return
        val p = player ?: return
        if (h.width <= 0 || h.height <= 0) return   // 同 bindHost:0×0 时挂了反而清表面
        try {
            if (p.vlcVout.areViewsAttached()) p.vlcVout.detachViews()
            p.attachViews(h, null, false, false)
            p.updateVideoSurfaces()
            Log.log("重挂画面完成")
        } catch (e: Exception) {
            Log.error("重挂画面失败", e)
        }
    }

    fun load(path: String, startAt: Double = -1.0, play: Boolean = true): Boolean {
        val lib = libVLC ?: return false
        val p = player ?: return false
        stop()
        return try {
            val f = File(path)
            if (!f.isFile) {
                Log.error("文件不存在: $path")
                return false
            }
            val m = Media(lib, Uri.fromFile(f))
            // enabled=非软解;force 只有"硬解"档才开:自动=设备识别不出来时退回软解,
            // 硬解=按用户意愿强制尝试(对应 VLC 自己的"完整硬解")
            m.setHWDecoderEnabled(hwdec != "no", hwdec == "hw")
            applyMediaOptions(m)
            media = m
            p.setMedia(m)
            // ⚠ MediaMetadataRetriever 要完整打开一次文件(大 MKV / 慢卡实测几百 ms
            //   到几秒),原来卡在 p.play() 之前 —— 起播白等它,还跟 VLC 抢同一个
            //   文件的 I/O。它只喂信息区那行分辨率标签,没人依赖返回值,丢后台探。
            val gen = ++loadGen
            try {
                probeExec.execute { if (loadGen == gen) probeSize(path) }
            } catch (e: Exception) {
                // 线程池已关(释放中):少个分辨率标签而己
            }
            lastTimeMs = 0L
            lastLenMs = 0L
            loaded = true
            p.play()
            if (!play) p.pause()
            if (startAt > 1.0) pendingSeek = startAt
            true
        } catch (e: Exception) {
            Log.error("装载失败", e)
            false
        }
    }

    /** 从 content:// 或文件 URI 装载(文件管理器“其他应用打开”走这条路)。 */
    fun loadUri(uri: Uri, play: Boolean = true): Boolean {
        val lib = libVLC ?: return false
        val p = player ?: return false
        stop()
        return try {
            val m = Media(lib, uri)
            m.setHWDecoderEnabled(hwdec != "no", hwdec == "hw")
            applyMediaOptions(m)
            media = m
            p.setMedia(m)
            lastTimeMs = 0L
            lastLenMs = 0L
            loaded = true
            p.play()
            if (!play) p.pause()
            true
        } catch (e: Exception) {
            Log.error("装载 URI 失败", e)
            false
        }
    }

    /** 每次装载都要重设的媒体级选项。 */
    private fun applyMediaOptions(m: Media) {
        val st = settings
        m.addOption(":sub-text-scale=" + int(st["sub_size"], 2).let {
            Cfg.SUB_SIZES[(it % Cfg.SUB_SIZES.size + Cfg.SUB_SIZES.size) % Cfg.SUB_SIZES.size]
        })
        val vis = bool(st["sub_visible"], true)
        m.addOption(":spu=${if (vis) 1 else 0}")
        val cs = Cfg.CHARSETS[int(st["sub_charset_idx"], 0)
            .coerceIn(0, Cfg.CHARSETS.size - 1)]
        if (cs != "auto") m.addOption(":sub-codepage=$cs")
        // 缓存选项是 input 模块的,放媒体级才不会被当成全局参数拒建库
        m.addOption(":file-caching=250")
        m.addOption(":live-caching=300")
    }

    private var settings: Map<String, Any?> = emptyMap()

    /** UI 层把当前设置表塞进来,装载新文件时要用(避免 core 反向依赖 AppState)。 */
    fun bindSettings(s: Map<String, Any?>) {
        settings = s
    }

    private fun int(v: Any?, d: Int): Int = when (v) {
        is Int -> v
        is Number -> v.toInt()
        is String -> v.toIntOrNull() ?: d
        else -> d
    }

    private fun bool(v: Any?, d: Boolean): Boolean = when (v) {
        is Boolean -> v
        is Number -> v.toInt() != 0
        is String -> v == "true" || v == "1"
        else -> d
    }

    private fun probeSize(path: String) {
        videoW = 0; videoH = 0
        val mmr = MediaMetadataRetriever()
        try {
            mmr.setDataSource(path)
            videoW = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)
                ?.toIntOrNull() ?: 0
            videoH = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)
                ?.toIntOrNull() ?: 0
            val rot = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)
                ?.toIntOrNull() ?: 0
            if (rot == 90 || rot == 270) {
                val t = videoW; videoW = videoH; videoH = t
            }
        } catch (e: Exception) {
            // 探不到就算了,少个分辨率标签不影响播放
        } finally {
            try {
                mmr.release()
            } catch (e: Exception) {
                // ignore
            }
        }
    }

    fun play() {
        val p = player ?: return
        try {
            if (!p.isPlaying) p.play()
            // 从暂停恢复时 MediaCodec 会重建 vout;经历旋转换层(SurfaceView↦
            // TextureView↦SurfaceView)后,不主动推一下就会绑到旧 surface →
            // 有声无画面。updateVideoSurfaces 把当前布局重新交给 vout。
            p.updateVideoSurfaces()
        } catch (e: Exception) {
            Log.error("play 失败", e)
        }
    }

    fun pause() {
        try {
            player?.pause()
        } catch (e: Exception) {
            Log.error("pause 失败", e)
        }
    }

    fun isPlaying(): Boolean = try {
        player?.isPlaying == true
    } catch (e: Exception) {
        false
    }

    fun stop() {
        try {
            player?.stop()
        } catch (e: Exception) {
            Log.error("stop 失败", e)
        }
        try {
            media?.release()
        } catch (e: Exception) {
            // 已经释放过
        }
        media = null
        loaded = false
    }

    fun seekTo(sec: Double) {
        val p = player ?: return
        if (!loaded) {
            pendingSeek = sec
            return
        }
        try {
            val ms = (sec * 1000).toLong()
            p.setTime(ms, true)          // 第二个参数=true:允许精度换速度
            lastTimeMs = ms
        } catch (e: Exception) {
            Log.error("seek 失败", e)
        }
    }

    fun position(): Double {
        val p = player ?: return 0.0
        return try {
            (if (lastTimeMs > 0) lastTimeMs else p.time) / 1000.0
        } catch (e: Exception) {
            0.0
        }
    }

    /**
     * VLC 报的原始位置(毫秒)。未进播放态时它是 -1,UI 拿它当"根本没起播"
     * 的判据(比 position() 可靠:position() 为 0 可能是真停在 0 秒)。
     */
    fun rawTime(): Long = try {
        player?.time ?: -1L
    } catch (e: Exception) {
        -1L
    }

    fun duration(): Double {
        val p = player ?: return 0.0
        return try {
            val l = if (lastLenMs > 0) lastLenMs else p.length
            if (l > 0) l / 1000.0 else 0.0
        } catch (e: Exception) {
            0.0
        }
    }

    fun setVolume(v: Int) {
        volume = v
        try {
            player?.setVolume(v.coerceIn(0, 200))
        } catch (e: Exception) {
            Log.error("设音量失败", e)
        }
    }

    fun volume(): Int = volume

    fun setRate(r: Double) {
        try {
            player?.setRate(r.toFloat())
        } catch (e: Exception) {
            Log.error("设倍速失败", e)
        }
    }

    /**
     * 画面比例。VLC 的 ScaleType 正好覆盖母体那五档:
     *   keep→BEST_FIT  fill→FILL  stretch→FIT_SCREEN  16:9/4:3→同名枚举
     */
    fun setAspect(mode: String) {
        val p = player ?: return
        val t = when (mode) {
            "fill" -> MediaPlayer.ScaleType.SURFACE_FILL
            "stretch" -> MediaPlayer.ScaleType.SURFACE_FIT_SCREEN
            "16:9" -> MediaPlayer.ScaleType.SURFACE_16_9
            "4:3" -> MediaPlayer.ScaleType.SURFACE_4_3
            else -> MediaPlayer.ScaleType.SURFACE_BEST_FIT
        }
        try {
            p.setVideoScale(t)
        } catch (e: Exception) {
            Log.error("设比例失败", e)
        }
    }

    // libVLC 的 getSpuTracks()/getAudioTracks() 会把"Disable"(id=-1)也算一条,
    // 面板里自己已经有一项"关闭"了,不过滤会重复
    fun subTracks(): List<Track> = try {
        (player?.spuTracks ?: emptyArray()).filter { it.id >= 0 }
            .map { Track(it.id, it.name ?: "") }
    } catch (e: Exception) {
        emptyList()
    }

    fun audioTracks(): List<Track> = try {
        (player?.audioTracks ?: emptyArray()).filter { it.id >= 0 }
            .map { Track(it.id, it.name ?: "") }
    } catch (e: Exception) {
        emptyList()
    }

    fun currentSub(): Int = try {
        player?.spuTrack ?: -1
    } catch (e: Exception) {
        -1
    }

    fun currentAudio(): Int = try {
        player?.audioTrack ?: -1
    } catch (e: Exception) {
        -1
    }

    fun selectSub(id: Int) {
        try {
            player?.setSpuTrack(id)
        } catch (e: Exception) {
            Log.error("选字幕失败", e)
        }
    }

    fun selectAudio(id: Int) {
        try {
            player?.setAudioTrack(id)
        } catch (e: Exception) {
            Log.error("选音轨失败", e)
        }
    }

    fun setSubVisible(v: Boolean) {
        try {
            if (v) {
                val cur = player?.spuTrack ?: -1
                if (cur < 0) selectSub(subTracks().firstOrNull()?.id ?: -1)
            } else {
                selectSub(-1)
            }
        } catch (e: Exception) {
            Log.error("字幕开关失败", e)
        }
    }

    fun setSubDelay(sec: Double) {
        try {
            player?.setSpuDelay((sec * 1_000_000).toLong())
        } catch (e: Exception) {
            Log.error("字幕延迟失败", e)
        }
    }

    /** 字幕大小/编码没有运行时接口,记下来等下次装载生效(界面会给提示)。 */
    fun needReload(): Boolean = loaded

    /** 外挂字幕:type 0 = SUBTITLE(对应 libvlc_media_slave_type 的第一个枚举)。 */
    fun addSubtitle(path: String, select: Boolean = true) {
        try {
            player?.addSlave(0, Uri.fromFile(File(path)), select)
        } catch (e: Exception) {
            Log.error("挂字幕失败", e)
        }
    }

    fun release() {
        loadGen++
        try {
            probeExec.shutdownNow()
        } catch (e: Exception) {
            // ignore
        }
        try {
            detach()
            stop()
            player?.release()
        } catch (e: Exception) {
            Log.error("释放播放器失败", e)
        }
        player = null
        try {
            libVLC?.release()
        } catch (e: Exception) {
            // ignore
        }
        libVLC = null
        alive = false
    }
}
