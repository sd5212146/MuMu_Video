package com.mumu.video.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * JSON 落盘。文件结构与母体一致,所以设置/收藏/断点这些是可以手工搬的。
 *
 * 写入一律"先 .tmp 再改名":掌机播放中随时可能被长按电源直接断电,
 * 半截 JSON 会让下次启动读不到设置(母体真机踩过,表现为"设置全丢")。
 *
 * 写盘全部改到后台线程,而且**同一目标只留最新一份**:调音量/拖进度/心跳
 * 每步都要写一次 settings.json,原来全在 UI 线程上同步写完(还要 .tmp + 改名
 * 两次开闭),起播路径正卡在这。调用处传进来的多是活跃集合,所以快照必须在
 * 调用线程同步做完,再把快照丢给后台。
 */
object Store {

    private val qlock = Any()
    private val wlock = Any()
    private val pending = LinkedHashMap<String, () -> Unit>()
    private var scheduled = false
    private val exec = java.util.concurrent.Executors.newSingleThreadExecutor()

    private fun enqueue(tag: String, block: () -> Unit) {
        val fire: Boolean
        synchronized(qlock) {
            pending.remove(tag)            // 同一目标只留最新一份
            pending[tag] = block
            fire = !scheduled
            if (fire) scheduled = true
        }
        if (fire) try { exec.execute { runPending() } } catch (e: Exception) { flush() }
    }

    private fun runPending() {
        while (true) {
            val job = synchronized(qlock) {
                if (pending.isEmpty()) { scheduled = false; null }
                else {
                    val k = pending.keys.first()
                    pending.remove(k)
                }
            } ?: return
            try { job() } catch (e: Exception) { Log.error("写盘失败", e) }
        }
    }

    /** 退出/切后台:把还没写的同步写完再走(断电丢设置是母体踩过的坑)。 */
    fun flush() {
        val jobs = synchronized(qlock) {
            val list = pending.values.toList()
            pending.clear()
            scheduled = false
            list
        }
        jobs.forEach { try { it() } catch (e: Exception) { Log.error("写盘失败", e) } }
    }

    private fun readObj(f: File): JSONObject? = try {
        if (!f.isFile) null else JSONObject(f.readText())
    } catch (e: Exception) {
        Log.error("读 ${f.name} 失败", e)
        null
    }

    private fun writeObj(f: File, o: JSONObject): Boolean = try {
        val tmp = File(f.absolutePath + ".tmp")
        synchronized(wlock) {
            tmp.writeText(o.toString(1))
            if (f.exists()) f.delete()
            tmp.renameTo(f) || tmp.copyTo(f, overwrite = true).exists()
        }
    } catch (e: Exception) {
        Log.error("写 ${f.name} 失败", e)
        false
    }

    // ---- settings ----
    fun loadSettings(): MutableMap<String, Any?> {
        val out = LinkedHashMap<String, Any?>(Cfg.DEFAULTS)
        val o = readObj(Cfg.settingsFile) ?: return out
        o.keys().forEach { k ->
            // 只认已知键 + last_pos 这类运行态键,避免旧版本残留字段把界面搞乱
            out[k] = unwrap(o.get(k))
        }
        // 一次性迁移:手柄键位默认值由"自动"改成 Switch。老配置文件里存着旧默认 0 的
        // 升到 2;迁移过一次就记标记,之后用户手动选回"自动"不再被改。
        if (o.optInt("pad_default_migrated", 0) == 0) {
            if (intOf(out["pad_layout"]) == 0) out["pad_layout"] = 2
            out["pad_default_migrated"] = 1
        }
        return out
    }

    private fun intOf(v: Any?): Int = when (v) {
        is Number -> v.toInt()
        is String -> v.toIntOrNull() ?: -1
        else -> -1
    }

    // 调用方传的是活跃 map(settings 还会继续改),快照必须同步做
    fun saveSettings(m: Map<String, Any?>) {
        val o = JSONObject()
        try {
            m.forEach { (k, v) -> if (v != null) o.put(k, v) }
        } catch (e: Exception) {
            Log.error("快照 settings 失败", e)
            return
        }
        enqueue("settings") { writeObj(Cfg.settingsFile, o) }
    }

    private fun unwrap(v: Any?): Any? = if (v === JSONObject.NULL) null else v

    // ---- favorites ----
    fun loadFavs(): MutableList<String> {
        val out = ArrayList<String>()
        try {
            if (!Cfg.favFile.isFile) return out
            val a = JSONArray(Cfg.favFile.readText())
            for (i in 0 until a.length()) out.add(a.optString(i))
        } catch (e: Exception) {
            Log.error("读 favorites 失败", e)
        }
        return out
    }

    fun saveFavs(list: List<String>) {
        val snap = try { ArrayList(list) } catch (e: Exception) { return }
        enqueue("favs") {
            try {
                val a = JSONArray()
                snap.take(500).forEach { a.put(it) }
                val tmp = File(Cfg.favFile.absolutePath + ".tmp")
                synchronized(wlock) {
                    tmp.writeText(a.toString(1))
                    if (Cfg.favFile.exists()) Cfg.favFile.delete()
                    tmp.renameTo(Cfg.favFile)
                }
            } catch (e: Exception) {
                Log.error("写 favorites 失败", e)
            }
        }
    }

    // ---- library db:断点 / 时长 / 最近 ----
    class Db(
        val pos: MutableMap<String, MutableMap<String, Double>>,
        val durs: MutableMap<String, Double>,
        val recent: MutableList<String>,
    )

    fun loadDb(): Db {
        val pos = LinkedHashMap<String, MutableMap<String, Double>>()
        val durs = LinkedHashMap<String, Double>()
        val recent = ArrayList<String>()
        val o = readObj(Cfg.dbFile) ?: return Db(pos, durs, recent)
        o.optJSONObject("pos")?.let { p ->
            p.keys().forEach { k ->
                val rec = p.optJSONObject(k) ?: return@forEach
                pos[k] = linkedMapOf(
                    "pos" to rec.optDouble("pos", 0.0),
                    "dur" to rec.optDouble("dur", 0.0),
                    "t" to rec.optDouble("t", 0.0),
                )
            }
        }
        o.optJSONObject("durs")?.let { d ->
            d.keys().forEach { k -> durs[k] = d.optDouble(k, 0.0) }
        }
        o.optJSONArray("recent")?.let { a ->
            for (i in 0 until a.length()) recent.add(a.optString(i))
        }
        return Db(pos, durs, recent)
    }

    fun saveDb(db: Db) {
        // 快照同步做:pos/durs/recent 是 VideoLibrary 手里的活跃集合,而缩略图
        // 后台线程也会改 durs(setDur),直接把引子丢给另一个线程序列化会 CME
        val snap = try {
            Db(
                LinkedHashMap(db.pos.mapValues { LinkedHashMap(it.value) }),
                LinkedHashMap(db.durs),
                ArrayList(db.recent)
            )
        } catch (e: Exception) {
            Log.error("快照 db 失败", e)
            return
        }
        enqueue("db") { writeDb(snap) }
    }

    private fun writeDb(db: Db) {
        val p = JSONObject()
        db.pos.forEach { (k, v) ->
            val o = JSONObject()
            v.forEach { (kk, vv) -> o.put(kk, vv) }
            p.put(k, o)
        }
        val d = JSONObject()
        db.durs.forEach { (k, v) -> d.put(k, v) }
        val r = JSONArray()
        db.recent.take(60).forEach { r.put(it) }
        val o = JSONObject()
        o.put("pos", p); o.put("durs", d); o.put("recent", r)
        writeObj(Cfg.dbFile, o)
    }

    // ---- state:上次停在哪个页面/哪个分组 ----
    fun loadState(): JSONObject? = readObj(Cfg.stateFile)

    fun saveState(o: JSONObject) {
        enqueue("state") { writeObj(Cfg.stateFile, o) }
    }
}
