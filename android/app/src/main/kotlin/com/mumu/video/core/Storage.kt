package com.mumu.video.core

import android.content.Context
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.os.storage.StorageVolume
import java.io.File

/**
 * 存储:找到"该扫哪儿"。
 *
 * 掌机的存储布局比 Linux 版乱:内置存储是 /storage/emulated/0,TF 卡可能是
 * /storage/sdcard1、/storage/XXXX-XXXX(UUID),有些盒子还挂 U 盘。而且安卓
 * 11+ 不给"所有文件访问"权限时这些目录根本读不了。所以这里做两件事:
 *   1) 权限判定 —— 没有全文件权限就明确告诉界面层"只能扫到公共目录";
 *   2) 卷枚举 —— StorageManager 为主,再兜几个社区里常见的固定路径。
 */
object Storage {

    fun primaryDir(ctx: Context): File? = try {
        Environment.getExternalStorageDirectory()?.takeIf { it.isDirectory }
    } catch (e: Exception) {
        null
    }

    /** 是否拿到了读整张卡的权限。 */
    fun hasAllAccess(ctx: Context): Boolean = try {
        if (Build.VERSION.SDK_INT >= 30) {
            Environment.isExternalStorageManager()
        } else {
            ctx.checkSelfPermission(android.Manifest.permission.READ_EXTERNAL_STORAGE) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED
        }
    } catch (e: Exception) {
        false
    }

    /** 一个卷:挂载点 + 给人看的名字。 */
    data class Vol(val dir: File, val label: String, val removable: Boolean)

    fun volumes(ctx: Context): List<Vol> {
        val out = LinkedHashMap<String, Vol>()
        try {
            val sm = ctx.getSystemService(Context.STORAGE_SERVICE) as? StorageManager
            if (sm != null && Build.VERSION.SDK_INT >= 24) {
                for (v in sm.storageVolumes) {
                    val d = volumeDir(v) ?: continue
                    if (!d.isDirectory) continue
                    val label = if (v.isPrimary && !v.isRemovable) "内置存储"
                    else if (v.isRemovable) "SD卡" else "内部"
                    out.putIfAbsent(d.absolutePath, Vol(d, label, v.isRemovable))
                }
            }
        } catch (e: Exception) {
            Log.log("StorageManager 枚举失败: " + (e.message ?: e.javaClass.simpleName))
        }
        primaryDir(ctx)?.let { out.putIfAbsent(it.absolutePath, Vol(it, "内置存储", false)) }
        // 兜底:部分固件不把第二张卡报进 storageVolumes
        for (p in listOf("/storage/sdcard1", "/storage/sdcard2", "/storage/usbdisk",
                         "/storage/external_SD", "/mnt/media_rw")) {
            val f = File(p)
            if (f.isDirectory && out.keys.none { it.startsWith(p) }) {
                out.putIfAbsent(f.absolutePath, Vol(f, "外接存储", true))
            }
        }
        // UUID 形式的可移动卷(形如 /storage/1234-ABCD)
        try {
            File("/storage").listFiles()?.forEach { f ->
                if (f.isDirectory && f.name.matches(Regex("[0-9A-F]{4}-[0-9A-F]{4}"))) {
                    out.putIfAbsent(f.absolutePath, Vol(f, "SD卡", true))
                }
            }
        } catch (e: Exception) {
            // 没权限时 listFiles 直接返回 null,不算错误
        }
        return out.values.toList()
    }

    @Suppress("DEPRECATION")
    private fun volumeDir(v: StorageVolume): File? = try {
        v.directory
    } catch (e: Exception) {
        null
    }

    /** 优先扫这些常见视频目录;都没有时回落到整卡扫描。 */
    fun videoRoots(ctx: Context): List<File> {
        val found = ArrayList<File>()
        for (vol in volumes(ctx)) {
            for (sub in listOf("Video", "Movies", "DCIM/Camera", "Movie")) {
                val f = File(vol.dir, sub)
                if (f.isDirectory) found.add(f)
            }
        }
        return found
    }

    /** 整卡扫描的根(设置里"扫整张卡"用)。 */
    fun allRoots(ctx: Context): List<File> = volumes(ctx).map { it.dir }

    /** 卷标签,用于分组卡片上那行小字。 */
    fun labelOf(path: String): String {
        for (vol in lastVols) if (path.startsWith(vol.dir.absolutePath)) return vol.label
        return ""
    }

    private var lastVols: List<Vol> = emptyList()

    fun refresh(ctx: Context) {
        lastVols = volumes(ctx)
    }
}
