package com.mumu.video.core

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager

/**
 * 桌面图标样式切换。
 *
 * 为什么要做成可切换:同一套图标资源在不同启动器上画出来不一样 —— 实测同一个
 * APK 在安卓 12 那台(吃 legacy 整图)与安卓 13 HiBy M300(Launcher3,吃 adaptive
 * 两层 + 只露居中 72dp)上,图形大小差一截。再怎么按标准反推也覆盖不了各家
 * 遮罩/缩放策略,所以把几种画法都烘进 APK,让用户挑一个在这台机器上好看的。
 *
 * 机制:桌面入口(MAIN/LAUNCHER)不挂在 MainActivity 上,而是挂在三个
 * activity-alias 上,各自 `android:icon` 指向一套资源;切换 = 启用其中一个、
 * 禁用其余(`DONT_KILL_APP`,当前进程不动)。启动时再按设置里的值对齐一次,
 * 覆盖"APK 升级后 alias 状态回到清单默认"这种情况。
 */
object IconStyle {
    /** 与 Cfg.ICON_STYLE_NAMES 一一对应;名字即 AndroidManifest 里的 activity-alias。 */
    val ALIASES = listOf("LauncherIconFill", "LauncherIconCompact", "LauncherIconFlat")

    private fun comp(ctx: Context, name: String) =
        ComponentName(ctx.packageName, ctx.packageName + "." + name)

    /** alias 当前是否真的对桌面可见(清单里 enabled=false 时系统返回 DEFAULT)。 */
    private fun isEnabled(ctx: Context, name: String): Boolean {
        val pm = ctx.packageManager
        return when (pm.getComponentEnabledSetting(comp(ctx, name))) {
            PackageManager.COMPONENT_ENABLED_STATE_ENABLED -> true
            PackageManager.COMPONENT_ENABLED_STATE_DISABLED -> false
            else -> try {
                pm.getActivityInfo(comp(ctx, name), 0).enabled
            } catch (e: Exception) {
                false
            }
        }
    }

    /** 让第 idx 个样式生效;已经是目标状态就不重复调,免得桌面图标闪一下。 */
    fun apply(ctx: Context, idx: Int) {
        if (idx < 0 || idx >= ALIASES.size) return
        val pm = ctx.packageManager
        for ((i, name) in ALIASES.withIndex()) {
            val want = i == idx
            if (isEnabled(ctx, name) == want) continue
            try {
                pm.setComponentEnabledSetting(
                    comp(ctx, name),
                    if (want) PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                    else PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                    PackageManager.DONT_KILL_APP)
            } catch (e: Exception) {
                Log.error("切换桌面图标失败($name)", e)
            }
        }
    }

    /** 读系统当前状态(用于自检;拿不到就回 0)。 */
    fun current(ctx: Context): Int {
        val i = ALIASES.indexOfFirst { isEnabled(ctx, it) }
        return if (i < 0) 0 else i
    }
}
