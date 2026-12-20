package com.mumu.video.core

import android.util.Log as ALog
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 日志:落文件 + 同步进 logcat。
 *
 * 母体那台机器靠 SSH 看 /userdata 下的日志,安卓上没人会去翻私有目录,
 * 所以每条同时打 logcat(tag=MuMuVideo)—— 用户报问题时 `adb logcat -s MuMuVideo`
 * 就能拿到现场。文件仍保留(轮转 500KB×3),用于崩溃后回看。
 */
object Log {
    private const val MAX_BYTES = 512 * 1000
    private const val KEEP = 2
    private const val TAG = "MuMuVideo"

    @Volatile private var enabled = true
    @Volatile private var path: String? = null
    private var t0 = 0L
    private val lock = Any()
    private var keyCount = 0
    private var errCount = 0
    private val fmt = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US)

    /**
     * 落盘先攒在这个队列里,由后台线程一批写完。
     *
     * 原来是每条 `File(p).appendText()` —— 开文件+写+关三步,还是在调用线程
     * 上。起播一次要打十几条、触摸 down/up 各一条、长按快进每秒 8 条、心跳
     * 3 秒一条,全排在 UI/渲染线程等闪存,是"起播慢 + 拖条卡"的来头之一。
     * logcat 仍然同步打,`adb logcat -s MuMuVideo` 不受影响。
     */
    private val queue = java.util.concurrent.ConcurrentLinkedQueue<String>()
    @Volatile private var writer: Thread? = null

    fun init(extra: Map<String, Any?> = emptyMap()) {
        t0 = System.currentTimeMillis()
        path = try {
            Cfg.logFile.absolutePath
        } catch (e: Exception) {
            null
        }
        if (path == null) enabled = false
        rotate()
        log("==== %s v%s 启动 ====".format(Cfg.APP_NAME, Cfg.VERSION))
        log("os=Android %s  sdk=%d  abi=%s".format(
            android.os.Build.VERSION.RELEASE, android.os.Build.VERSION.SDK_INT,
            android.os.Build.SUPPORTED_ABIS.joinToString(",")))
        extra.forEach { (k, v) -> log("  $k = $v") }
    }

    private fun rotate() {
        synchronized(lock) {
            try {
                val p = path ?: return
                val f = File(p)
                if (!f.isFile || f.length() < MAX_BYTES) return
                val oldest = File("$p.$KEEP")
                if (oldest.exists()) oldest.delete()
                for (i in KEEP - 1 downTo 1) {
                    val src = File("$p.$i")
                    if (src.exists()) src.renameTo(File("$p.${i + 1}"))
                }
                f.renameTo(File("$p.1"))
            } catch (e: Exception) {
                // 日志轮转失败不该影响任何东西
            }
        }
    }

    fun log(msg: String, level: String = "I") {
        val up = if (t0 > 0) "%.1fs".format((System.currentTimeMillis() - t0) / 1000.0)
        else stamp()
        val line = "[$level] $up $msg"
        ALog.i(TAG, line)
        if (!enabled) return
        queue.add("${stamp()} $line\n")
        ensureWriter()
    }

    /** SimpleDateFormat 不是线程安全的(渲染线程与缩略图线程都会写日志)。 */
    private fun stamp(): String = synchronized(fmt) { fmt.format(Date()) }

    private fun ensureWriter() {
        synchronized(lock) {
            if (writer?.isAlive == true) return
            val t = Thread { flushLoop() }
            t.isDaemon = true
            t.name = "mumu-log"
            writer = t
            t.start()
        }
    }

    /** 空转约 2s 后自己收摊;下次再写日志会重新拉起来,不长期占线程。 */
    private fun flushLoop() {
        var idle = 0
        while (idle < 50) {
            val first = queue.poll()
            if (first == null) {
                idle++
                try { Thread.sleep(40) } catch (e: InterruptedException) { return }
                continue
            }
            idle = 0
            val sb = StringBuilder(first)
            while (true) { sb.append(queue.poll() ?: break) }
            synchronized(lock) {
                try {
                    val p = path ?: return
                    java.io.FileWriter(p, true).use { it.write(sb.toString()) }
                } catch (e: Exception) {
                    enabled = false
                }
            }
        }
    }

    /** 退出前把队列里的同步落盘,否则最后几条现场(含崩溃前线索)会丢。 */
    fun flush() {
        val sb = StringBuilder()
        while (true) { sb.append(queue.poll() ?: break) }
        if (sb.isEmpty()) return
        synchronized(lock) {
            try {
                val p = path ?: return
                java.io.FileWriter(p, true).use { it.write(sb.toString()) }
            } catch (e: Exception) {
                enabled = false
            }
        }
    }

    /** 按键事件:合并计数,避免刷屏(与母体一致)。 */
    fun key(name: String) {
        keyCount++
        if (keyCount <= 40 || keyCount % 20 == 0) log("key #$keyCount $name", "K")
    }

    fun error(where: String, exc: Throwable? = null) {
        errCount++
        if (exc == null) {
            log("ERROR $where", "E")
            ALog.e(TAG, "ERROR $where")
            return
        }
        log("ERROR $where: $exc", "E")
        ALog.e(TAG, "ERROR $where", exc)
    }

    fun heartbeat(fields: Map<String, Any?>) {
        val order = listOf("page", "mode", "pos", "dur", "play", "load", "fps", "idx", "err")
        val parts = ArrayList<String>()
        order.forEach { fields[it]?.let { v -> parts.add("$it=$v") } }
        fields.forEach { (k, v) -> if (k !in order && v != null) parts.add("$k=$v") }
        log("heartbeat " + parts.joinToString(" "), "H")
    }

    fun stats(): Map<String, Int> = mapOf("key" to keyCount, "err" to errCount)

    fun tail(n: Int = 60): List<String> = try {
        val p = path ?: return emptyList()
        File(p).readLines().takeLast(n)
    } catch (e: Exception) {
        emptyList()
    }
}
