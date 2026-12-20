package com.mumu.video.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * JSON 落盘。文件结构与母体一致,所以设置/收藏/断点这些是可以手工搬的。
 *
 * 写入一律"先 .tmp 再改名":掌机播放中随时可能被长按电源直接断电,
 * 半截 JSON 会让下次启动读不到设置(母体真机踩过,表现为"设置全丢")。
 */
object Store {

    private fun readObj(f: File): JSONObject? = try {
        if (!f.isFile) null else JSONObject(f.readText())
    } catch (e: Exception) {
        Log.error("读 ${f.name} 失败", e)
        null
    }

    private fun writeObj(f: File, o: JSONObject): Boolean = try {
        val tmp = File(f.absolutePath + ".tmp")
        tmp.writeText(o.toString(1))
        if (f.exists()) f.delete()
        tmp.renameTo(f) || tmp.copyTo(f, overwrite = true).exists()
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
        return out
    }

    // 写入口全部同步:UI 线程(remember/设置)和缩略图后台线程(setDur)会同时写
    @Synchronized
    fun saveSettings(m: Map<String, Any?>) {
        val o = JSONObject()
        m.forEach { (k, v) -> if (v != null) o.put(k, v) }
        writeObj(Cfg.settingsFile, o)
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
        try {
            val a = JSONArray()
            list.take(500).forEach { a.put(it) }
            val tmp = File(Cfg.favFile.absolutePath + ".tmp")
            tmp.writeText(a.toString(1))
            if (Cfg.favFile.exists()) Cfg.favFile.delete()
            tmp.renameTo(Cfg.favFile)
        } catch (e: Exception) {
            Log.error("写 favorites 失败", e)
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

    @Synchronized
    fun saveDb(db: Db) {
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

    @Synchronized
    fun saveState(o: JSONObject) {
        writeObj(Cfg.stateFile, o)
    }
}
