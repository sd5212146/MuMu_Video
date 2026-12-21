package com.mumu.video.ui

import androidx.compose.runtime.Immutable
import com.mumu.video.core.Cfg
import kotlin.math.ceil

/**
 * 皮肤尺寸 —— 虚拟像素坐标系。
 *
 * 安卓掌机/手机的比例特别杂(1:1、3:2、4:3、5:3、16:9、竖屏 9:16+…),所以这里
 * 按"短边固定 480 虚拟像素"统一:
 *   · 横屏(掌机):以高为短边  scale = hPx / 480,虚拟宽 = wPx / scale (≥480)
 *   · 竖屏(手机):以宽为短边  scale = wPx / 480,虚拟高 = hPx / scale (≥480)
 *   · 1:1(720×720 方块屏): h==w,走横屏分支,虚拟 480×480
 * 这样所有行高/字号/边距常量(母体 720×480 那套)在哪种屏上都成立:
 *   - 3:2 720×480  → 720×480 虚拟
 *   - 4:3 640×480  → 640×480
 *   - 5:3 800×480  → 800×480
 *   - 16:9 1280×720→ 853×480(宫格自动 4 列)
 *   - 1:1 720×720  → 480×480(窄屏,小窗改竖排队列)
 *   - 手机 1080×2400 → 480×1067(portrait=true,专用竖屏布局)
 */
@Immutable
class Metrics(val scale: Float, val vw: Int, val vh: Int, val portrait: Boolean) {

    fun px(v: Float): Float = v * scale
    fun px(v: Int): Float = v * scale

    /** 字号:母体写的是 px,这里同样按 scale 放大,不跟系统字体缩放走。 */
    fun sp(size: Float): Float = size * scale

    companion object {
        // ---- 与 h700/ui/app.py 同一批常量(虚拟像素) ----
        const val TOPBAR_H = 44f
        const val NAV_H = 52f
        const val HINT_H = 28f
        const val GROUP_ROW_H = 50f
        const val VIDEO_ROW_H = 62f
        const val FOLDER_ROW_H = 56f
        const val SET_ROW_H = 58f
        const val SET_HEAD_H = 34f
        const val SET_GAP = 6f
        const val OPT_ROW_H = 52f
        const val THUMB_W = 84f
        const val THUMB_H = 47f
        const val QUEUE_ROW_H = 56f

        /**
         * @param wPx,hPx 可用屏幕像素(Compose 画布尺寸)
         * @param mode "auto"/"small"/"normal"/"large"
         * @param dpiHint 屏幕密度,用于 auto 档在小屏高密度机器上不至于字太小
         */
        fun of(wPx: Int, hPx: Int, mode: String, densityDpi: Int): Metrics {
            val extra = when (mode) {
                "small" -> 0.86f
                "large" -> 1.18f
                "normal" -> 1.0f
                else -> when {
                    densityDpi >= 400 -> 1.08f      // 高密度小屏稍微放大一点
                    else -> 1.0f
                }
            }
            // QA 模拟:按 sim_size.txt 指定的比例排版,等比缩放进当前画布
            Cfg.simSize?.let { (sw, sh) ->
                val portrait = sh > sw
                val s0 = ((if (portrait) sw / Cfg.BASE_W else sh / Cfg.BASE_H) * extra)
                    .coerceAtLeast(0.05f)
                val vw = ceil(sw / s0).toInt().coerceAtLeast(240)
                val vh = ceil(sh / s0).toInt().coerceAtLeast(240)
                val fit = minOf(wPx / vw.toFloat(), hPx / vh.toFloat())
                return Metrics(fit, vw, vh, portrait)
            }
            val portrait = hPx > wPx
            // 短边钉在 480 虚拟像素上
            var s = if (portrait) wPx / Cfg.BASE_W else hPx / Cfg.BASE_H
            s = s.coerceAtLeast(0.05f)
            s *= extra
            // ⚠ 虚拟宽高必须向上取整(ceil),不能用 round:
            //   round 会让 vw*scale 比真实宽少最多 1px(例 720x720@480dpi:
            //   extra 1.08 → scale 1.62、vw=round(444.44)=444、444*1.62=719.28),
            //   整屏铺底/透明的画面区就少盖最右/最下那 1px,露出窗口底色
            //   mu_bg(#B02A2A 红)——真机表现为屏幕右边一条贯穿全高的红线。
            return Metrics(
                s,
                ceil(wPx / s).toInt().coerceAtLeast(240),
                ceil(hPx / s).toInt().coerceAtLeast(240),
                portrait,
            )
        }
    }
}
