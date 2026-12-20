// 由 Dev/tools/gen_android_tables.py 从 h700/ui/theme.py 生成,勿手改。
package com.mumu.video.core

data class SkinTheme(
    val id: String, val name: String, val nameEn: String, val note: String,
    val bg: Int, val panel: Int, val panelD: Int, val fg: Int, val textSub: Int,
    val accent: Int, val accentD: Int, val accentL: Int, val highlight: Int,
    val heart: Int, val barBg: Int, val button: Int, val isDark: Boolean,
)

object Themes {
    val ALL = listOf(
        SkinTheme("pink_white", "粉白", "Pink White", "默认。仿 wiliwili 粉白",
            0xFFEFF1F5.toInt(), 0xFFFFFFFF.toInt(), 0xFFF5F6F9.toInt(), 0xFF18191C.toInt(), 0xFF5F6673.toInt(),
            0xFFF4819F.toInt(), 0xFFC3677F.toInt(), 0xFFFDE8ED.toInt(), 0xFFB84A6B.toInt(),
            0xFFF0688E.toInt(), 0xFFE2E6EC.toInt(), 0xFFF7F8FA.toInt(), false),
        SkinTheme("ink_black", "墨黑", "Ink Black", "默认。中性偏冷的深灰,品牌红做强调",
            0xFF0E1116.toInt(), 0xFF181E27.toInt(), 0xFF131922.toInt(), 0xFFE9EDF3.toInt(), 0xFF8B95A6.toInt(),
            0xFFE8574A.toInt(), 0xFFB9453B.toInt(), 0xFFFAE0DE.toInt(), 0xFFF5A623.toInt(),
            0xFFFF5A5A.toInt(), 0xFF262E3B.toInt(), 0xFF232B37.toInt(), true),
        SkinTheme("graphite_blue", "石墨蓝", "Graphite Blue", "冷色调,长时间看最不容易累",
            0xFF101821.toInt(), 0xFF1A2532.toInt(), 0xFF15202B.toInt(), 0xFFDDE7F2.toInt(), 0xFF7E90A6.toInt(),
            0xFF4A9FE8.toInt(), 0xFF3B7FB9.toInt(), 0xFFDEEDFA.toInt(), 0xFF5BC8E8.toInt(),
            0xFFFF6B8A.toInt(), 0xFF243244.toInt(), 0xFF223040.toInt(), true),
        SkinTheme("midnight_plum", "夜紫", "Midnight Plum", "个性向,紫调氛围",
            0xFF141019.toInt(), 0xFF1F1829.toInt(), 0xFF1A1422.toInt(), 0xFFE8E0F0.toInt(), 0xFF9487A6.toInt(),
            0xFF9B6FE8.toInt(), 0xFF7C58B9.toInt(), 0xFFEDE5FA.toInt(), 0xFFE07AC8.toInt(),
            0xFFFF6B9D.toInt(), 0xFF2C2338.toInt(), 0xFF291F36.toInt(), true),
        SkinTheme("deep_forest", "深林绿", "Deep Forest", "绿色强调,低刺激",
            0xFF0E1512.toInt(), 0xFF17211C.toInt(), 0xFF121B17.toInt(), 0xFFDCEAE1.toInt(), 0xFF7E9689.toInt(),
            0xFF3FB984.toInt(), 0xFF329469.toInt(), 0xFFDCF2E8.toInt(), 0xFF7ED9A8.toInt(),
            0xFFFF7A7A.toInt(), 0xFF213028.toInt(), 0xFF1E2C25.toInt(), true),
        SkinTheme("amber_brown", "琥珀棕", "Amber Brown", "暖色调,配合品牌橙",
            0xFF16110C.toInt(), 0xFF221A12.toInt(), 0xFF1C150E.toInt(), 0xFFF0E4D2.toInt(), 0xFFA08B6E.toInt(),
            0xFFE8A33D.toInt(), 0xFFB98230.toInt(), 0xFFFAEEDC.toInt(), 0xFFF5C86B.toInt(),
            0xFFFF6B5A.toInt(), 0xFF302519.toInt(), 0xFF2B2116.toInt(), true),
        SkinTheme("slate_gray", "中性灰", "Slate Gray", "几乎无彩色,专注内容",
            0xFF191B1E.toInt(), 0xFF24272B.toInt(), 0xFF1E2124.toInt(), 0xFFE2E4E7.toInt(), 0xFF8A8F97.toInt(),
            0xFF8E9BAE.toInt(), 0xFF717C8B.toInt(), 0xFFEAEDF0.toInt(), 0xFFC9D2DE.toInt(),
            0xFFE06C75.toInt(), 0xFF2E3238.toInt(), 0xFF2B2F35.toInt(), true),
        SkinTheme("daylight", "晴日白", "Daylight", "户外强光下用",
            0xFFF1F3F6.toInt(), 0xFFFFFFFF.toInt(), 0xFFE7EAEF.toInt(), 0xFF14171C.toInt(), 0xFF4B5462.toInt(),
            0xFFC0311F.toInt(), 0xFF992718.toInt(), 0xFFF3D9D6.toInt(), 0xFF155BB5.toInt(),
            0xFFD42140.toInt(), 0xFFD6DAE1.toInt(), 0xFFE4E8EE.toInt(), false),
    )
    const val COUNT = 8
}
