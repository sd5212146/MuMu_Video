#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 h700 母体源码生成安卓端的两张表:主题配色 + 中英对照。

为什么要生成而不是手抄:这两份是纯数据,手抄 300 多条一定会漏,
漏了就是英文界面上冒中文(母体历史上踩过同样的坑)。母体改了跑一下
本脚本即可对齐,生成的文件顶部会写明"勿手改"。

用法: C:\\python-3.13.3\\python.exe Dev\\tools\\gen_android_tables.py
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))   # Dev/tools
DEV = os.path.dirname(HERE)                         # Dev
ROOT = os.path.dirname(DEV)                         # 仓库根(h700 / android 所在)
sys.path.insert(0, os.path.join(ROOT, "h700"))

OUT_DIR = os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "com", "mumu", "video", "core")


def kstr(s):
    """Kotlin 字符串字面量转义。"""
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "$":
            out.append("\\$")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def gen_theme():
    from ui import theme
    buf = io.StringIO()
    buf.write("// 由 Dev/tools/gen_android_tables.py 从 h700/ui/theme.py 生成,勿手改。\n")
    buf.write("package com.mumu.video.core\n\n")
    buf.write("data class SkinTheme(\n")
    buf.write("    val id: String, val name: String, val nameEn: String, val note: String,\n")
    buf.write("    val bg: Int, val panel: Int, val panelD: Int, val fg: Int, val textSub: Int,\n")
    buf.write("    val accent: Int, val accentD: Int, val accentL: Int, val highlight: Int,\n")
    buf.write("    val heart: Int, val barBg: Int, val button: Int, val isDark: Boolean,\n")
    buf.write(")\n\n")
    buf.write("object Themes {\n    val ALL = listOf(\n")
    for t in theme.THEMES:
        buf.write("        SkinTheme(%s, %s, %s, %s,\n" % (
            kstr(t["id"]), kstr(t["name"]), kstr(t["name_en"]), kstr(t.get("note", ""))))
        buf.write("            %s, %s, %s, %s, %s,\n" % tuple(
            kcolor(t[k]) for k in ("bg", "panel", "panel_d", "fg", "text_sub")))
        buf.write("            %s, %s, %s, %s,\n" % tuple(
            kcolor(t[k]) for k in ("accent", "accent_d", "accent_l", "highlight")))
        buf.write("            %s, %s, %s, %s),\n" % (
            kcolor(t["heart"]), kcolor(t["bar_bg"]), kcolor(t["button"]),
            "true" if t["is_dark"] else "false"))
    buf.write("    )\n")
    buf.write("    const val COUNT = %d\n" % len(theme.THEMES))
    buf.write("}\n")
    return buf.getvalue()


def rgb(h):
    h = h.lstrip("#")
    return 0xFF000000 | int(h[0:2], 16) << 16 | int(h[2:4], 16) << 8 | int(h[4:6], 16)


def kcolor(h):
    """ARGB 字面量。Kotlin 会把 0xFFxxxxxx 当 Long,必须 .toInt()。"""
    return "0x%08X.toInt()" % rgb(h)


def gen_i18n():
    from core import i18n
    items = sorted(i18n.EN.items())
    buf = io.StringIO()
    buf.write("// 由 Dev/tools/gen_android_tables.py 从 h700/core/i18n.py 生成,勿手改。\n")
    buf.write("package com.mumu.video.core\n\n")
    buf.write("object EnTable {\n")
    buf.write("    // 中文原文 -> 英文。查不到就回退中文(与母体 tr() 一致)。\n")
    buf.write("    val MAP: Map<String, String> = buildMap {\n")
    for k, v in items:
        buf.write("        put(%s, %s)\n" % (kstr(k), kstr(v)))
    buf.write("    }\n}\n")
    return buf.getvalue()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    files = {"ThemeGen.kt": gen_theme(), "I18nGen.kt": gen_i18n()}
    for name, text in files.items():
        p = os.path.join(OUT_DIR, name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("WROTE %s  (%d 行)" % (p, text.count("\n")))


if __name__ == "__main__":
    main()
