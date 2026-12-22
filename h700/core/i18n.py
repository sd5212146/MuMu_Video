#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中英双语。

设计同 mu_music:中文原文就是 key,表里没有就回退中文,所以新增文案
不会因漏翻译而显示空白。语言由设置项 lang_idx 控制(0=中文,1=English)。

⚠ 用法约定(踩过的坑):
  1. 带参数的文案必须整体走 tr,让 key 保持"未格式化"的原样:
        正确: tr("共 %d 个视频", n)      -> 先查表再代入
        错误: tr("共 %d 个视频" % n)      -> 查表时 key 已变成成品串,匹配不上
  2. 常量列表若在模块加载时就格式化成中文,表里必须收录成品字符串。
  3. 本模块放 core(不放 ui),core 里的扫描/安装逻辑也要用它。
  4. 改完任何界面文案都要跑一次端到端英文审计,目标"残留 0 条"。
     惰渲染的页面(滚动列表、弹层)要逐屏渲染才审得到,否则是假绿。
"""

LANGS = ["中文", "English"]

EN = {
    # ---- 导航 / 页面 ----
    "视频库": "Library",
    "播放": "Play",
    "设置": "Settings",
    "全部视频": "All Videos",
    "我的收藏": "Favorites",
    "最近播放": "Recent",
    "未在播放": "Not Playing",
    "扫描视频中…": "Scanning…",
    "扫描完成": "Scan done",
    "把视频放进卡上的 Video 目录后重新扫描":
        "Put videos in the Video folder on the card, then rescan",
    "没有可播放的视频": "No videos found",
    "选择一部视频开始": "Pick a video to start",

    # ---- 存储 / 分组 ----
    "内置存储": "Internal",
    "TF卡1": "TF Card 1",
    "TF卡2/U盘": "TF Card 2 / USB",
    "共 %d 个视频": "%d videos",
    "获取缩略图 %d/%d": "Loading thumbnails %d/%d",
    "%d 个文件夹": "%d folders",
    "个视频": "videos",

    # ---- 按键提示 ----
    "选择": "Select",
    "播放暂停": "Play/Pause",
    "暂停": "Pause",
    "返回": "Back",
    "退出": "Exit",
    "退出程序": "Quit",
    "退出设置": "Exit",
    "翻页": "Page",
    "切页": "Switch",
    "切集": "Episode",
    "快退": "Back 10s",
    "快进": "Fwd 10s",
    "音量": "Volume",
    "信息": "Info",
    "字幕": "Subtitles",
    "音轨": "Audio",
    "无音轨": "No audio track",
    "倍速": "Speed",
    "比例": "Aspect",
    "菜单": "Menu",
    "长按退出": "Hold to quit",
    "打开": "Open",
    "进入": "Open",
    "确定": "OK",
    "修改": "Change",
    "执行": "Run",
    "关闭": "Close",
    "上一集": "Previous",
    "下一集": "Next",

    # ---- 播放页 ----
    "倍速 %s": "Speed %s",
    "音量 %d%%": "Volume %d%%",
    "已静音": "Muted",
    "字幕 开": "Subtitles ON",
    "字幕 关": "Subtitles OFF",
    "无字幕轨": "No subtitle track",
    "单音轨": "Single audio track",
    "音轨: %s": "Audio: %s",
    "字幕: %s": "Subtitles: %s",
    "已切到字幕 %s": "Subtitle: %s",
    "已切到音轨 %s": "Audio: %s",
    "字幕 / 音轨": "Subtitles / Audio",
    "字幕/音轨": "Tracks",
    "↑↓ 选择 · A 切换 · B 关闭": "Up/Down select · A switch · B close",
    "关闭字幕": "Turn off subtitles",
    "无内嵌字幕": "No embedded subtitles",
    "同目录外挂字幕自动加载": "External subs in same folder auto-load",
    "外挂": "external",
    "画面比例 %s": "Aspect %s",
    "进度已保存": "Position saved",
    "继续上次 %s": "Resumed at %s",
    "解码中…": "Decoding…",
    "无法打开该文件": "Cannot open this file",
    "文件已不存在": "File is gone",
    "视频已损坏或格式不支持": "Video damaged or unsupported",
    "集 %d/%d": "Ep %d/%d",
    "章节 %d/%d": "Chapter %d/%d",

    # ---- 信息面板 ----
    "视频信息": "Video Info",
    "文件名": "File",
    "所在目录": "Folder",
    "分辨率": "Resolution",
    "显示比例": "Aspect ratio",
    "视频编码": "Video codec",
    "音频编码": "Audio codec",
    "时长": "Duration",
    "文件大小": "Size",
    "当前进度": "Position",
    "轨道": "Tracks",
    "章节": "Chapters",
    "无": "None",

    # ---- 设置分组 ----
    "界面设置": "Interface",
    "播放设置": "Playback",
    "字幕设置": "Subtitles",
    "音频设置": "Audio",
    "功能设置": "Features",
    "扫描与缓存": "Scan & Cache",
    "关于": "About",
    "使用说明": "Guide",

    # ---- 设置项 ----
    "主题": "Theme",
    "语言": "Language",
    "屏幕比例": "Screen size",
    "按键提示": "Key hints",
    "显示帧率": "Show FPS",
    "顶部居中显示按键说明;关闭后该行显示时间/电量/网络":
        "Key guide at top; when off, that row shows time/battery/network",
    "自动下一集": "Auto next",
    "播完自动播放同目录下一个文件":
        "Play the next file in the folder when one ends",
    "记住播放位置": "Resume position",
    "下次打开同一文件从上次位置继续":
        "Continue from where you stopped",
    "默认画面比例": "Default aspect",
    "播放时不休眠": "Stay awake while playing",
    "合盖关背光省电": "Blank screen on lid close",
    "隐藏进度条": "Hide progress bar",
    "隐去全屏播放时底部的细进度条": "Hide the thin bottom bar in fullscreen",
    "扳机双击切集": "Double-tap trigger",
    "默认倍速": "Default speed",
    "字幕显示": "Show subtitles",
    "字幕大小": "Subtitle size",
    "字幕延迟": "Subtitle delay",
    "字幕位置": "Subtitle position",
    "强制字幕优先": "Prefer forced subs",
    "字幕编码": "Subtitle encoding",
    "硬解": "Hardware decode",
    "软解": "Software decode",
    "硬件解码": "Hardware decode",
    "软件解码": "Software decode",
    "解码方式": "Decoder",
    "解码方式: %s": "Decoder: %s",
    "切换解码方式：%s": "Switch decoder: %s",
    "硬解用 TPlayer,软解用 libmpv;切换后需重启程序": "HW: TPlayer; SW: libmpv; restart to apply",
    "确认退出，下次启动生效": "Confirm & quit (takes effect next launch)",
    "取消": "Cancel",
    "↑↓ 选择 · A 确认 · B 取消": "Up/Down select · A confirm · B cancel",
    # 恢复初始设置
    "恢复初始设置": "Reset Settings",
    "恢复初始设置？": "Restore default settings?",
    "全部设置恢复默认值，不影响视频和收藏":
        "Reset all settings to defaults; videos and favorites are kept",
    "确认恢复(全部设置恢复默认)": "Restore defaults",
    "已恢复初始设置": "Settings restored",
    "已恢复初始设置，退出重进后生效": "Settings restored; quit and reopen to apply",
    "Y 收起控件 · ←→ 快进退 · A 暂停": "Y hide · LR seek · A pause",
    "控件": "Controls",
    "全屏 Y": "FS Y",
    "显示 / 收起控件, 不暂停": "Show/hide controls, no pause",
    "退出程序？": "Quit the app?",
    "退出 MuMuVideo，回到启动器": "Quit MuMuVideo and return to the launcher",
    "确认退出": "Quit now",
    "本机无硬解库,硬解实际等同自动(软解)":
        "No hardware decoder here; 'Hardware' behaves like Auto (software)",
    "扫描范围": "Scan scope",
    "缩略图": "Thumbnails",
    "视图": "View",
    "视频库视图": "Library view",
    "视频库视图 %s": "Library view: %s",
    "列表": "List",
    "宫格": "Grid",
    "扫整张卡会慢一些": "Whole-card scan is slower",
    "重新扫描": "Rescan",
    "清空缩略图缓存": "Clear thumb cache",
    "使用中": "in use",
    "已启用": "enabled",
    "开": "ON",
    "关": "OFF",
    "自动": "Auto",
    "不启用": "Disabled",

    # ---- 取值名 ----
    "保持原比例": "Keep",
    "铺满裁边": "Fill",
    "拉伸填满": "Stretch",
    "只扫常见目录": "Video folders",
    "扫整张卡": "Whole card",
    "不同步": "0.0 s",
    "小": "Small",
    "默认": "Default",
    "大": "Large",
    "特大": "X-Large",
    "超大": "XX-Large",

    # ---- 动作反馈 ----
    "已清空缩略图缓存(%d 个文件)": "Thumb cache cleared (%d files)",
    "缓存已清空": "Cache cleared",
    "正在扫描…": "Scanning…",
    "发现 %d 个视频": "Found %d videos",
    "没有发现视频": "No videos found",
    "已收藏": "Added to favorites",
    "已取消收藏": "Removed from favorites",
    "再按一次 B 退出": "Press B again to quit",
    "再按一次 %s %s": "Press %s %s again",
    "双击才切集,再按一次 %s 确认": "Double-tap to switch, press %s again",
    "已暂停": "Paused",
    "播放中": "Playing",
    "缺少媒体组件": "Media components missing",
    "缺少媒体解码库 libmpv,可以看列表但无法播放":
        "libmpv missing: browsing works, playback does not",
    "声卡被占用,无法出声": "Audio device busy, no sound",
    "退出中…": "Quitting…",

    # ---- 关于 / 说明 ----
    "MuMu 视频 · Linux 掌机版": "MuMu Video · Linux Handheld",
    "MuMu 视频播放器": "MuMu Video Player",
    "为掌机而生的本地视频播放器": "A local video player made for handhelds",
    "版本": "Version",
    "作者": "Author",
    "运行环境": "Runtime",
    "设备": "Device",
    "屏幕": "Screen",
    "支持格式": "Formats",
    "感谢使用": "Thanks for using",
    "播放与暂停": "Play & Pause",
    "进度跳转": "Seeking",
    "画面与声音": "Picture & Sound",
    "字幕与音轨": "Subtitles & Tracks",
    "文件浏览": "Browsing",
    "盒盖与待机": "Lid & Standby",
    "自动与缓存": "Auto & Cache",

    # ---- 说明页正文 ----
    "播放或暂停": "Play or pause",
    "返回视频库,位置已自动保存": "Back to library; position saved",
    "±10 秒": "±10 s",
    "±60 秒": "±60 s",
    "上一集 / 下一集": "Previous / next episode",
    "循环画面比例": "Cycle aspect ratio",
    "切换音轨": "Switch audio track",
    "↑↓ 翻看 · B 关闭": "↑↓ browse · B close",
    "同目录按文件名顺序续播": "Next file in the folder, by name",
    "快播完的会自动忘掉断点": "Near the end, the mark is cleared",
    "后台抽帧,首次需要等一下":
        "Frames grabbed in background; first pass takes a moment",
    "常亮继续放": "Screen stays on, playback continues",
    "只熄屏不待机,省电": "Screen off only, no standby",
    "仅在常亮开启时生效": "Only when stay-awake is on",
    "本机无用户态硬解库,固定软解":
        "No userspace hardware decoder here; software only",
    "字幕开/关/换轨": "Subtitles on/off/switch",
    "红心收藏": "Favorite",
    "收藏": "Favorite",
    "长按 MENU": "Hold MENU",
    "在视频库里选一部开始": "Pick a video in the library to start",
    "改后需重启生效": "Needs a restart",
    "重启后生效": "Takes effect after restart",
    "双击才切集": "Double-tap to switch",
    "双击切集": "Double-tap switch",
    "缩略图 %s": "Thumbnails %s",
    "%d 个视频": "%d videos",
    "重启后生效: %s": "Takes effect after restart: %s",
    "自动识别": "Auto detect",
    "自动识别(按板型)": "Auto detect (by board)",
    "视频": "Videos",
    "B / A 关闭": "B / A close",

    # ---- 亮度 / 全屏与预览 ----
    "亮度": "Brightness",
    "亮度 %d%%": "Brightness %d%%",
    "本机不支持亮度调节": "No brightness control here",
    "全屏模式": "Fullscreen",
    "预览模式": "Preview",
    "全屏": "Fullscreen",
    "全屏中 · 按 START 回预览": "Fullscreen · START to exit",
    "小窗模式": "Mini window",
    "小窗": "Mini",
    "出小窗": "To mini",
    "回视频库": "To library",
    "全屏中 · 按 B 出小窗": "Fullscreen · press B for mini",
    "L1/R1 切页": "L1/R1 switch page",
    "选片即进入,纯净画面不可切页": "Opens full screen; paging disabled",
    "全屏 → 小窗 → 视频库 逐级退出":
        "B steps out: full → mini → library",
    "左上视频+右侧参数,可切页且视频不暂停":
        "Video top-left, info right; page away, audio keeps going",
    "小窗 / 全屏 互相切换": "Toggle mini / fullscreen",
    "小窗下切页,音频继续播放": "Paging works here; audio keeps playing",
    "进全屏": "Fullscreen",
    "全屏播放": "Now playing full screen",
    "按 A 全屏播放 · L1/R1 切页": "A for full screen · L1/R1 switch page",

    # ---- 焦点导航(小窗选元素 / 全屏暂停选控件) ----
    "焦点: 画面": "Focus: video",
    "焦点: 列表": "Focus: list",
    "焦点: 列表 %d/%d": "Focus: list %d/%d",
    "焦点: 信息": "Focus: info",
    "选元素": "Select",
    "继续播放": "Resume",
    "回小窗": "Mini view",
    "进度条": "Seek bar",
    "进度条 · ←→ 跳转": "Seek bar · ←→ to jump",
    "方向键选择 · A 执行 · B 回小窗":
        "Arrows select · A run · B mini view",
    "A 全屏播放": "A full screen",
    "A 播放该集": "A play this one",
    "A 收藏": "A favorite",
    "播放列表": "Playlist",
    "队列为空": "Queue is empty",
    "已从上次位置继续": "Resumed where you left off",
    "按 A 进全屏后再用方向键": "Press A for full screen, then use arrows",
    "音轨 %d": "Audio %d",
    "字幕 %d": "Subs %d",
    "两种模式": "Two modes",
    "左画面+下方信息+右侧播放列表": "Video left, info below, playlist right",
    "纯净画面,底部一条贴边细进度条": "Clean picture with a thin edge progress bar",
    "小窗 → 全屏播放": "Mini → full screen playback",
    "方向键怎么用": "Arrow keys",
    "小窗中": "In mini",
    "全屏播放中": "Playing",
    "全屏暂停后": "When paused",
    "↑↓←→ 只在元素间选:画面/信息/列表":
        "Arrows only select: video / info / list",
    "←→ 快进退,↑↓ 屏幕亮度": "←→ seek, ↑↓ brightness",
    "←→ 选控件,↑ 跳到进度条": "←→ pick controls, ↑ to seek bar",
    "执行当前选中的东西": "A runs whatever is selected",
    "小窗选元素": "Selecting in mini view",
    "选中画面": "Video selected",
    "按 A 进全屏播放": "A opens full screen",
    "选中列表": "List selected",
    "↑↓ 换集,按 A 播该集": "↑↓ pick episode, A plays it",
    "选中信息区": "Info selected",
    "按 A 切换收藏": "A toggles favorite",
    "小窗不放控件": "No controls in mini view",
    "进度只画在当前集底部": "Progress sits under the current episode only",
    "播放 · 暂停(两种模式都可用)": "Play / pause (both modes)",
    "小窗下切页,全屏下无效": "Switch page in mini view; off in full screen",
    "在 设置 → 播放设置 里改": "Set it in Settings → Playback",
    "进度与亮度": "Seek & Brightness",
    "全屏 / 预览 互相切换": "Toggle fullscreen / preview",
    "带标题与进度控制层": "Shows title and control layer",
    "纯净画面,L1/R1 不生效防误触":
        "Clean picture; L1/R1 off to avoid mis-taps",
    "退回预览;再按返回视频库": "Back to preview, then library",
    "屏幕亮度 加 / 减": "Brightness up / down",
    "音量键": "VOL keys",
    "音量 加 / 减": "Volume up / down",
    "上一集 / 下一集(双击确认)": "Previous / next (double-tap)",
    "到尾部": "At the end",
    "自动回绕到第一部,列表循环": "Wraps round, list loops",
    "切换视频库 / 播放页": "Switch library / player",

    # ---- 主题名(theme.THEMES 的 name,候选页与摘要行都会画) ----
    "粉白": "Pink White",
    "墨黑": "Ink Black",
    "石墨蓝": "Graphite Blue",
    "夜紫": "Midnight Plum",
    "深林绿": "Deep Forest",
    "琥珀棕": "Amber Brown",
    "中性灰": "Slate Gray",
    "晴日白": "Daylight",
}


class I18n:
    lang = 0          # 0=中文 1=English

    @classmethod
    def set_lang(cls, idx):
        try:
            cls.lang = int(idx or 0) % len(LANGS)
        except Exception:
            cls.lang = 0

    @classmethod
    def is_en(cls):
        return cls.lang == 1


def tr(text, *args):
    """中文原文当 key;英文表里没有就回退中文。带参数时用 tr(fmt, *args)。"""
    if I18n.is_en():
        out = EN.get(text, text)
    else:
        out = text
    if args:
        try:
            return out % args
        except Exception:
            return out
    return out
