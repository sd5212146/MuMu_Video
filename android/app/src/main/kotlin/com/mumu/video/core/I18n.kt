package com.mumu.video.core

/**
 * 翻译:中文原文当 key,英文表里查不到就回退中文(与母体 tr() 完全一致)。
 *
 * 表体在 I18nGen.kt,由 Dev/tools/gen_android_tables.py 从 h700/core/i18n.py 生成 ——
 * 手抄三百多条一定会漏,漏了就是英文界面冒中文。
 */
/**
 * 安卓端新增/改写的文案。
 * I18nGen.kt 只覆盖母体那张表(由脚本生成,不要手改),这里手工维护
 * 安卓特有的条目(界面缩放、存储权限、触摸提示等)。
 * 查词顺序:EnTable(母体) → 这里 → 回退中文。
 */
private val ANDROID_EN: Map<String, String> = mapOf(
    // 设置项
    "界面缩放" to "UI Scale",
    "字和行高整体放大/缩小,立即生效" to "Scale all text and rows; takes effect immediately",
    "紧凑" to "Compact",
    "标准" to "Standard",
    "宽松" to "Large",
    "倍速" to "Speed",
    "当前播放立即生效,重启后回到 1x" to "Applies now; resets to 1x after restart",
    "硬解省电、解 1080p 更稳;软解兼容性最好。切换后需重新选片" to
        "HW decode saves power; SW is most compatible. Re-pick a video after switching",
    "顶部显示提示;关闭后该行显示时间/电量" to "Show hints on top; off shows time/battery",
    "存储权限" to "Storage permission",
    "读不到 TF 卡时点这里" to "Tap here if the SD card is not detected",
    // 触摸提示条
    "点按" to "Tap",
    "左右滑" to "Swipe ↔",
    "竖滑" to "Swipe ↕",
    "返回键" to "Back key",
    "点画面" to "Tap video",
    "点列表" to "Tap list",
    "回上层" to "Back",
    "长按" to "Long press",
    // 播放页文案
    "点画面全屏" to "Tap video for fullscreen",
    "点列表换集" to "Tap list to switch",
    "点红心收藏" to "Tap heart to favorite",
    "控件" to "Controls",
    "全屏 Y" to "Fullscreen Y",
    "显示 / 收起控件, 不暂停" to "Show / hide controls, no pause",
    "点按钮操作 · 拖进度条跳集 · 点画面继续" to "Tap buttons · Drag progress · Tap video to resume",
    // 临时提示
    "下一部片子生效" to "Takes effect on next video",
    "已切换解码方式,重新选片生效" to "Decoder changed; re-pick a video",
    "已切换扫描范围,去「扫描与缓存 → 重新扫描」" to "Range changed; go to Scan & Cache → Rescan",
    // 全屏切方向
    "切换方向" to "Rotate screen",
    "已切为横屏" to "Landscape",
    "已切为竖屏" to "Portrait",
    "此屏幕不支持旋转方向" to "This screen can't rotate",
    // 启动页
    "MuMu 视频 · Android 版" to "MuMu Video · Android",
    // 恢复初始设置
    "恢复初始设置" to "Reset Settings",
    "恢复初始设置？" to "Restore default settings?",
    "全部设置恢复默认值,不影响视频和收藏" to
        "Reset all settings to defaults; videos and favorites are kept",
    "确认恢复(全部设置恢复默认)" to "Restore defaults",
    "已恢复初始设置" to "Settings restored",
    "已恢复初始设置,重新选片生效" to "Settings restored; re-pick a video to apply",
    // 手柄键位
    "手柄键位" to "Gamepad Layout",
    "Switch/NS 手柄自动交换 A/B、X/Y,也可手动指定" to
        "Swap A/B and X/Y for Switch/NS gamepads; or pick manually",
    "Switch/NS 手柄交换 A/B、X/Y" to
        "Swap A/B and X/Y for Switch/NS gamepads",
    // 退出程序
    "退出程序？" to "Quit the app?",
    "退出 MuMu Video,回到桌面" to "Quit MuMu Video and return to home",
    "确认退出" to "Quit now",
    // 桌面图标样式
    "桌面图标" to "Home Icon",
    "各家启动器画法不同,挑一个在这台机器上好看的" to
        "Launchers render icons differently; pick whichever looks best here",
    "大图形" to "Large mark",
    "小图形" to "Small mark",
    "整图" to "Full logo",
    "已切换桌面图标,回桌面看效果" to "Home icon changed; check your launcher",
    // 缩略图进度
    "获取缩略图 %d/%d" to "Loading thumbnails %d/%d",
)

object I18n {
    val LANGS = listOf("中文", "English")

    var lang = 0
        private set

    fun setLang(idx: Int) {
        lang = ((idx % LANGS.size) + LANGS.size) % LANGS.size
    }

    fun isEn(): Boolean = lang == 1

    fun tr(text: String, vararg args: Any?): String {
        var out = if (isEn()) {
            EnTable.MAP[text] ?: ANDROID_EN[text] ?: text
        } else {
            text
        }
        if (args.isNotEmpty()) {
            out = try {
                String.format(out, *args)
            } catch (e: Exception) {
                out
            }
        }
        return out
    }
}

/** 全局简写,让界面代码里到处 tr(...) 不用带前缀。 */
fun tr(text: String, vararg args: Any?): String = I18n.tr(text, *args)
