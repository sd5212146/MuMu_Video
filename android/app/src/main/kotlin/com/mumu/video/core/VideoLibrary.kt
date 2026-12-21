package com.mumu.video.core

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** 一条视频。字段与母体 core/vlibrary.py 的 Video 对齐。 */
class Video(
    val path: String,
    val name: String,
    val folder: String,
    val ext: String,
    val size: Long,
    val mtime: Long,
    var dur: Double = 0.0,
) {
    fun sizeText(): String {
        val mb = size / 1048576.0
        return if (mb >= 1024) "%.1f GB".format(mb / 1024.0) else "%.0f MB".format(mb)
    }

    fun durText(): String = if (dur > 0) fmtTime(dur) else "--:--"
}

fun fmtTime(sec: Double): String {
    val s = sec.toInt().coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val ss = s % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, ss) else "%d:%02d".format(m, ss)
}

/** 一个分组行:收藏 / 最近 / 全部 / 各目录。 */
data class Group(
    val key: String,
    val name: String,
    val n: Int,
    val icon: String,
    val sub: String = "",
)

/**
 * 视频库:扫描、分组、收藏、断点、缩略图。
 *
 * 与母体最大的不同是抽帧工具:母体调 ffmpeg 子进程(设备上还得先解决
 * fontconfig 撞库),安卓直接用系统 MediaMetadataRetriever —— 它是硬件
 * 解码路径,快且零依赖。代价是只认系统能解的容器:wmv/rmvb 之类抽不出
 * 缩略图(列表会退回胶片占位图,但播放仍然正常,因为播放走 libVLC)。
 */
class VideoLibrary(private val ctx: Context) {
    val videos = ArrayList<Video>()
    var byFolder = LinkedHashMap<String, ArrayList<Video>>()
        private set
    var scanning = false
        private set
    var rootsDesc = ""
        private set

    private val favs: MutableList<String> = Store.loadFavs()
    private val db = Store.loadDb()
    val pos: MutableMap<String, MutableMap<String, Double>> = db.pos
    val durs: MutableMap<String, Double> = db.durs
    val recent: MutableList<String> = db.recent

    /**
     * 大库卡顿的根源:界面每帧都要拿分组表与当前列表,而这两个函数原本
     * 每次调用都重建全量集合(文件夹页要给每行判收藏/续播,分组页要数
     * 每个夹子多少条)。视频上千时等于每秒几十万次哈希 + 整表拷贝。
     *
     * 统一用一个版本号失效:库/收藏/最近 任一变了就 +1,下面几个缓存自动作废。
     * ⚠ videosOf() 现在返回的是**共享缓存列表**,调用处只能读不能改。
     */
    private var ver = 1
    private var groupsVer = -1
    private var groupsCache: List<Group> = emptyList()
    private var listVer = -1
    private val listCache = HashMap<String, List<Video>>()
    private val pathIdx = HashMap<String, Video>()
    private val favSet = HashSet<String>().apply { addAll(favs) }

    private fun invalidate() {
        synchronized(this) {
            ver++
            groupsVer = -1
            listVer = -1
            listCache.clear()
        }
    }

    private val thumbMem = object : LinkedHashMap<String, Bitmap?>(64, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Bitmap?>?) =
            size > THUMB_MEM_MAX
    }
    private val thumbLock = Any()
    private val pending = LinkedHashSet<String>()
    private val working = AtomicBoolean(false)
    private val exec = Executors.newSingleThreadExecutor()
    private val fileCache = HashMap<String, File>()
    private var thumbDirOk = false
    private var thumbDirChecked = false

    // ---- 扫描 ----
    private fun pickRoots(full: Boolean): List<File> {
        if (!full) {
            val v = Storage.videoRoots(ctx)
            if (v.isNotEmpty()) return v
        }
        return Storage.allRoots(ctx)
    }

    fun scan(full: Boolean = false) {
        scanning = true
        val roots = pickRoots(full)
        rootsDesc = roots.joinToString(",") { it.name.ifEmpty { it.path } }
        Log.log("扫描开始 根=${roots.joinToString(",") { it.path }} 整卡=$full")
        val out = ArrayList<Video>()
        val seen = HashSet<String>()
        val t0 = System.currentTimeMillis()
        for (root in roots) walk(root, out, seen, 0)
        out.sortWith(compareBy({ it.folder.lowercase() }, { it.name.lowercase() }))
        synchronized(this) {
            videos.clear()
            videos.addAll(out)
            reindex()
            pathIdx.clear()
            for (v in out) pathIdx[v.path] = v
            synchronized(fileCache) { fileCache.clear() }
            invalidate()
        }
        scanning = false
        Log.log("扫描完成 %d 个视频,用时 %.1fs".format(
            out.size, (System.currentTimeMillis() - t0) / 1000.0))
    }

    private fun walk(dir: File, out: ArrayList<Video>, seen: HashSet<String>, depth: Int) {
        if (depth > 8) return
        val kids = try {
            dir.listFiles()
        } catch (e: Exception) {
            null
        } ?: return
        for (f in kids) {
            val nm = f.name
            if (f.isDirectory) {
                if (nm.startsWith(".")) continue
                if (nm.lowercase() in Cfg.SKIP_DIR_NAMES) continue
                if (Cfg.SUB_DIR_NAMES.any { it.equals(nm, true) }) continue
                walk(f, out, seen, depth + 1)
            } else {
                val dot = nm.lastIndexOf('.')
                if (dot <= 0) continue
                val ext = nm.substring(dot).lowercase()
                if (ext !in Cfg.VIDEO_EXTS) continue
                val full = f.absolutePath
                if (!seen.add(full)) continue
                val st = try { f.length() } catch (e: Exception) { 0L }
                if (st < 64 * 1024) continue          // 小于 64KB 多半是残文件
                out.add(Video(full, nm.substring(0, dot), f.parent ?: "", ext,
                              st, f.lastModified(), durs[full] ?: 0.0))
            }
        }
    }

    private fun reindex() {
        val by = LinkedHashMap<String, ArrayList<Video>>()
        for (v in videos) by.getOrPut(v.folder) { ArrayList() }.add(v)
        byFolder = by
    }

    fun count(): Int = videos.size

    // ---- 分组 ----
    fun folderGroups(): List<Group> {
        synchronized(this) { if (groupsVer == ver) return groupsCache }
        val out = buildGroups()
        synchronized(this) { groupsVer = ver; groupsCache = out }
        return out
    }

    private fun buildGroups(): List<Group> {
        // pathIdx 的键就是"当前扫到的路径集",不再另建一份全量 HashSet
        val lib = pathIdx
        val nFav = LinkedHashSet(favs).count { lib.containsKey(it) }
        val nRec = LinkedHashSet(recent).count { lib.containsKey(it) }
        val out = ArrayList<Group>()
        out.add(Group("__fav__", "我的收藏", nFav, "heart"))
        out.add(Group("__recent__", "最近播放", nRec, "recent"))
        out.add(Group("__all__", "全部视频", videos.size, "list"))
        for (folder in byFolder.keys.sortedBy { it.lowercase() }) {
            val vids = byFolder[folder] ?: continue
            val name = folder.trimEnd('/', File.separatorChar)
                .substringAfterLast(File.separatorChar)
                .ifEmpty { folder }
            out.add(Group(folder, name, vids.size, "folder_video", Storage.labelOf(folder)))
        }
        return out
    }

    /** 按路径拿条目(O(1);以前是 firstOrNull 逐条比对,背后台线程每张缩略图跑一遍)。 */
    fun findByPath(path: String): Video? = synchronized(this) { pathIdx[path] }

    fun videosOf(key: String): List<Video> {
        synchronized(this) {
            if (listVer != ver) { listVer = ver; listCache.clear() }
            listCache[key]?.let { return it }
            val out = buildVideosOf(key)
            listCache[key] = out
            return out
        }
    }

    private fun buildVideosOf(key: String): List<Video> = when (key) {
        "__all__" -> ArrayList(videos)
        "__fav__" -> LinkedHashSet(favs).mapNotNull { pathIdx[it] }
        "__recent__" -> LinkedHashSet(recent).mapNotNull { pathIdx[it] }
        else -> ArrayList(byFolder[key] ?: emptyList())
    }

    // ---- 收藏 ----
    fun isFav(path: String): Boolean = favSet.contains(path)

    fun toggleFav(path: String): Boolean {
        if (favs.contains(path)) favs.remove(path) else {
            favs.add(0, path)
            while (favs.size > 500) favs.removeAt(favs.size - 1)
        }
        favSet.clear()
        favSet.addAll(favs)
        Store.saveFavs(favs)
        invalidate()
        return favs.contains(path)
    }

    // ---- 断点 / 最近 ----
    /** 播完或快播完就忘掉断点,下次从头放(母体同规则)。 */
    fun remember(path: String, position: Double, duration: Double) {
        if (duration > 0 && position > 0 && position >= duration - 5.0) {
            pos.remove(path)
        } else if (position > 5.0) {
            pos[path] = linkedMapOf(
                "pos" to round1(position),
                "dur" to round1(duration),
                "t" to (System.currentTimeMillis() / 1000.0),
            )
        }
        recent.remove(path)
        recent.add(0, path)
        while (recent.size > 60) recent.removeAt(recent.size - 1)
        Store.saveDb(Store.Db(pos, durs, recent))
        invalidate()      // 最近播放的顺序变了,__recent__ 列表与计数得重算
    }

    private fun round1(v: Double): Double = Math.round(v * 10.0) / 10.0

    fun resumeOf(path: String): Double {
        val rec = pos[path] ?: return 0.0
        val p = rec["pos"] ?: 0.0
        val d = rec["dur"] ?: 0.0
        return if (d <= 0.0 || p < d - 5.0) p else 0.0
    }

    fun forget(path: String) {
        pos.remove(path)
        Store.saveDb(Store.Db(pos, durs, recent))
    }

    /** 播放中探到的时长回填,返回是否是新值。 */
    fun setDur(path: String, dur: Double): Boolean {
        if (dur <= 0 || Math.abs((durs[path] ?: 0.0) - dur) < 0.5) return false
        durs[path] = round1(dur)
        // 缓存列表里存的是同一个 Video 对象,改字段就可见,不用失效缓存
        findByPath(path)?.dur = durs[path]!!
        Store.saveDb(Store.Db(pos, durs, recent))
        return true
    }

    // ---- 缩略图 ----
    private fun cacheName(path: String, size: Long, w: Int, h: Int): String {
        val md = MessageDigest.getInstance("MD5")
        val dig = md.digest(("$path|$size|$w".toByteArray()))
        val hex = dig.joinToString("") { "%02x".format(it) }
        // 存的是 JPEG(缩略图不需要透明通道,体积差三倍),后缀如实写
        return "${hex.take(16)}_${w}x$h.jpg"
    }

    fun thumbFile(v: Video, w: Int, h: Int): File {
        // 缓存名要算 MD5,而渲染路径每帧都可能走到这里 —— 按 path+尺寸记一次
        val key = "${v.path}|$w|$h"
        val hit = synchronized(fileCache) { fileCache[key] }
        if (hit != null) return hit
        val f = File(Cfg.thumbDir, cacheName(v.path, v.size, w, h))
        synchronized(fileCache) { fileCache[key] = f }
        return f
    }

    /** 缓存目录存在性只查一次(以前每行每帧 stat 一遍)。 */
    private fun thumbDirReady(): Boolean {
        if (thumbDirChecked) return thumbDirOk
        thumbDirOk = try { Cfg.thumbDir.isDirectory } catch (e: Exception) { false }
        thumbDirChecked = true
        return thumbDirOk
    }

    /** 是否已有缩略图缓存(只查文件,不解码)。 */
    fun hasThumb(v: Video, w: Int = THUMB_W, h: Int = THUMB_H): Boolean {
        val f = thumbFile(v, w, h)
        return f.isFile && f.length() > 0
    }

    /** 是否正在生成缩略图(有排队或在跑)。顶栏「获取缩略图 X/Y」据此显隐。 */
    fun isWorking(): Boolean =
        working.get() || synchronized(pending) { pending.isNotEmpty() }

    /** 只读缓存,不生成(渲染路径每帧都会调,必须便宜)。 */
    fun loadThumb(v: Video, w: Int, h: Int): Bitmap? {
        if (!thumbDirReady()) return null
        val key = "${v.path}|$w"
        synchronized(thumbLock) {
            if (thumbMem.containsKey(key)) return thumbMem[key]
        }
        val f = thumbFile(v, w, h)
        var bmp: Bitmap? = null
        if (f.isFile && f.length() > 0) {
            val opt = BitmapFactory.Options().apply {
                // 缩略图不需要透明通道:RGB_565 省一半内存,解码也快一截
                inPreferredConfig = Bitmap.Config.RGB_565
            }
            bmp = try {
                BitmapFactory.decodeFile(f.absolutePath, opt)
            } catch (e: Exception) {
                null
            }
        }
        // LRU 自己逐出最旧的。以前是"满 60 就 clear 整表":一屏+预读牵进 60 条后,
        // 下一帧又把正在显示的全丢了 → 长列表滚动时逐帧重解码 JPEG,卡得飞起。
        // 不 recycle:被逐出的那张可能仍被上一帧引用。
        // ⚠ 只缓存成功的图:null 不能缓存 —— 负缓存后缩略图生成出来了这里仍
        //   一直返回旧的 null(H700/MIYOO 同款:视频库生成完、切播放页仍无图)
        if (bmp != null) synchronized(thumbLock) { thumbMem[key] = bmp }
        return bmp
    }

    /** 把当前页可见项排进生成队列(去重,按可见顺序)。 */
    fun queueThumbs(paths: List<String>) {
        synchronized(pending) {
            pending.clear()
            pending.addAll(paths)
        }
        kick()
    }

    fun queueOne(path: String) {
        synchronized(pending) { if (!pending.contains(path)) pending.add(path) }
        kick()
    }

    private fun kick() {
        if (!working.compareAndSet(false, true)) return
        exec.execute { pump() }
    }

    private fun pump() {
        try {
            while (true) {
                val path = synchronized(pending) { pending.firstOrNull() }
                if (path == null) {
                    // 先松手再复查一次:防止"刚判空就有人塞新任务结果看到 working=true
                    // 就不 kick"的丢唤醒(queueThumbs 会先改 pending 再调 kick)
                    working.set(false)
                    if (synchronized(pending) { pending.isEmpty() }) return
                    if (!working.compareAndSet(false, true)) return
                    continue
                }
                synchronized(pending) { pending.remove(path) }
                val v = findByPath(path) ?: continue
                ensureThumb(v)
            }
        } catch (e: Exception) {
            Log.error("缩略图线程异常", e)
            working.set(false)
        }
    }

    /** 生成一张缩略图(阻塞,只可在后台线程调)。返回是否新文件。 */
    fun ensureThumb(v: Video, w: Int = THUMB_W, h: Int = THUMB_H): Boolean {
        val f = thumbFile(v, w, h)
        if (f.isFile && f.length() > 0) return false
        val bmp = grabFrame(v, w, h) ?: return false
        return try {
            val tmp = File(f.absolutePath + ".tmp")
            tmp.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 82, it) }
            if (f.exists()) f.delete()
            tmp.renameTo(f)
            synchronized(thumbLock) { thumbMem.remove("${v.path}|$w") }
            true
        } catch (e: Exception) {
            Log.error("写缩略图失败", e)
            false
        } finally {
            bmp.recycle()
        }
    }

    /** 顺手把时长也探回来:抽帧本来就要打开文件。 */
    private fun grabFrame(v: Video, w: Int, h: Int): Bitmap? {
        val mmr = MediaMetadataRetriever()
        return try {
            mmr.setDataSource(ctx, Uri.fromFile(File(v.path)))
            if (v.dur <= 0) {
                val d = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                    ?.toLongOrNull() ?: 0L
                if (d > 0) setDur(v.path, d / 1000.0)
            }
            val us = ((if (v.dur > 2) v.dur * 0.15 else 1.0) * 1_000_000).toLong()
            // 缩略图不需要精确到帧:OPTION_CLOSEST 要从上一个关键帧解码到目标时间,
            // 长视频要解几千帧(秒级);CLOSEST_SYNC 直接取最近关键帧,快一个数量级。
            val bmp = if (Build.VERSION.SDK_INT >= 27) {
                mmr.getScaledFrameAtTime(us, MediaMetadataRetriever.OPTION_CLOSEST_SYNC, w, h)
            } else {
                @Suppress("DEPRECATION")
                val raw = mmr.getFrameAtTime(us, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                raw?.let { scale(it, w, h) }
            }
            bmp?.let { padTo(it, w, h) }
        } catch (e: Exception) {
            null
        } finally {
            try {
                mmr.release()
            } catch (e: Exception) {
                // ignore
            }
        }
    }

    private fun scale(bmp: Bitmap, w: Int, h: Int): Bitmap {
        val r = minOf(w.toFloat() / bmp.width, h.toFloat() / bmp.height)
        return Bitmap.createScaledBitmap(
            bmp, (bmp.width * r).toInt().coerceAtLeast(1),
            (bmp.height * r).toInt().coerceAtLeast(1), true)
    }

    /** 居中贴到固定画布上(黑边),避免不同比例的视频把格子撑变形。 */
    private fun padTo(bmp: Bitmap, w: Int, h: Int): Bitmap {
        if (bmp.width == w && bmp.height == h) return bmp
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val canvas = android.graphics.Canvas(out)
        canvas.drawColor(android.graphics.Color.BLACK)
        val r = minOf(w.toFloat() / bmp.width, h.toFloat() / bmp.height)
        val nw = (bmp.width * r).toInt().coerceAtLeast(1)
        val nh = (bmp.height * r).toInt().coerceAtLeast(1)
        canvas.drawBitmap(bmp, (w - nw) / 2f, (h - nh) / 2f, null)
        if (bmp != out) bmp.recycle()
        return out
    }

    fun clearThumbCache(): Int {
        var n = 0
        try {
            Cfg.thumbDir.listFiles()?.forEach { if (it.isFile && it.delete()) n++ }
        } catch (e: Exception) {
            Log.error("清缓存失败", e)
        }
        synchronized(thumbLock) { thumbMem.clear() }
        synchronized(fileCache) { fileCache.clear() }
        thumbDirChecked = false
        return n
    }

    companion object {
        const val THUMB_W = 320
        const val THUMB_H = 180

        /**
         * 内存里最多留多少张缩略图。RGB_565 下 320×180 约 113KB,48 张 ≈ 5.4MB。
         * 要盖住"一屏宫格(最多 4×6=24)+ 上下预读 + 播放页队列一列",又不能吃太多。
         */
        const val THUMB_MEM_MAX = 48
    }
}
