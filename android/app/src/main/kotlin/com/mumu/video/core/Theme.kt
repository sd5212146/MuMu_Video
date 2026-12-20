package com.mumu.video.core

/**
 * 当前调色板。字段与母体 theme.apply() 写进 ui.* 的那些一一对应。
 *
 * 颜色用 ARGB Int(0xAARRGGBB),和 Compose 的 Color(value) 直接互转,
 * 所以这里不引 Compose 依赖 —— core 层要能在没有 UI 的地方单测。
 */
class Palette {
    var themeId: String = "pink_white"
    var themeName: String = "粉白"
    var bg: Int = 0xFFEFF1F5.toInt()
    var panel: Int = 0xFFFFFFFF.toInt()
    var panelD: Int = 0xFFF5F6F9.toInt()
    var fg: Int = 0xFF18191C.toInt()
    var textSub: Int = 0xFF5F6673.toInt()
    var accent: Int = 0xFFF4819F.toInt()
    var accentD: Int = 0xFFD1647F.toInt()
    var accentL: Int = 0xFFF9B0C2.toInt()
    var highlight: Int = 0xFFB84A6B.toInt()
    var heart: Int = 0xFFF0688E.toInt()
    var barBg: Int = 0xFFE2E6EC.toInt()
    var button: Int = 0xFFF7F8FA.toInt()
    var isDark: Boolean = false

    /** 应用第 index 套主题(越界自动取模,与母体一致)。 */
    fun apply(index: Int): SkinTheme {
        val t = Themes.ALL[((index % Themes.COUNT) + Themes.COUNT) % Themes.COUNT]
        themeId = t.id
        themeName = if (I18n.isEn()) t.nameEn else t.name
        bg = t.bg; panel = t.panel; panelD = t.panelD
        fg = t.fg; textSub = t.textSub
        accent = t.accent; accentD = t.accentD; accentL = t.accentL
        highlight = t.highlight; heart = t.heart
        barBg = t.barBg; button = t.button
        isDark = t.isDark
        return t
    }

    /**
     * 等价 Compose 的 color.copy(alpha=a) 压在背景上 —— 母体 graphic.tint() 的移植。
     * 注意这是"混色后不透明",不是真 alpha;真半透明要用 overlay。
     */
    fun tint(color: Int, alpha: Float): Int = blend(color, bg, alpha)

    fun withAlpha(color: Int, alpha: Float): Int {
        val a = (255 * alpha.coerceIn(0f, 1f)).toInt() shl 24
        return (color and 0x00FFFFFF) or a
    }

    companion object {
        fun blend(fg: Int, bg: Int, alpha: Float): Int {
            val a = alpha.coerceIn(0f, 1f)
            fun ch(shift: Int) = (((fg shr shift) and 0xFF) * a + ((bg shr shift) and 0xFF) * (1 - a)).toInt()
            return (0xFF shl 24) or (ch(16) shl 16) or (ch(8) shl 8) or ch(0)
        }

        /** WCAG 相对亮度,自检与"浅底深字"判断用。 */
        fun lum(color: Int): Double {
            fun lin(shift: Int): Double {
                val v = ((color shr shift) and 0xFF) / 255.0
                return if (v <= 0.04045) v / 12.92 else Math.pow((v + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * lin(16) + 0.7152 * lin(8) + 0.0722 * lin(0)
        }

        fun ratio(fg: Int, bg: Int): Double {
            val a = lum(fg); val b = lum(bg)
            val hi = maxOf(a, b); val lo = minOf(a, b)
            return (hi + 0.05) / (lo + 0.05)
        }
    }
}
