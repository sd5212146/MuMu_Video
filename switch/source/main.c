// MuMuVideo - Nintendo Switch port of the H700 video player.
// The UI is a 1:1 port of h700/ui/app.py: same layout constants, coordinates,
// font pixel sizes and spacing. Drawing goes through the logical 960x540 space
// in gfx.c (scaled 4/3 to 1280x720), so the numbers below need no scaling.
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>
#include <pthread.h>

#include "gfx.h"
#include "theme.h"
#include "i18n.h"
#include "settings.h"
#include "log.h"
#include "cmd.h"
#include "util.h"
#include "net.h"
#include "audio.h"
#include "image.h"
#include "assets.h"
#include "vlibrary.h"
#include "thumbs.h"
#include "subs.h"
#include "player.h"

/* direction masks: D-pad plus both sticks (NpadStandard reports stick
 * directions as separate pseudo-buttons) */
#define B_UP    (HidNpadButton_Up | HidNpadButton_StickLUp | HidNpadButton_StickRUp)
#define B_DOWN  (HidNpadButton_Down | HidNpadButton_StickLDown | HidNpadButton_StickRDown)
#define B_LEFT  (HidNpadButton_Left | HidNpadButton_StickLLeft | HidNpadButton_StickRLeft)
#define B_RIGHT (HidNpadButton_Right | HidNpadButton_StickLRight | HidNpadButton_StickRRight)

/* ---------------- layout constants, identical to h700/ui/app.py ---------------- */
#define TOPBAR_H    44
#define NAV_H       52
#define HINT_H      28
#define GROUP_ROW_H 50
#define VIDEO_ROW_H 62
#define FOLDER_ROW_H 56
#define SET_ROW_H   58
#define SET_HEAD_H  34
#define SET_GAP     6
#define OPT_ROW_H   52
#define THUMB_W     84
#define THUMB_H     47

#define PAGE_LIBRARY  0
#define PAGE_PLAYER   1
#define PAGE_SETTINGS 2

#define SCR_SPLASH 0
#define SCR_NORMAL 1

#define LEVEL_ROOT   0
#define LEVEL_FOLDER 1

#define FA_VIDEO 0
#define FA_QUEUE 1
#define FA_META  2

#define FS_NONE (-99)

/* player constants (h700/ui/app.py) */
#define CTRL_HIDE_AFTER 3.5
#define SEEK_STEP       10
#define FF_DELAY        0.5
#define FF_MAX_STEP     120
#define FF_RATE         1.3
#define FF_INTERVAL_MIN 0.12
#define FF_INTERVAL0    0.35
#define TOGGLE_DEBOUNCE 0.35
#define TRIG_DBL_WINDOW 1.0
#define VOL_STEP        5
#define KICK_DELAY      2.0

#define GS 1.3333333333f
#define LSX(v) ((int)lroundf((float)(v) * GS))

static const char* PAGE_LABELS[3] = { "\u89c6\u9891\u5e93", "\u64ad\u653e", "\u8bbe\u7f6e" };
static const char* PAGE_ICONS[3]  = { "film", "play", "sliders" };
static const char* LANG_NAMES[2]  = { "\u4e2d\u6587", "English" };

static const double SPEEDS[6] = { 0.5, 0.75, 1.0, 1.25, 1.5, 2.0 };
static const char* SPEED_NAMES[6] = { "0.5x", "0.75x", "1x", "1.2x", "1.5x", "2x" };
#define SPEED_DEFAULT_IDX 2

static const char* ASPECT_NAMES[5] = { "\u4fdd\u6301\u539f\u6bd4\u4f8b", "\u94fa\u6ee1\u88c1\u8fb9", "\u62c9\u4f38\u586b\u6ee1", "16:9", "4:3" };
static const char* SCAN_SCOPES[2] = { "\u53ea\u626b\u5e38\u89c1\u76ee\u5f55", "\u626b\u6574\u5f20\u5361" };
static const char* VIEW_NAMES[2]  = { "\u5217\u8868", "\u5bab\u683c" };
static const char* HWDEC_NAMES[3] = { "\u81ea\u52a8", "\u786c\u89e3", "\u8f6f\u89e3" };
static const int   SUB_SIZES[5]   = { 60, 80, 100, 130, 170 };
static const char* SUB_SIZE_NAMES[5] = { "\u5c0f", "\u9ed8\u8ba4", "\u5927", "\u7279\u5927", "\u8d85\u5927" };
static const double SUB_DELAYS[7] = { -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0 };
static const char* SUB_DELAY_NAMES[7] = { "-3.0 \u79d2", "-2.0 \u79d2", "-1.0 \u79d2", "\u4e0d\u540c\u6b65", "+1.0 \u79d2", "+2.0 \u79d2", "+3.0 \u79d2" };
static const char* CHARSET_NAMES[6] = { "\u81ea\u52a8", "GBK \u7b80\u4f53", "Big5 \u7e41\u4f53", "UTF-8", "\u65e5\u6587", "\u897f\u6b27" };
static const char* RES_NAMES[1] = { "1280\u00d7720  Switch \u56fa\u5b9a" };
static const int   VOLS[11] = { 0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100 };

static const char* FS_CTRL[7] = { "prev", "play", "next", "sub", "audio", "fav", "window" };
static const char* FS_LABELS[7] = { "\u4e0a\u4e00\u96c6", "\u64ad\u653e/\u6682\u505c", "\u4e0b\u4e00\u96c6", "\u5b57\u5e55", "\u97f3\u8f68", "\u6536\u85cf", "\u56de\u5c0f\u7a97" };

/* ---------------- global state ---------------- */
static PadState g_pad;
static Settings g_set;
static const Theme* T = NULL;
static Player g_player;
static VQueue g_vq;
static int g_player_open = 0;          // player_open() succeeded and not closed

static int g_screen = SCR_SPLASH;
static int g_splash_skip = 0;
static int g_page = PAGE_PLAYER;
static int g_focus = 0;                // 0 list / 1 ctrl / 2 nav (H700 keeps this for hints)
static int g_nav_sel = PAGE_PLAYER;
static int g_level = LEVEL_ROOT;
static int g_row_sel = 0;
static int g_page_no = 0;
static int g_root_page = 0;
static int g_root_sel = 0;
static char g_cur_group[PATH_LEN] = GKEY_ALL;

static char g_cur_path[PATH_LEN] = { 0 };

/* settings page */
static int g_set_tab = 0, g_set_level = 0, g_set_sel = 0, g_opt_sel = 0;
static int g_set_outer_page = 0, g_set_outer_sel = 0;
static int g_opt_row = -1;

/* toast */
static char g_toast[220] = { 0 };
static double g_toast_until = 0;

/* panels */
#define PANEL_NONE  0
#define PANEL_TRACKS 1
#define PANEL_ABOUT 2
#define PANEL_GUIDE 3
static int g_panel = PANEL_NONE;
static int g_guide_sel = 0;
static int g_guide_scroll = 0;

enum {
    ACT_NONE = 0,
    ACT_SUB_PICK,
    ACT_SUB_OFF,
    ACT_EXT_SUB_PICK,
    ACT_AUDIO_PICK,
    ACT_QUIT,
    ACT_RESET_SETTINGS,
};
typedef struct {
    char label[96];
    char sub[64];
    int  selected, disabled, header;
    int  act, arg;
} PItem;
static struct {
    char title[96];
    char hint[96];
    PItem items[20];
    int n, sel;
} g_panel_data;

/* player state */
static int    g_playing = 0;
static int    g_loaded = 0;
static double g_loaded_at = 0;
static int    g_fullscreen = 0;
static double g_resume_pos = 0;
static char   g_resume_path[PATH_LEN] = { 0 };
static double g_f_pos = 0, g_f_dur = 0;
static double g_ctrl_until = 0;
static int    g_seek_osd_on = 0;
static int    g_seek_osd_acc = 0;
static double g_seek_osd_until = 0, g_seek_osd_t0 = 0, g_seek_osd_target = 0, g_seek_from = 0;
static int    g_ff_dir = 0;
static double g_ff_t0 = 0, g_ff_last = 0;
static int    g_focus_area = FA_VIDEO;
static int    g_queue_sel = 0;
static int    g_fs_focus = FS_NONE;
static double g_fs_tap_t = 0;
static int    g_fs_tap_x = 0, g_fs_tap_y = 0;
static int    g_eof_handled = 0;
static int    g_speed_idx = SPEED_DEFAULT_IDX;
static double g_last_toggle = 0;
static double g_seek_at = 0;
static double g_kick_at = 0;
static double g_exit_at = 0;
static double g_trig_at[2] = { 0, 0 };
static int    g_should_exit = 0;
static int    g_force_sw = 0;          // set after hwdec fallback for this video
static int    g_state_t = 0;
static double g_state_save_t = 0;
static double g_hb_t = 0;
static double g_boot_t = 0;
static double g_fps = 0;
static int    g_fps_n = 0;
static double g_fps_t = 0;
static u64    g_held = 0;

/* subtitle selection state */
static char g_ext_sub_path[PATH_LEN] = { 0 };   // external subtitle currently loaded
static char g_ext_sub_name[96] = { 0 };

/* battery / network (status bar) */
static int    g_battery = -1, g_bat_chg = 0;
static double g_battery_t = 0, g_batst_t = 0;
static int    g_net_ok = -1;
static double g_net_t = 0;

/* pip mode sync */
static int g_pip_applied = -1;
static int g_pip_applied_w = 0, g_pip_applied_h = 0;

/* cached static UI layer: per-frame work is only a full-screen copy plus the
 * PiP video blit; the page itself is re-rendered when ui_sig_calc() changes */
static uint32_t* g_ui_cache = NULL;
static uint64_t  g_ui_sig = 0;
static int       g_ui_dirty = 1;
static unsigned  g_pip_seen = 0;
static int       g_hidden_sent = 0;

/* deferred prototype helpers */
static void ui_overlay(void);
static void render_frame(void);
static void tick(double dt, double now);
static void open_sub_panel(void);
static void open_audio_panel(void);
static void switch_audio_track(int idx);
static void handle_tap(int lx, int ly);

/* ---------------- graphic.py equivalents ---------------- */
static double now_s(void) { return gfx_now(); }

static void T_txt(int x, int y, const char* s, int size, uint32_t col, const char* anchor, int bold)
{
    int ha = HA_L, va = VA_TOP;
    char h = anchor[0], v = anchor[1];
    if (h == 'm' || h == 'c') ha = HA_C;
    else if (h == 'r') ha = HA_R;
    if (v == 'm') va = VA_MID;
    else if (v == 's') va = VA_BASE;
    else if (v == 'd') va = VA_BOT;
    gfx_text(x, y, s, col, size, ha, va, bold);
}
#define TX(x, y, s, size, col, anchor) T_txt(x, y, s, size, col, anchor, 0)

static int measure(const char* s, int size) { return gfx_text_w(s, size); }

static const char* clip_fit(const char* s, int size, int maxw, char* buf, int cap)
{
    gfx_text_fit(s, maxw, size, buf, cap);
    return buf;
}

static void text_centered(int cx, int cy, const char* s, int size, uint32_t col, int maxw, int bold)
{
    char fit[512];
    if (maxw > 0) s = clip_fit(s, size, maxw, fit, sizeof(fit));
    T_txt(cx, cy, s, size, col, "mm", bold);
}

static inline void rect_b(int x0, int y0, int x1, int y1, uint32_t fill)
{
    gfx_rect(x0, y0, x1 - x0 + 1, y1 - y0 + 1, fill);
}
static inline void rect_stroke_b(int x0, int y0, int x1, int y1, uint32_t col, int w)
{
    rect_b(x0, y0, x1, y0 + w - 1, col);
    rect_b(x0, y1 - w + 1, x1, y1, col);
    rect_b(x0, y0, x0 + w - 1, y1, col);
    rect_b(x1 - w + 1, y0, x1, y1, col);
}
static inline void rr_b(int x0, int y0, int x1, int y1, int r, uint32_t fill)
{
    gfx_rr(x0, y0, x1 - x0 + 1, y1 - y0 + 1, r, fill);
}
static inline void rr_b_stroke(int x0, int y0, int x1, int y1, int r, int width, uint32_t col)
{
    gfx_rr_stroke(x0, y0, x1 - x0 + 1, y1 - y0 + 1, r, width, col);
}
static inline void overlay_b(int x0, int y0, int x1, int y1, uint32_t rgb, double alpha)
{
    int a = (int)(alpha * 255.0 + 0.5);
    if (a < 0) a = 0;
    if (a > 255) a = 255;
    gfx_rect_a(x0, y0, x1 - x0 + 1, y1 - y0 + 1, rgb, a);
}
static inline void overlay_rr(int x0, int y0, int x1, int y1, int r, uint32_t rgb, double alpha)
{
    int a = (int)(alpha * 255.0 + 0.5);
    gfx_rr_a(x0, y0, x1 - x0 + 1, y1 - y0 + 1, r, rgb, a);
}
static inline uint32_t tint(uint32_t c, double alpha)
{
    int pa = (int)lround(alpha * 100.0);
    return gfx_mix(c, T->bg, pa);
}
static void line_b(int x0, int y0, int x1, int y1, uint32_t col, int w)
{
    gfx_line(x0, y0, x1, y1, col, w);
}
static void circle_fill(int cx, int cy, int r, uint32_t col) { gfx_circle(cx, cy, r, col); }
static void circle_aa(int cx, int cy, int r, int has_fill, uint32_t fill, int has_outline, uint32_t outline, int width)
{
    if (has_fill) gfx_circle(cx, cy, r, fill);
    if (has_outline) gfx_ring(cx, cy, r, width, outline);
}
static void top_bar_card(int x0, int y0, int x1, int y1, int radius, int bar_h, uint32_t col, uint32_t card_bg)
{
    rr_b(x0, y0, x1, y1, radius, col);
    rect_b(x0, y0 + bar_h, x1, y1, card_bg);
}

static void fmt_time_buf(char* out, int cap, double sec)
{
    int s = (int)(sec > 0 ? sec : 0);
    int h = s / 3600, m = (s % 3600) / 60, ss = s % 60;
    if (h > 0) snprintf(out, cap, "%d:%02d:%02d", h, m, ss);
    else snprintf(out, cap, "%d:%02d", m, ss);
}

static void dur_text(const Video* v, char* out, int cap)
{
    if (v && v->dur > 0.05) fmt_time_buf(out, cap, v->dur);
    else snprintf(out, cap, "--:--");
}

static void size_text(unsigned long long bytes, char* out, int cap)
{
    double mb = (double)bytes / 1048576.0;
    if (mb >= 1024.0) snprintf(out, cap, "%.1f GB", mb / 1024.0);
    else snprintf(out, cap, "%.0f MB", mb);
}

static void toast(const char* fmt, ...)
{
    va_list va;
    va_start(va, fmt);
    vsnprintf(g_toast, sizeof(g_toast), TR(fmt), va);
    va_end(va);
    g_toast_until = now_s() + 2.2;
}

static int hint_off(void) { return HINT_H; }
static int chrome_top(void) { return hint_off() + TOPBAR_H; }

static int page_rows(int row_h)
{
    int n = (LH - chrome_top() - NAV_H - 14) / row_h;
    return n < 3 ? 3 : n;
}

/* ---------------- icons (h700/ui/graphic.py ctrl_icon port) ---------------- */
struct Pt { double x, y; };

static void poly(const struct Pt* p, int n, uint32_t col)
{
    double pts[64][2];
    if (n > 64) n = 64;
    for (int i = 0; i < n; i++) { pts[i][0] = p[i].x; pts[i][1] = p[i].y; }
    gfx_poly(pts, n, col);
}

static void draw_icon(double cx, double cy, const char* kind, uint32_t col, double r)
{
    if (!kind) kind = "info";
    if (!strcmp(kind, "play")) {
        struct Pt p[3] = { { cx - r * 0.6, cy - r }, { cx - r * 0.6, cy + r }, { cx + r, cy } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "pause")) {
        int w = (int)(r * 0.34 + 0.5);
        if (w < 1) w = 1;
        gfx_rect((int)(cx - r * 0.7), (int)(cy - r), w, (int)(2 * r), col);
        gfx_rect((int)(cx + r * 0.7 - w), (int)(cy - r), w, (int)(2 * r), col);
    } else if (!strcmp(kind, "prev")) {
        int bw = r * 0.20 < 1 ? 1 : (int)(r * 0.20 + 0.5);
        gfx_rect((int)(cx - r * 0.92), (int)(cy - r * 0.82), bw, (int)(r * 1.64), col);
        struct Pt p[3] = { { cx + r * 0.80, cy - r * 0.78 }, { cx + r * 0.80, cy + r * 0.78 },
                           { cx - r * 0.52, cy } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "next")) {
        int bw = r * 0.20 < 1 ? 1 : (int)(r * 0.20 + 0.5);
        gfx_rect((int)(cx + r * 0.92 - bw), (int)(cy - r * 0.82), bw, (int)(r * 1.64), col);
        struct Pt p[3] = { { cx - r * 0.80, cy - r * 0.78 }, { cx - r * 0.80, cy + r * 0.78 },
                           { cx + r * 0.52, cy } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "forward")) {
        struct Pt a[3] = { { cx - r * 0.9, cy - r * 0.6 }, { cx - r * 0.05, cy }, { cx - r * 0.9, cy + r * 0.6 } };
        struct Pt b[3] = { { cx + r * 0.05, cy - r * 0.6 }, { cx + r * 0.9, cy }, { cx + r * 0.05, cy + r * 0.6 } };
        poly(a, 3, col);
        poly(b, 3, col);
    } else if (!strcmp(kind, "heart")) {
        gfx_heart((int)lround(cx), (int)lround(cy), (int)lround(r), col, 1);
    } else if (!strcmp(kind, "heart_outline")) {
        gfx_heart((int)lround(cx), (int)lround(cy), (int)lround(r), col, 0);
    } else if (!strcmp(kind, "fullscreen")) {
        int lw = r * 0.16 < 2 ? 2 : (int)(r * 0.16 + 0.5);
        double q = r * 0.85;
        const int sg[4][2] = { { -1, -1 }, { 1, -1 }, { -1, 1 }, { 1, 1 } };
        for (int i = 0; i < 4; i++) {
            int sx = sg[i][0], sy = sg[i][1];
            gfx_line((int)(cx + sx * q), (int)(cy + sy * q), (int)(cx + sx * q),
                     (int)(cy + sy * q * 0.45), col, lw);
            gfx_line((int)(cx + sx * q), (int)(cy + sy * q), (int)(cx + sx * q * 0.45),
                     (int)(cy + sy * q), col, lw);
        }
    } else if (!strcmp(kind, "chevron")) {
        int lw = r * 0.18 < 2 ? 2 : (int)(r * 0.18 + 0.5);
        gfx_line((int)(cx - r * 0.4), (int)(cy - r * 0.8), (int)(cx + r * 0.5), (int)cy, col, lw);
        gfx_line((int)(cx + r * 0.5), (int)cy, (int)(cx - r * 0.4), (int)(cy + r * 0.8), col, lw);
    } else if (!strcmp(kind, "back")) {
        int lw = r * 0.18 < 2 ? 2 : (int)(r * 0.18 + 0.5);
        gfx_line((int)(cx + r * 0.4), (int)(cy - r * 0.8), (int)(cx - r * 0.5), (int)cy, col, lw);
        gfx_line((int)(cx - r * 0.5), (int)cy, (int)(cx + r * 0.4), (int)(cy + r * 0.8), col, lw);
    } else if (!strcmp(kind, "refresh")) {
        int lw = r * 0.17 < 2 ? 2 : (int)(r * 0.17 + 0.5);
        gfx_arc((int)cx, (int)cy, (int)(r * 0.72), lw, 40, 300, col);
        struct Pt p[3] = { { cx + r * 0.95, cy - r * 0.20 }, { cx + r * 0.30, cy - r * 0.35 },
                           { cx + r * 0.75, cy + r * 0.45 } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "power")) {
        int lw = r * 0.16 < 2 ? 2 : (int)(r * 0.16 + 0.5);
        gfx_arc((int)cx, (int)cy, (int)(r * 0.85), lw, 300, 240, col);
        gfx_line((int)cx, (int)(cy - r * 0.95), (int)cx, (int)(cy - r * 0.05), col, lw);
    } else if (!strcmp(kind, "sliders")) {
        /* gear: thick ring + 8 radial teeth */
        int lw = r * 0.30 < 2 ? 2 : (int)(r * 0.30 + 0.5);
        double rr = r * 0.58;
        gfx_ring((int)cx, (int)cy, (int)rr, lw, col);
        for (int i = 0; i < 8; i++) {
            double ang = M_PI * i / 4.0 + M_PI / 8.0;
            double c0 = cos(ang), s0 = sin(ang);
            gfx_line((int)(cx + c0 * (rr + lw * 0.15)), (int)(cy + s0 * (rr + lw * 0.15)),
                     (int)(cx + c0 * (r * 0.98)), (int)(cy + s0 * (r * 0.98)), col, lw);
        }
    } else if (!strcmp(kind, "palette")) {
        int lw = r * 0.14 < 2 ? 2 : (int)(r * 0.14 + 0.5);
        gfx_ring((int)cx, (int)cy, (int)(r * 0.9), lw, col);
        gfx_circle((int)(cx - r * 0.25), (int)(cy - r * 0.15), (int)(r * 0.2), col);
        gfx_circle((int)(cx + r * 0.30), (int)(cy - r * 0.35), (int)(r * 0.2), col);
        gfx_circle((int)(cx + r * 0.45), (int)(cy + r * 0.30), (int)(r * 0.2), col);
    } else if (!strcmp(kind, "film")) {
        int lw = r * 0.13 < 1 ? 1 : (int)(r * 0.13 + 0.5);
        rr_b_stroke((int)(cx - r * 0.95), (int)(cy - r * 0.70), (int)(cx + r * 0.95),
                    (int)(cy + r * 0.70), (int)(r * 0.18), lw, col);
        double s = r * 0.11 < 1 ? 1 : r * 0.11;
        for (int i = -1; i <= 1; i++) {
            double px0 = cx + i * r * 0.56;
            gfx_rect((int)(px0 - s), (int)(cy - r * 0.66), (int)(2 * s + 1), (int)(s * 1.7), col);
            gfx_rect((int)(px0 - s), (int)(cy + r * 0.66 - s * 1.7), (int)(2 * s + 1), (int)(s * 1.7), col);
        }
        double q = r * 0.34;
        struct Pt p[3] = { { cx - q * 0.55, cy - q }, { cx - q * 0.55, cy + q }, { cx + q * 0.95, cy } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "subtitle")) {
        int lw = r * 0.13 < 1 ? 1 : (int)(r * 0.13 + 0.5);
        rr_b_stroke((int)(cx - r * 0.92), (int)(cy - r * 0.68), (int)(cx + r * 0.92),
                    (int)(cy + r * 0.68), (int)(r * 0.20), lw, col);
        gfx_line((int)(cx - r * 0.62), (int)(cy + r * 0.10), (int)(cx + r * 0.10), (int)(cy + r * 0.10), col, lw);
        gfx_line((int)(cx - r * 0.62), (int)(cy + r * 0.40), (int)(cx + r * 0.62), (int)(cy + r * 0.40), col, lw);
    } else if (!strcmp(kind, "audio")) {
        int lw = r * 0.14 < 1 ? 1 : (int)(r * 0.14 + 0.5);
        struct Pt p[6] = {
            { cx - r * 0.80, cy - r * 0.30 }, { cx - r * 0.30, cy - r * 0.30 },
            { cx + r * 0.10, cy - r * 0.80 }, { cx + r * 0.10, cy + r * 0.80 },
            { cx - r * 0.30, cy + r * 0.30 }, { cx - r * 0.80, cy + r * 0.30 },
        };
        poly(p, 6, col);
        gfx_arc((int)(cx + r * 0.15), (int)cy, (int)(r * 0.5), lw, -60, 60, col);
        gfx_arc((int)(cx + r * 0.15), (int)cy, (int)(r * 0.85), lw, -60, 60, col);
    } else if (!strcmp(kind, "recent")) {
        int lw = r * 0.15 < 1 ? 1 : (int)(r * 0.15 + 0.5);
        double rr = r * 0.72;
        gfx_ring((int)cx, (int)cy, (int)rr, lw, col);
        gfx_line((int)cx, (int)cy, (int)cx, (int)(cy - rr * 0.60), col, lw);
        gfx_line((int)cx, (int)cy, (int)(cx + rr * 0.46), (int)(cy + rr * 0.10), col, lw);
        double ar = rr + r * 0.28;
        gfx_arc((int)cx, (int)cy, (int)ar, lw, 250, 350, col);
        double rad = 250.0 * M_PI / 180.0;
        double ex = cx + ar * cos(rad), ey = cy + ar * sin(rad);
        double q = r * 0.34;
        struct Pt p[3] = { { ex - q * 0.95, ey + q * 0.10 }, { ex + q * 0.20, ey - q * 0.85 },
                           { ex + q * 0.45, ey + q * 0.80 } };
        poly(p, 3, col);
    } else if (!strcmp(kind, "list")) {
        int lw = r * 0.14 < 1 ? 1 : (int)(r * 0.14 + 0.5);
        double s = r * 0.22;
        const double ys[3] = { -0.58, 0.0, 0.58 };
        for (int i = 0; i < 3; i++) {
            double yy = cy + r * ys[i];
            gfx_rect((int)(cx - r * 0.88), (int)(yy - s / 2), (int)s, (int)s, col);
            gfx_line((int)(cx - r * 0.52), (int)yy, (int)(cx + r * 0.88), (int)yy, col, lw);
        }
    } else if (!strcmp(kind, "folder_video")) {
        gfx_rr((int)(cx - r), (int)(cy - r * 0.6), (int)(2 * r), (int)(r * 1.35), (int)(r * 0.22), col);
        gfx_rr((int)(cx - r), (int)(cy - r * 0.92), (int)(r * 0.85), (int)(r * 0.55), (int)(r * 0.2), col);
        double q = r * 0.34;
        struct Pt p[3] = { { cx - q * 0.7, cy - q }, { cx - q * 0.7, cy + q }, { cx + q, cy } };
        poly(p, 3, T ? T->bg : 0xFFFFFF);
    } else if (!strcmp(kind, "info")) {
        int lw = r * 0.15 < 2 ? 2 : (int)(r * 0.15 + 0.5);
        gfx_ring((int)cx, (int)cy, (int)(r * 0.85), lw, col);
        gfx_circle((int)cx, (int)(cy - r * 0.45), (int)(r * 0.11), col);
        gfx_rect((int)(cx - lw / 2), (int)(cy - r * 0.18), lw, (int)(r * 0.72), col);
    } else {
        gfx_circle((int)cx, (int)cy, (int)(r * 0.4), col);
    }
}

static void icon_aa(int cx, int cy, const char* kind, uint32_t col, int r)
{
    draw_icon((double)cx, (double)cy, kind, col, (double)r);
}

/* ---------------- top strip: status bar / hints ---------------- */
static int psm_ready(void)
{
    static int ok = -1;
    if (ok < 0) ok = R_SUCCEEDED(psmInitialize()) ? 1 : 0;
    return ok;
}

static void render_status_bar(void)
{
    if (g_panel) return;
    static char tbuf[16];
    time_t now = time(NULL);
    struct tm* lt = localtime(&now);
    if (lt) strftime(tbuf, sizeof(tbuf), "%H:%M", lt);
    else snprintf(tbuf, sizeof(tbuf), "--:--");
    int w = LW;
    uint32_t col = tint(T->fg, 0.75);
    int cy = HINT_H / 2 + 1;
    TX(14, cy, tbuf, 18, col, "lm");

    int rx = w - 14;
    double t = now_s();
    if (g_battery < 0 || t - g_battery_t > 20.0) {
        g_battery_t = t;
        u32 pct = 0;
        if (psm_ready() && R_SUCCEEDED(psmGetBatteryChargePercentage(&pct))) g_battery = (int)pct;
        else g_battery = -1;
    }
    if (t - g_batst_t > 2.0) {
        g_batst_t = t;
        g_bat_chg = 0;
    }
    int bw = 28, bh = 15;
    int bx = rx - bw;
    int by = cy - bh / 2;
    rr_b_stroke(bx, by, bx + bw, by + bh, 3, 2, col);
    rect_b(bx + bw + 2, cy - 3, bx + bw + 5, cy + 3, col);
    if (g_battery >= 0) {
        int inner_w = bw - 6;
        int fill_w = inner_w * g_battery / 100;
        if (fill_w < 2) fill_w = 2;
        uint32_t fill_col = g_bat_chg ? T->accent : (g_battery <= 15 ? 0xE57373 : col);
        rect_b(bx + 3, by + 3, bx + 3 + fill_w, by + bh - 3, fill_col);
        if (g_bat_chg) {
            int mx = bx + bw / 2;
            const int bolt[6][2] = { { 3, -6 }, { -2, 1 }, { 0, 1 }, { -3, 6 }, { 2, -1 }, { 0, -1 } };
            for (int i = 0; i < 5; i++)
                gfx_line(mx + bolt[i][0], cy + bolt[i][1], mx + bolt[i + 1][0], cy + bolt[i + 1][1], 0xFFFFFF, 2);
        }
        char lbl[12];
        snprintf(lbl, sizeof(lbl), "%d%%", g_battery);
        int lw = measure(lbl, 17);
        TX(bx - 7, cy, lbl, 17, col, "rm");
        rx = bx - 7 - lw - 12;
    } else {
        rx = bx - 12;
    }
    if (g_net_ok < 0 || t - g_net_t > 10.0) {
        g_net_t = t;
        g_net_ok = net_is_up() ? 1 : 0;
    }
    int n = 5, bar_w = 4, gap = 3, step = bar_w + gap;
    int total_w = n * step - gap;
    int left = rx - total_w;
    int base = by + bh;
    int max_h = bh + 3;
    for (int i = 0; i < n; i++) {
        int hh = (int)lround(max_h * (i + 1) / (double)n);
        if (hh < 3) hh = 3;
        uint32_t c = g_net_ok ? col : tint(T->fg, 0.22);
        rect_b(left + i * step, base - hh, left + i * step + bar_w, base, c);
    }
}

static void help_bar(const char* const* btns, const char* const* labels, int n, int y)
{
    int x = 10;
    for (int i = 0; i < n; i++) {
        int bw = measure(btns[i], 15) + 12;
        if (bw < 24) bw = 24;
        rr_b(x, y - 11, x + bw, y + 11, 5, T->panel_d);
        TX(x + bw / 2, y, btns[i], 15, T->highlight, "mm");
        int lw = measure(TR(labels[i]), 15) + 10;
        TX(x + bw + 4, y, TR(labels[i]), 15, T->text_sub, "lm");
        x += bw + lw + 14;
    }
}

static int hint_items_width(const char* const* btns, const char* const* labels, int n)
{
    int t = 0;
    for (int i = 0; i < n; i++) {
        int bw = measure(btns[i], 15) + 12;
        if (bw < 24) bw = 24;
        t += bw + measure(TR(labels[i]), 15) + 10 + 14;
    }
    return t;
}

static int ctrl_shown(void) { return g_ctrl_until > 0 && now_s() < g_ctrl_until; }
static void show_ctrl(void) { g_ctrl_until = now_s() + CTRL_HIDE_AFTER; }

static void render_hints(void)
{
    if (!g_set.hints) return;
    if (g_panel) return;
    if (g_toast[0] && now_s() < g_toast_until) return;
    const char* btns[8];
    const char* labels[8];
    int n = 0;
    const char* trig = TR(g_set.trig_double ? "\u53cc\u51fb\u5207\u96c6" : "\u5207\u96c6");
    if (g_page == PAGE_PLAYER && g_fullscreen) {
        if (!g_playing) {
            btns[n] = "\u2190\u2192"; labels[n++] = "\u9009\u62e9";
            btns[n] = "\u2191"; labels[n++] = "\u8fdb\u5ea6\u6761";
            btns[n] = "A"; labels[n++] = "\u6267\u884c";
            btns[n] = "Y"; labels[n++] = "\u7ee7\u7eed\u64ad\u653e";
            btns[n] = "B"; labels[n++] = "\u56de\u5c0f\u7a97";
        } else {
            btns[n] = "A"; labels[n++] = "\u6682\u505c";
            btns[n] = "Y"; labels[n++] = "\u63a7\u4ef6";
            btns[n] = "\u2190\u2192"; labels[n++] = "\u00b110s";
            btns[n] = "ZL/ZR"; labels[n++] = trig;
            btns[n] = "B"; labels[n++] = "\u51fa\u5c0f\u7a97";
        }
    } else if (g_page == PAGE_PLAYER) {
        btns[n] = "\u2190\u2192\u2191\u2193"; labels[n++] = "\u9009\u5143\u7d20";
        btns[n] = "A"; labels[n++] = "\u6267\u884c";
        btns[n] = "Y"; labels[n++] = "\u6682\u505c";
        btns[n] = "ZL/ZR"; labels[n++] = trig;
        btns[n] = "L/R"; labels[n++] = "\u5207\u9875";
        btns[n] = "B"; labels[n++] = "\u56de\u89c6\u9891\u5e93";
    } else if (g_page == PAGE_LIBRARY && g_level == LEVEL_ROOT) {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u62e9";
        btns[n] = "A"; labels[n++] = "\u8fdb\u5165";
        btns[n] = "L/R"; labels[n++] = "\u5207\u9875";
        btns[n] = "B\u00d72"; labels[n++] = "\u9000\u51fa";
    } else if (g_page == PAGE_LIBRARY) {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u62e9";
        btns[n] = "A"; labels[n++] = "\u64ad\u653e";
        btns[n] = "B"; labels[n++] = "\u8fd4\u56de";
        btns[n] = "L/R"; labels[n++] = "\u5207\u9875";
        btns[n] = "X"; labels[n++] = "\u6536\u85cf";
        btns[n] = "Y"; labels[n++] = "\u89c6\u56fe";
    } else if (g_page == PAGE_SETTINGS && g_set_level == 0) {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u5206\u7ec4";
        btns[n] = "A"; labels[n++] = "\u8fdb\u5165";
        btns[n] = "\u2190\u2192"; labels[n++] = "\u7ffb\u9875";
        btns[n] = "B"; labels[n++] = "\u9000\u51fa\u8bbe\u7f6e";
    } else if (g_page == PAGE_SETTINGS && g_set_level == 1) {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u9879";
        btns[n] = "A"; labels[n++] = "\u4fee\u6539";
        btns[n] = "\u2190\u2192"; labels[n++] = "\u7ffb\u9875";
        btns[n] = "B"; labels[n++] = "\u56de\u5206\u7ec4";
    } else if (g_page == PAGE_SETTINGS) {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u9879";
        btns[n] = "A"; labels[n++] = "\u786e\u5b9a";
        btns[n] = "\u2190\u2192"; labels[n++] = "\u7ffb\u9875";
        btns[n] = "B"; labels[n++] = "\u8fd4\u56de";
    } else {
        btns[n] = "\u2191\u2193"; labels[n++] = "\u9009\u62e9";
        btns[n] = "A"; labels[n++] = "\u786e\u8ba4";
        btns[n] = "B"; labels[n++] = "\u8fd4\u56de";
    }
    while (n > 3 && hint_items_width(btns, labels, n) > LW - 20) n--;
    help_bar(btns, labels, n, 17);
}

static void render_top_strip(void)
{
    if (g_set.hints) { render_hints(); return; }
    render_status_bar();
}

static void topbar(const char* title, const char* right, int back, const char* icon)
{
    int w = LW;
    int y = hint_off() + TOPBAR_H / 2 + 2;
    int x = 14;
    char fit[160];
    if (back) {
        icon_aa(x + 8, y, "back", T->highlight, 11);
        x += 28;
    }
    TX(x, y, clip_fit(TR(title), 24, w - x - 150, fit, sizeof(fit)), 24, T->fg, "lm");
    int rx = w - 14;
    if (icon && *icon) {
        icon_aa(rx - 10, y, icon, T->text_sub, 10);
        rx -= 34;
    }
    if (right && *right) TX(rx, y, TR(right), 17, T->text_sub, "rm");
    gfx_line(0, hint_off() + TOPBAR_H + 2, w, hint_off() + TOPBAR_H + 2, tint(T->fg, 0.10), 1);
}

static void render_nav(void)
{
    int w = LW, h = LH;
    int top = h - NAV_H;
    rect_b(0, top, w, h, T->bg);
    gfx_line(0, top, w, top, tint(T->fg, 0.10), 1);
    double step = w / 3.0;
    for (int i = 0; i < 3; i++) {
        int cx = (int)(step * (i + 0.5));
        int cy = top + NAV_H / 2;
        int sel = (i == g_page);
        const char* label = TR(PAGE_LABELS[i]);
        int ir = 11, gap = 11;
        int tw = measure(label, 16);
        int gw = ir * 2 + gap + tw;
        int x0 = cx - gw / 2;
        int pad = 16;
        if (sel) {
            int pw = gw + pad * 2;
            int ph = 20;
            rr_b(cx - pw / 2, cy - ph, cx + pw / 2, cy + ph, ph, tint(T->highlight, 0.12));
        }
        uint32_t col = sel ? T->highlight : tint(T->fg, 0.55);
        icon_aa(x0 + ir, cy, PAGE_ICONS[i], col, ir);
        TX(x0 + ir * 2 + gap, cy, label, 16, col, "lm");
    }
    render_top_strip();
}

static void render_toast(void)
{
    if (!g_toast[0] || now_s() >= g_toast_until) { g_toast[0] = 0; return; }
    int w = LW;
    int tw = measure(g_toast, 18) + 48;
    int x0 = (w - tw) / 2;
    if (x0 < 6) x0 = 6;
    int y0 = 6, y1 = y0 + 36;
    overlay_rr(x0, y0, x0 + tw, y1, 18, 0x0e1016, 0.62);
    rr_b_stroke(x0, y0, x0 + tw, y1, 18, 2, tint(T->highlight, 0.55));
    text_centered(x0 + tw / 2, y0 + 18, g_toast, 18, 0xFFFFFF, 0, 0);
}

/* ---------------- queue helpers ---------------- */
static Video* cur_video(void) { return g_cur_path[0] ? lib_find(g_cur_path) : NULL; }

static void set_cur(const char* path)
{
    snprintf(g_cur_path, sizeof(g_cur_path), "%s", path ? path : "");
}

static void vq_set(Video** items, int n, int index)
{
    if (n > QUEUE_MAX) n = QUEUE_MAX;
    for (int i = 0; i < n; i++) snprintf(g_vq.paths[i], PATH_LEN, "%s", items[i]->path);
    g_vq.n = n;
    g_vq.index = (index >= 0 && index < n) ? index : (n > 0 ? 0 : -1);
}

static void vq_relink(void)
{
    int w = 0;
    int new_idx = 0;
    for (int i = 0; i < g_vq.n; i++) {
        Video* v = lib_find(g_vq.paths[i]);
        if (!v) continue;
        if (i <= g_vq.index) new_idx = w;
        if (w != i) snprintf(g_vq.paths[w], PATH_LEN, "%s", v->path);
        w++;
    }
    g_vq.n = w;
    if (w == 0) g_vq.index = -1;
    else {
        if (new_idx < 0) new_idx = 0;
        if (new_idx >= w) new_idx = w - 1;
        g_vq.index = new_idx;
    }
    /* keep the current pointer in sync */
    if (g_cur_path[0] && !lib_find(g_cur_path)) g_cur_path[0] = 0;
    if (g_cur_path[0] == 0 && g_vq.n > 0) set_cur(g_vq.paths[g_vq.index]);
}

/* ---------------- library page ---------------- */
#define ROWS_MAX 4000
static Video* g_rows[ROWS_MAX];

static int is_grid(void) { return g_set.view_idx == 1; }

static void grid_dims(int w, int* cols, int* gap, int* cw, int* ch)
{
    int c = (w >= 900) ? 4 : ((w >= 620) ? 3 : 2);
    int g = 10;
    int cellw = (w - g * (c + 1)) / c;
    int cellh = cellw * 9 / 16;
    if (cols) *cols = c;
    if (gap) *gap = g;
    if (cw) *cw = cellw;
    if (ch) *ch = cellh;
}

static int grid_rows_fit(int gap, int ch)
{
    int avail = LH - chrome_top() - NAV_H - 12;
    int rows = (avail + gap) / (ch + 26 + gap);
    return rows < 1 ? 1 : rows;
}

static int per_page(void)
{
    if (g_level != LEVEL_FOLDER) return page_rows(GROUP_ROW_H);
    if (is_grid()) {
        int cols, gap, cw, ch;
        grid_dims(LW, &cols, &gap, &cw, &ch);
        int n = cols * grid_rows_fit(gap, ch);
        return n < 2 ? 2 : n;
    }
    return page_rows(VIDEO_ROW_H);
}

static int abs_sel(int n, int per, int sel)
{
    int lo = g_page_no * per;
    int cnt = n - lo;
    if (cnt > per) cnt = per;
    if (cnt < 1) cnt = 1;
    if (sel < 0) sel = 0;
    if (sel >= cnt) sel = cnt - 1;
    return lo + sel;
}

static int clamp_sel(int n, int per, int cur)
{
    int lo = g_page_no * per;
    int cnt = n - lo;
    if (cnt > per) cnt = per;
    if (cnt < 1) cnt = 1;
    if (cur >= cnt) cur = cnt - 1;
    if (cur < 0) cur = 0;
    return cur;
}

static const Img* thumb_img(Video* v)
{
    if (!g_set.thumb || !v || !v->thumb_ok) return NULL;
    char tp[PATH_LEN + 64];
    lib_thumb_path(v, tp, sizeof(tp));
    char key[PATH_LEN + 80];
    snprintf(key, sizeof(key), "img:%s", tp);
    return img_get(key);
}

static void group_card(int x, int y, int w, int gi, int selected)
{
    int h = GROUP_ROW_H;
    const char* key = lib_group_key(gi);
    const char* name = TR(lib_group_name(gi));
    if (selected) {
        rr_b(x, y, x + w, y + h, 10, tint(T->accent, 0.20));
        rr_b_stroke(x, y, x + w, y + h, 10, 2, T->accent);
    } else {
        rr_b(x, y, x + w, y + h, 10, T->panel);
    }
    int cy = y + h / 2;
    const char* icon = "folder_video";
    if (!strcmp(key, GKEY_FAV)) icon = "heart";
    else if (!strcmp(key, GKEY_RECENT)) icon = "recent";
    else if (!strcmp(key, GKEY_ALL)) icon = "list";
    icon_aa(x + 26, cy, icon, selected ? T->highlight : T->text_sub, 13);
    char fit[160];
    TX(x + 50, cy, clip_fit(name, 21, w - 130, fit, sizeof(fit)), 21, T->fg, "lm");
    const char* sub = lib_group_sub(gi);
    if (sub && *sub) {
        TX(x + 50, cy + 17, clip_fit(TR(sub), 13, w - 130, fit, sizeof(fit)), 13, T->text_sub, "lm");
    }
    char num[16];
    snprintf(num, sizeof(num), "%d", lib_group_n(gi));
    TX(x + w - 14, cy, num, 19, selected ? T->fg : T->text_sub, "rm");
}

static void empty_hint(int top, int bottom, const char* msg)
{
    int cy = (top + bottom) / 2;
    icon_aa(LW / 2, cy - 34, "film", tint(T->fg, 0.25), 26);
    text_centered(LW / 2, cy + 8,
                  msg ? msg : TR("\u628a\u89c6\u9891\u653e\u8fdb SD \u5361\u7684 video \u76ee\u5f55\u540e\u91cd\u65b0\u626b\u63cf"),
                  18, T->text_sub, LW - 60, 0);
}

static void page_mark(int n, int page, int top, int bottom, int per)
{
    int pages = (n + per - 1) / per;
    if (pages < 1) pages = 1;
    if (pages <= 1) return;
    int x = LW - 8;
    int dot = 5;
    int total = pages * (dot + 4) - 4;
    int y0 = top + ((bottom - top - total) / 2 > 0 ? (bottom - top - total) / 2 : 0);
    for (int i = 0; i < pages; i++) {
        uint32_t c = (i == page) ? T->accent : tint(T->fg, 0.22);
        circle_fill(x, y0 + i * (dot + 4), dot / 2 + 1, c);
    }
}

static void render_lib_root(int w, int h)
{
    int n = lib_count();
    char right[64];
    right[0] = 0;
    if (n > 0) snprintf(right, sizeof(right), TR("\u5171 %d \u4e2a\u89c6\u9891"), n);
    topbar("\u89c6\u9891\u5e93", right, 0, lib_scanning() ? "refresh" : NULL);
    if (n && g_set.thumb && thumbs_pending() > 0) {
        int have = 0;
        for (int i = 0; i < n; i++) { Video* v = lib_at(i); if (v && v->thumb_ok) have++; }
        if (have < n) {
            char buf[64];
            snprintf(buf, sizeof(buf), TR("\u83b7\u53d6\u7f29\u7565\u56fe %d/%d"), have, n);
            text_centered(w / 2, hint_off() + TOPBAR_H / 2 + 2, buf, 17, T->text_sub, 0, 0);
        }
    }
    int top = chrome_top() + 6;
    int bottom = h - NAV_H - 10;
    int per = page_rows(GROUP_ROW_H);
    int cnt = lib_group_count();
    int pages = (cnt + per - 1) / per;
    if (pages < 1) pages = 1;
    if (g_page_no >= pages) { g_page_no = pages - 1; g_row_sel = 0; }
    if (g_page_no < 0) g_page_no = 0;
    int lo = g_page_no * per;
    int hi = lo + per;
    if (hi > cnt) hi = cnt;
    int y = top + 4;
    for (int i = lo; i < hi; i++) {
        group_card(14, y, w - 28, i, (i - lo) == g_row_sel);
        y += GROUP_ROW_H + SET_GAP;
    }
    if (cnt == 0) empty_hint(top, bottom, NULL);
    page_mark(cnt, g_page_no, top, bottom, per);
}

static void grid_cell(int x, int y, int cw, int ch, Video* v, int selected, int playing)
{
    int ty0 = y, ty1 = y + ch;
    const Img* img = thumb_img(v);
    if (img) {
        gfx_img(x, ty0, cw, ch, img, 0, 8);
    } else {
        rr_b(x, ty0, x + cw, ty1, 8, tint(T->fg, 0.10));
        icon_aa(x + cw / 2, ty0 + ch / 2, "film", tint(T->fg, 0.30), (int)(ch * 0.22));
    }
    if (selected) rr_b_stroke(x - 3, ty0 - 3, x + cw + 3, ty1 + 3, 10, 3, T->accent);
    if (playing) {
        circle_aa(x + cw / 2, ty0 + ch / 2, (int)(ch * 0.22), 1, tint(0x000000, 0.55), 0, 0, 0);
        icon_aa(x + cw / 2, ty0 + ch / 2, "play", 0xFFFFFF, (int)(ch * 0.12));
    }
    if (lib_is_fav(v->path)) {
        circle_fill(x + cw - 14, ty0 + 14, 12, 0x1b1f27);
        icon_aa(x + cw - 14, ty0 + 14, "heart", 0xFF6B6B, 7);
    }
    char dur[24];
    dur_text(v, dur, sizeof(dur));
    int dw = measure(dur, 13) + 12;
    rr_b(x + cw - dw - 6, ty1 - 22, x + cw - 6, ty1 - 5, 4, 0x12151b);
    text_centered(x + cw - 6 - dw / 2, ty1 - 13, dur, 13, 0xE6E9EF, 0, 0);
    double rp = lib_resume_of(v->path);
    if (rp > 5.0 && v->dur > 0) {
        double frac = rp / v->dur;
        if (frac < 0) frac = 0;
        if (frac > 1) frac = 1;
        rr_b(x, ty1 - 4, x + cw, ty1, 2, 0x2a2f3a);
        rr_b(x, ty1 - 4, x + (int)(cw * frac), ty1, 2, T->accent);
    }
    char fit[200];
    TX(x + 2, ty1 + 15, clip_fit(v->name, 16, cw - 4, fit, sizeof(fit)), 16,
       selected ? T->fg : T->text_sub, "lm");
}

static void video_row(int x, int y, int w, int hh, Video* v, int selected, int playing)
{
    if (selected) {
        rr_b(x, y, x + w, y + hh, 9, tint(T->accent, 0.20));
        rr_b_stroke(x, y, x + w, y + hh, 9, 2, T->accent);
    } else {
        rr_b(x, y, x + w, y + hh, 9, T->panel);
    }
    int tx0 = x + 8, ty0 = y + 7, tx1 = tx0 + THUMB_W, ty1 = ty0 + THUMB_H;
    const Img* img = thumb_img(v);
    if (img) {
        gfx_img(tx0, ty0, THUMB_W, THUMB_H, img, 0, 5);
    } else {
        rr_b(tx0, ty0, tx1, ty1, 5, tint(T->fg, 0.10));
        icon_aa((tx0 + tx1) / 2, (ty0 + ty1) / 2, "film", tint(T->fg, 0.30), 13);
    }
    if (playing) {
        circle_fill(tx0 + THUMB_W - 12, ty1 - 11, 10, T->accent);
        icon_aa(tx0 + THUMB_W - 12, ty1 - 11, "play", 0xFFFFFF, 5);
    }
    int lx = tx1 + 14;
    int cy = y + hh / 2;
    char fit[256];
    TX(lx, cy - 10, clip_fit(v->name, 21, w - THUMB_W - 90, fit, sizeof(fit)), 21, T->fg, "lm");
    char extu[16], sz[24], dr[24], meta[96];
    int ei = 0;
    for (const char* p = v->ext; *p && ei < 15; p++) {
        if (*p == '.') continue;
        extu[ei++] = (char)toupper((unsigned char)*p);
    }
    extu[ei] = 0;
    size_text(v->size, sz, sizeof(sz));
    dur_text(v, dr, sizeof(dr));
    snprintf(meta, sizeof(meta), "%s \u00b7 %s \u00b7 %s", extu, sz, dr);
    TX(lx, cy + 13, clip_fit(meta, 14, w - THUMB_W - 120, fit, sizeof(fit)), 14, T->text_sub, "lm");
    int rx = x + w - 12;
    if (lib_is_fav(v->path)) {
        icon_aa(rx, cy, "heart", T->heart, 9);
        rx -= 26;
    }
    if (lib_resume_of(v->path) > 5.0) {
        icon_aa(rx, cy, "recent", tint(T->fg, 0.55), 9);
    }
}

static void render_lib_grid(int w, Video** rows, int nr, int top, int bottom)
{
    (void)bottom;
    int cols, gap, cw, ch;
    grid_dims(w, &cols, &gap, &cw, &ch);
    int per = per_page();
    int lo = g_page_no * per;
    int hi = lo + per;
    if (hi > nr) hi = nr;
    if (hi <= lo) return;
    int cell_h = ch + 26;
    int y = top + 2;
    int k = 0;
    for (int i = lo; i < hi; i++, k++) {
        int col = k % cols;
        if (col == 0 && k > 0) y += cell_h + gap;
        int x = gap + col * (cw + gap);
        grid_cell(x, y, cw, ch, rows[i], k == g_row_sel,
                  g_cur_path[0] && !strcmp(rows[i]->path, g_cur_path));
    }
}

static void render_lib_list(int w, Video** rows, int nr, int top, int bottom)
{
    (void)bottom;
    int per = per_page();
    int lo = g_page_no * per;
    int y = top;
    for (int k = 0; k < per; k++) {
        int i = lo + k;
        if (i >= nr) break;
        video_row(14, y, w - 28, VIDEO_ROW_H, rows[i], k == g_row_sel,
                  g_cur_path[0] && !strcmp(rows[i]->path, g_cur_path));
        y += VIDEO_ROW_H + 4;
    }
}

static const char* group_title(void)
{
    if (!strcmp(g_cur_group, GKEY_ALL)) return TR("\u5168\u90e8\u89c6\u9891");
    if (!strcmp(g_cur_group, GKEY_FAV)) return TR("\u6211\u7684\u6536\u85cf");
    if (!strcmp(g_cur_group, GKEY_RECENT)) return TR("\u6700\u8fd1\u64ad\u653e");
    static char nb[128];
    path_base(g_cur_group, nb, sizeof(nb));
    if (!nb[0]) snprintf(nb, sizeof(nb), "%s", g_cur_group);
    return nb;
}

static void render_lib_folder(int w, int h)
{
    int nr = lib_videos_of(g_cur_group, g_rows, ROWS_MAX);
    const char* gname = group_title();
    char right[64];
    right[0] = 0;
    if (nr > 0) snprintf(right, sizeof(right), TR("%d \u4e2a\u89c6\u9891"), nr);
    topbar(gname, right, 1, NULL);
    int top = chrome_top() + 4;
    int bottom = h - NAV_H - 10;
    int per = per_page();
    if (nr > 0) {
        int pages = (nr + per - 1) / per;
        if (pages < 1) pages = 1;
        if (g_page_no >= pages) { g_page_no = 0; g_row_sel = 0; }
    }
    if (is_grid() && g_set.thumb) render_lib_grid(w, g_rows, nr, top, bottom);
    else render_lib_list(w, g_rows, nr, top, bottom);
    if (nr == 0) empty_hint(top, bottom, TR("\u6ca1\u6709\u53ef\u64ad\u653e\u7684\u89c6\u9891"));
    page_mark(nr, g_page_no, top, bottom, per);
}

static void render_library(void)
{
    int w = LW, h = LH;
    if (g_level == LEVEL_ROOT) render_lib_root(w, h);
    else render_lib_folder(w, h);
}

/* ---------------- settings page ---------------- */
enum { SK_TOGGLE = 0, SK_CYCLE, SK_ACTION };

typedef struct {
    const char* key;
    const char* label;
    const char* desc;
    int kind;
    const char* const* opts;   // NULL for theme_idx / volume
    int nopts;
} SetRow;

typedef struct {
    const char* key;
    const char* name;
    const char* icon;
    int action;                // 1 = direct action group (exit)
} SetGroup;

static const SetRow ROWS_UI[] = {
    { "theme_idx", "\u4e3b\u9898", NULL, SK_CYCLE, NULL, 0 },
    { "lang_idx", "\u8bed\u8a00", NULL, SK_CYCLE, LANG_NAMES, 2 },
    { "hints", "\u6309\u952e\u63d0\u793a", "\u9876\u90e8\u5c45\u4e2d\u663e\u793a\u6309\u952e\u8bf4\u660e;\u5173\u95ed\u540e\u8be5\u884c\u663e\u793a\u65f6\u95f4/\u7535\u91cf/\u7f51\u7edc", SK_TOGGLE, NULL, 0 },
    { "show_fps", "\u663e\u793a\u5e27\u7387", NULL, SK_TOGGLE, NULL, 0 },
    { "__guide", "\u4f7f\u7528\u8bf4\u660e", NULL, SK_ACTION, NULL, 0 },
    { "__about", "\u5173\u4e8e", NULL, SK_ACTION, NULL, 0 },
};
static const SetRow ROWS_PLAY[] = {
    { "speed_idx", "\u9ed8\u8ba4\u500d\u901f", NULL, SK_CYCLE, SPEED_NAMES, 6 },
    { "aspect", "\u9ed8\u8ba4\u753b\u9762\u6bd4\u4f8b", NULL, SK_CYCLE, ASPECT_NAMES, 5 },
    { "auto_next", "\u81ea\u52a8\u4e0b\u4e00\u96c6", "\u64ad\u5b8c\u81ea\u52a8\u64ad\u653e\u540c\u76ee\u5f55\u4e0b\u4e00\u4e2a\u6587\u4ef6", SK_TOGGLE, NULL, 0 },
    { "auto_resume", "\u8bb0\u4f4f\u64ad\u653e\u4f4d\u7f6e", "\u4e0b\u6b21\u6253\u5f00\u540c\u4e00\u6587\u4ef6\u4ece\u4e0a\u6b21\u4f4d\u7f6e\u7ee7\u7eed", SK_TOGGLE, NULL, 0 },
    { "trig_double", "\u6273\u673a\u53cc\u51fb\u5207\u96c6", NULL, SK_TOGGLE, NULL, 0 },
    { "hwdec", "\u89e3\u7801\u65b9\u5f0f", "\u786c\u89e3\u7528 NVDEC,\u8f6f\u89e3\u7528 CPU", SK_CYCLE, HWDEC_NAMES, 3 },
};
static const SetRow ROWS_SUB[] = {
    { "sub_visible", "\u5b57\u5e55\u663e\u793a", NULL, SK_TOGGLE, NULL, 0 },
    { "sub_size", "\u5b57\u5e55\u5927\u5c0f", NULL, SK_CYCLE, SUB_SIZE_NAMES, 5 },
    { "sub_delay_idx", "\u5b57\u5e55\u5ef6\u8fdf", NULL, SK_CYCLE, SUB_DELAY_NAMES, 7 },
    { "sub_charset_idx", "\u5b57\u5e55\u7f16\u7801", NULL, SK_CYCLE, CHARSET_NAMES, 6 },
};
static const SetRow ROWS_FEAT[] = {
    { "keep_screen_on", "\u64ad\u653e\u65f6\u4e0d\u4f11\u7720", NULL, SK_TOGGLE, NULL, 0 },
    { "hide_progress", "\u9690\u85cf\u8fdb\u5ea6\u6761", "\u9690\u53bb\u5168\u5c4f\u64ad\u653e\u65f6\u5e95\u90e8\u7684\u7ec6\u8fdb\u5ea6\u6761", SK_TOGGLE, NULL, 0 },
    { "__reset_settings", "\u6062\u590d\u521d\u59cb\u8bbe\u7f6e", "\u5168\u90e8\u8bbe\u7f6e\u6062\u590d\u9ed8\u8ba4\u503c\uff0c\u4e0d\u5f71\u54cd\u89c6\u9891\u548c\u6536\u85cf", SK_ACTION, NULL, 0 },
};
static const SetRow ROWS_SCAN[] = {
    { "scan_idx", "\u626b\u63cf\u8303\u56f4", "\u626b\u6574\u5f20\u5361\u4f1a\u6162\u4e00\u4e9b", SK_CYCLE, SCAN_SCOPES, 2 },
    { "view_idx", "\u89c6\u9891\u5e93\u89c6\u56fe", NULL, SK_CYCLE, VIEW_NAMES, 2 },
    { "thumb", "\u7f29\u7565\u56fe", NULL, SK_TOGGLE, NULL, 0 },
    { "__rescan", "\u91cd\u65b0\u626b\u63cf", NULL, SK_ACTION, NULL, 0 },
    { "__clear_thumb", "\u6e05\u7a7a\u7f29\u7565\u56fe\u7f13\u5b58", NULL, SK_ACTION, NULL, 0 },
};

static const SetGroup GROUPS[6] = {
    { "ui", "\u754c\u9762\u8bbe\u7f6e", "palette", 0 },
    { "play", "\u64ad\u653e\u8bbe\u7f6e", "play", 0 },
    { "sub", "\u5b57\u5e55\u8bbe\u7f6e", "subtitle", 0 },
    { "feat", "\u529f\u80fd\u8bbe\u7f6e", "sliders", 0 },
    { "scan", "\u626b\u63cf\u4e0e\u7f13\u5b58", "film", 0 },
    { "__exit_app", "\u9000\u51fa\u7a0b\u5e8f", "power", 1 },
};
#define GROUP_N 6

static const SetRow* group_rows(int gi, int* n)
{
    switch (gi) {
        case 0: *n = (int)(sizeof(ROWS_UI) / sizeof(ROWS_UI[0])); return ROWS_UI;
        case 1: *n = (int)(sizeof(ROWS_PLAY) / sizeof(ROWS_PLAY[0])); return ROWS_PLAY;
        case 2: *n = (int)(sizeof(ROWS_SUB) / sizeof(ROWS_SUB[0])); return ROWS_SUB;
        case 3: *n = (int)(sizeof(ROWS_FEAT) / sizeof(ROWS_FEAT[0])); return ROWS_FEAT;
        case 4: *n = (int)(sizeof(ROWS_SCAN) / sizeof(ROWS_SCAN[0])); return ROWS_SCAN;
        default: *n = 0; return NULL;
    }
}

static int opt_count(const SetRow* r)
{
    if (!strcmp(r->key, "theme_idx")) return theme_count();
    if (!strcmp(r->key, "volume")) return 11;
    return r->nopts;
}

static const char* opt_name(const SetRow* r, int i, char* buf, int cap)
{
    if (!strcmp(r->key, "theme_idx")) return theme_label(i);
    if (!strcmp(r->key, "volume")) {
        snprintf(buf, cap, "%d%%", VOLS[i]);
        return buf;
    }
    if (i >= 0 && i < r->nopts) return TR(r->opts[i]);
    return "";
}

static int opt_current(const SetRow* r)
{
    const char* k = r->key;
    if (!strcmp(k, "theme_idx")) return g_set.theme_idx;
    if (!strcmp(k, "lang_idx")) return g_set.lang_idx;
    if (!strcmp(k, "res")) return 0;
    if (!strcmp(k, "volume")) {
        int v = g_set.volume, best = 0, bd = 1 << 30;
        for (int i = 0; i < 11; i++) {
            int d = abs(VOLS[i] - v);
            if (d < bd) { bd = d; best = i; }
        }
        return best;
    }
    if (!strcmp(k, "speed_idx")) return g_speed_idx;
    if (!strcmp(k, "aspect")) return g_set.aspect_idx;
    if (!strcmp(k, "auto_next")) return g_set.auto_next;
    if (!strcmp(k, "auto_resume")) return g_set.auto_resume;
    if (!strcmp(k, "trig_double")) return g_set.trig_double;
    if (!strcmp(k, "hwdec")) return g_set.hwdec_idx;
    if (!strcmp(k, "sub_visible")) return g_set.sub_visible;
    if (!strcmp(k, "sub_size")) return g_set.sub_size;
    if (!strcmp(k, "sub_delay_idx")) return g_set.sub_delay_idx;
    if (!strcmp(k, "sub_charset_idx")) return g_set.sub_charset_idx;
    if (!strcmp(k, "keep_screen_on")) return g_set.keep_screen_on;
    if (!strcmp(k, "lid_blanking")) return g_set.lid_blanking;
    if (!strcmp(k, "hide_progress")) return g_set.hide_progress;
    if (!strcmp(k, "scan_idx")) return g_set.scan_idx;
    if (!strcmp(k, "view_idx")) return g_set.view_idx;
    if (!strcmp(k, "thumb")) return g_set.thumb;
    return 0;
}

static void set_value_buf(const SetRow* r, char* out, int cap)
{
    out[0] = 0;
    const char* k = r->key;
    if (!strcmp(k, "volume")) { snprintf(out, cap, "%d%%", g_set.volume); return; }
    if (!strcmp(k, "theme_idx")) { snprintf(out, cap, "%s", theme_label(g_set.theme_idx)); return; }
    if (!strcmp(k, "res")) { snprintf(out, cap, "1280\u00d7720"); return; }
    if (r->kind == SK_CYCLE) {
        char b[48];
        int cur = opt_current(r);
        int n = opt_count(r);
        if (cur < 0) cur = 0;
        if (cur >= n && n > 0) cur = n - 1;
        snprintf(out, cap, "%s", opt_name(r, cur, b, sizeof(b)));
        return;
    }
    if (r->kind == SK_TOGGLE) {
        snprintf(out, cap, "%s", TR(opt_current(r) ? "\u5f00" : "\u5173"));
        return;
    }
}

static void group_summary(int gi, char* out, int cap)
{
    out[0] = 0;
    int n = 0;
    const SetRow* rows = group_rows(gi, &n);
    int lim = n < 3 ? n : 3;
    int off = 0;
    for (int i = 0; i < lim; i++) {
        const SetRow* r = &rows[i];
        char val[80];
        set_value_buf(r, val, sizeof(val));
        if (!val[0]) continue;
        if (r->kind != SK_ACTION && (off < cap - 4)) {
            off += snprintf(out + off, cap - off, "%s%s %s", off ? " \u00b7 " : "",
                            TR(r->label), val);
        } else if (r->kind == SK_TOGGLE && (off < cap - 4)) {
            off += snprintf(out + off, cap - off, "%s%s %s", off ? " \u00b7 " : "",
                            TR(r->label), val);
        }
    }
}

static void set_group_card(int x, int y, int w, int gi, int selected)
{
    const SetGroup* g = &GROUPS[gi];
    int h = GROUP_ROW_H;
    const char* name = TR(g->name);
    if (selected) {
        rr_b(x, y, x + w, y + h, 10, tint(T->accent, 0.20));
        rr_b_stroke(x, y, x + w, y + h, 10, 2, T->accent);
    } else {
        rr_b(x, y, x + w, y + h, 10, T->panel);
    }
    int cy = y + h / 2;
    icon_aa(x + 26, cy, g->icon, selected ? T->highlight : T->text_sub, 13);
    char summary[160], fit[200];
    group_summary(gi, summary, sizeof(summary));
    if (summary[0]) {
        TX(x + 50, cy - 8, clip_fit(name, 21, w - 190, fit, sizeof(fit)), 21, T->fg, "lm");
        TX(x + 50, cy + 13, clip_fit(summary, 13, w - 130, fit, sizeof(fit)), 13, T->text_sub, "lm");
    } else {
        TX(x + 50, cy, clip_fit(name, 21, w - 190, fit, sizeof(fit)), 21, T->fg, "lm");
    }
    if (strcmp(g->key, "__exit_app") != 0)
        icon_aa(x + w - 20, cy, "chevron", tint(T->fg, 0.40), 9);
}

static void set_card(int x, int y, int w, const SetRow* r, int selected)
{
    int h = SET_ROW_H;
    int has_desc = r->desc && *r->desc;
    if (selected) {
        rr_b(x, y, x + w, y + h, 10, tint(T->accent, 0.18));
        rr_b_stroke(x, y, x + w, y + h, 10, 2, T->accent);
    } else {
        rr_b(x, y, x + w, y + h, 10, T->panel);
    }
    char fit[200];
    const char* label = TR(r->label);
    char val[80];
    set_value_buf(r, val, sizeof(val));
    if (has_desc) {
        TX(x + 16, y + 18, clip_fit(label, 20, w - 130, fit, sizeof(fit)), 20, T->fg, "lm");
        TX(x + 16, y + 40, clip_fit(TR(r->desc), 13, w - 40, fit, sizeof(fit)), 13, T->text_sub, "lm");
    } else {
        TX(x + 16, y + h / 2, clip_fit(label, 20, w - 150, fit, sizeof(fit)), 20, T->fg, "lm");
    }
    int rx = x + w - 16;
    if (r->kind == SK_ACTION) {
        icon_aa(rx - 6, y + h / 2, "chevron", T->highlight, 10);
    } else {
        TX(rx, y + h / 2, clip_fit(val, 18, 120, fit, sizeof(fit)), 18,
           selected ? T->highlight : T->text_sub, "rm");
    }
}

static void opt_card(int x, int y, int w, const SetRow* r, int i, int cursor, int used)
{
    int h = OPT_ROW_H;
    if (cursor) {
        rr_b(x, y, x + w, y + h, 10, tint(T->accent, 0.22));
        rr_b_stroke(x, y, x + w, y + h, 10, 2, T->accent);
    } else {
        rr_b(x, y, x + w, y + h, 10, T->panel);
    }
    char b[64], fit[200];
    const char* nm = opt_name(r, i, b, sizeof(b));
    TX(x + 18, y + h / 2, clip_fit(nm, 20, w - 150, fit, sizeof(fit)), 20, T->fg, "lm");
    if (used) TX(x + w - 18, y + h / 2, TR("\u4f7f\u7528\u4e2d"), 16, T->highlight, "rm");
}

static const char* res_label(void)
{
    static char b[24];
    snprintf(b, sizeof(b), "1280\u00d7720");
    return b;
}

static void render_set_home(int w, int h)
{
    topbar("\u8bbe\u7f6e", res_label(), 0, NULL);
    int top = chrome_top() + 6;
    int bottom = h - NAV_H - 10;
    int per = page_rows(GROUP_ROW_H);
    int pages = (GROUP_N + per - 1) / per;
    if (g_page_no >= pages) g_page_no = pages - 1;
    if (g_page_no < 0) g_page_no = 0;
    int lo = g_page_no * per;
    int hi = lo + per;
    if (hi > GROUP_N) hi = GROUP_N;
    int y = top + 4;
    for (int i = lo; i < hi; i++) {
        set_group_card(14, y, w - 28, i, (i - lo) == g_set_sel);
        y += GROUP_ROW_H + SET_GAP;
    }
    page_mark(GROUP_N, g_page_no, top, bottom, per);
}

static void render_set_rows(int w, int h)
{
    int n = 0;
    const SetRow* rows = group_rows(g_set_tab, &n);
    topbar(GROUPS[g_set_tab].name, "", 1, NULL);
    int top = chrome_top() + 6;
    int bottom = h - NAV_H - 10;
    int per = page_rows(SET_ROW_H);
    int pages = (n + per - 1) / per;
    if (pages < 1) pages = 1;
    if (g_page_no >= pages) g_page_no = pages - 1;
    if (g_page_no < 0) g_page_no = 0;
    int lo = g_page_no * per;
    int hi = lo + per;
    if (hi > n) hi = n;
    int y = top + 2;
    for (int i = lo; i < hi && rows; i++) {
        set_card(14, y, w - 28, &rows[i], (i - lo) == g_set_sel);
        y += SET_ROW_H + SET_GAP;
    }
    page_mark(n, g_page_no, top, bottom, per);
}

static void render_set_options(int w, int h)
{
    int n = 0;
    const SetRow* rows = group_rows(g_set_tab, &n);
    if (!rows || g_opt_row < 0 || g_opt_row >= n) return;
    const SetRow* r = &rows[g_opt_row];
    int cnt = opt_count(r);
    topbar(r->label, "", 1, NULL);
    int top = chrome_top() + 6;
    int bottom = h - NAV_H - 10;
    int per = page_rows(OPT_ROW_H);
    int pages = (cnt + per - 1) / per;
    if (pages < 1) pages = 1;
    if (g_page_no >= pages) g_page_no = pages - 1;
    if (g_page_no < 0) g_page_no = 0;
    int cur = opt_current(r);
    int lo = g_page_no * per;
    int cur_rel = (cur >= lo && cur < lo + per) ? cur - lo : -1;
    int hi = lo + per;
    if (hi > cnt) hi = cnt;
    int y = top + 2;
    for (int i = lo; i < hi; i++) {
        int k = i - lo;
        opt_card(14, y, w - 28, r, i, k == g_opt_sel, k == cur_rel);
        y += OPT_ROW_H + SET_GAP;
    }
    page_mark(cnt, g_page_no, top, bottom, per);
}

static void render_settings(void)
{
    int w = LW, h = LH;
    if (g_set_level == 0) render_set_home(w, h);
    else if (g_set_level == 1) render_set_rows(w, h);
    else render_set_options(w, h);
}

/* ---------------- panels ---------------- */
static void render_list_panel(void)
{
    int w = LW, h = LH;
    overlay_b(0, 0, w, h, 0x000000, 0.74);
    int n = g_panel_data.n;
    int sel = g_panel_data.sel;
    int rowh = 42, head = 46, maxrows = 8;
    int bw = w - 40;
    if (bw > 460) bw = 460;
    int x0 = (w - bw) / 2;
    int vis = n < maxrows ? n : maxrows;
    int bh = head + vis * rowh + 30;
    int y0 = (h - bh) / 2;
    rr_b(x0, y0, x0 + bw, y0 + bh, 16, T->panel);
    rr_b_stroke(x0, y0, x0 + bw, y0 + bh, 16, 2, tint(T->fg, 0.12));
    top_bar_card(x0, y0, x0 + bw, y0 + bh, 16, 8, T->accent, T->panel);
    text_centered(x0 + bw / 2, y0 + 26, g_panel_data.title, 19, T->fg, 0, 0);
    int start = 0;
    if (sel >= maxrows) start = sel - maxrows + 1;
    int yy = y0 + head;
    int shown = 0;
    char fit[160];
    for (int i = start; i < n && shown < maxrows; i++, shown++) {
        PItem* it = &g_panel_data.items[i];
        if (it->header) {
            TX(x0 + 22, yy + rowh / 2, it->label, 15, T->accent, "lm");
        } else {
            int focused = (i == sel);
            if (focused) rr_b(x0 + 10, yy + 3, x0 + bw - 10, yy + rowh - 3, 10, tint(T->accent, 0.22));
            TX(x0 + 26, yy + rowh / 2, clip_fit(it->label, 18, bw - 150, fit, sizeof(fit)), 18,
               it->disabled ? T->text_sub : T->fg, "lm");
            if (it->sub[0])
                TX(x0 + bw - 52, yy + rowh / 2, clip_fit(it->sub, 13, 96, fit, sizeof(fit)), 13, T->text_sub, "rm");
            if (it->selected) circle_fill(x0 + bw - 30, yy + rowh / 2, 6, T->accent);
        }
        yy += rowh;
    }
    const char* hint = g_panel_data.hint[0] ? g_panel_data.hint : TR("\u2191\u2193 \u9009\u62e9 \u00b7 A \u5207\u6362 \u00b7 B \u5173\u95ed");
    text_centered(x0 + bw / 2, y0 + bh - 15, TR(hint), 13, T->text_sub, 0, 0);
}

static void render_about(void)
{
    int w = LW, h = LH;
    overlay_b(0, 0, w, h, 0x000000, 0.60);
    int bw = w - 48;
    if (bw > 468) bw = 468;
    int bh = 356;
    int x0 = (w - bw) / 2, y0 = (h - bh) / 2;
    int cx = x0 + bw / 2;
    rr_b(x0, y0, x0 + bw, y0 + bh, 18, T->panel);
    rr_b_stroke(x0, y0, x0 + bw, y0 + bh, 18, 2, tint(T->fg, 0.12));
    top_bar_card(x0, y0, x0 + bw, y0 + bh, 18, 8, T->accent, T->panel);
    const Img* logo = as_logo();
    if (logo && logo->rgba) gfx_img(cx - 36, y0 + 22, 72, 72, logo, 0, 0);
    text_centered(cx, y0 + 112, "MuMu Video", 27, T->fg, 0, 0);
    text_centered(cx, y0 + 138, TR("\u4e3a\u638c\u673a\u800c\u751f\u7684\u672c\u5730\u89c6\u9891\u64ad\u653e\u5668"), 14, T->text_sub, 0, 0);
    char ver[32];
    snprintf(ver, sizeof(ver), "v%s", MUMU_VERSION);
    int vw = measure(ver, 15) + 28;
    rr_b(cx - vw / 2, y0 + 154, cx + vw / 2, y0 + 178, 12, tint(T->accent, 0.16));
    text_centered(cx, y0 + 166, ver, 15, T->highlight, 0, 0);
    gfx_line(x0 + 26, y0 + 192, x0 + bw - 26, y0 + 192, tint(T->fg, 0.10), 1);
    char vcnt[24];
    snprintf(vcnt, sizeof(vcnt), "%d", lib_count());
    const char* keys[6] = { "\u4f5c\u8005", "\u8bbe\u5907", "\u5c4f\u5e55", "\u8fd0\u884c\u73af\u5883", "\u89c6\u9891", "\u652f\u6301\u683c\u5f0f" };
    const char* vals[6] = { "\u6c90\u6728SD (Hua Miller)", "Nintendo Switch", "1280\u00d7720",
                            "libnx \u00b7 ffmpeg \u00b7 NVDEC", vcnt, "mp4 mkv avi ts wmv" };
    int yy = y0 + 212;
    char fit[160];
    for (int i = 0; i < 6; i++) {
        TX(x0 + 28, yy, TR(keys[i]), 15, T->text_sub, "lm");
        TX(x0 + bw - 28, yy, clip_fit(vals[i], 15, bw - 150, fit, sizeof(fit)), 15, T->fg, "rm");
        yy += 20;
    }
    text_centered(cx, y0 + bh - 18, TR("B / A \u5173\u95ed"), 14, T->text_sub, 0, 0);
}

/* ---------------- guide ---------------- */
struct GuideSec { const char* title; const char* btn[6]; const char* desc[6]; int n; };
static const struct GuideSec GUIDE[] = {
    { "\u4e24\u79cd\u6a21\u5f0f",
      { "\u5c0f\u7a97", "\u5168\u5c4f", "A / -", "B" },
      { "\u5de6\u753b\u9762+\u4e0b\u65b9\u4fe1\u606f+\u53f3\u4fa7\u64ad\u653e\u5217\u8868", "\u7eaf\u51c0\u753b\u9762,\u5e95\u90e8\u4e00\u6761\u8d34\u8fb9\u7ec6\u8fdb\u5ea6\u6761",
        "\u5c0f\u7a97 \u2192 \u5168\u5c4f\u64ad\u653e", "\u5168\u5c4f \u2192 \u5c0f\u7a97 \u2192 \u89c6\u9891\u5e93 \u9010\u7ea7\u9000\u51fa" }, 4 },
    { "\u65b9\u5411\u952e\u600e\u4e48\u7528",
      { "\u5c0f\u7a97\u4e2d", "\u5168\u5c4f\u64ad\u653e\u4e2d", "\u5168\u5c4f\u6682\u505c\u540e", "A" },
      { "\u2191\u2193\u2190\u2192 \u53ea\u5728\u5143\u7d20\u95f4\u9009:\u753b\u9762/\u4fe1\u606f/\u5217\u8868", "\u2190\u2192 \u5feb\u8fdb\u9000",
        "\u2190\u2192 \u9009\u63a7\u4ef6,\u2191 \u8df3\u5230\u8fdb\u5ea6\u6761", "\u6267\u884c\u5f53\u524d\u9009\u4e2d\u7684\u4e1c\u897f" }, 4 },
    { "\u5c0f\u7a97\u9009\u5143\u7d20",
      { "\u9009\u4e2d\u753b\u9762", "\u9009\u4e2d\u5217\u8868", "\u9009\u4e2d\u4fe1\u606f\u533a", "\u5c0f\u7a97\u4e0d\u653e\u63a7\u4ef6" },
      { "\u6309 A \u8fdb\u5168\u5c4f\u64ad\u653e", "\u2191\u2193 \u6362\u96c6,\u6309 A \u64ad\u8be5\u96c6", "\u6309 A \u5207\u6362\u6536\u85cf",
        "\u8fdb\u5ea6\u53ea\u753b\u5728\u5f53\u524d\u96c6\u5e95\u90e8" }, 4 },
    { "\u64ad\u653e\u4e0e\u6682\u505c",
      { "A / Y", "\u5168\u5c4f Y", "ZL / ZR", "L / R" },
      { "\u64ad\u653e \u00b7 \u6682\u505c(\u4e24\u79cd\u6a21\u5f0f\u90fd\u53ef\u7528)", "\u663e\u793a / \u6536\u8d77\u63a7\u4ef6, \u4e0d\u6682\u505c",
        "\u4e0a\u4e00\u96c6 / \u4e0b\u4e00\u96c6(\u53cc\u51fb\u786e\u8ba4)", "\u5c0f\u7a97\u4e0b\u5207\u9875,\u5168\u5c4f\u4e0b\u65e0\u6548" }, 4 },
    { "\u753b\u9762\u4e0e\u58f0\u97f3",
      { "L3", "+", "X", "-", "\u753b\u9762\u6bd4\u4f8b" },
      { "\u5b57\u5e55\u5f00/\u5173/\u6362\u8f68", "\u5207\u6362\u97f3\u8f68", "\u7ea2\u5fc3\u6536\u85cf", "\u5168\u5c4f / \u5c0f\u7a97",
        "\u5728 \u8bbe\u7f6e \u2192 \u64ad\u653e\u8bbe\u7f6e \u91cc\u6539" }, 5 },
    { "\u81ea\u52a8\u4e0e\u7f13\u5b58",
      { "\u81ea\u52a8\u4e0b\u4e00\u96c6", "\u8bb0\u4f4f\u4f4d\u7f6e", "\u7f29\u7565\u56fe" },
      { "\u540c\u76ee\u5f55\u6309\u6587\u4ef6\u540d\u987a\u5e8f\u7eed\u64ad", "\u5feb\u64ad\u5b8c\u7684\u4f1a\u81ea\u52a8\u5fd8\u6389\u65ad\u70b9",
        "\u540e\u53f0\u62bd\u5e27,\u9996\u6b21\u9700\u8981\u7b49\u4e00\u4e0b" }, 3 },
    { "\u89e6\u5c4f\u4e0e\u9000\u51fa",
      { "\u89e6\u5c4f", "\u62d6\u52a8", "\u957f\u6309 ZL+ZR", "\u89e6\u6478/\u6309\u952e" },
      { "\u70b9\u6309\u753b\u9762/\u6309\u94ae/\u8fdb\u5ea6\u6761", "\u5217\u8868\u53ef\u4e0a\u4e0b\u6eda\u52a8", "\u9000\u51fa\u7a0b\u5e8f", "\u5747\u53ef\u64cd\u4f5c" }, 4 },
};
#define GUIDE_N ((int)(sizeof(GUIDE) / sizeof(GUIDE[0])))

static void render_guide(void)
{
    int w = LW, h = LH;
    overlay_b(0, 0, w, h, 0x000000, 0.80);
    int head = 52;
    rect_b(0, 0, w, head + 4, 0x12151b);
    text_centered(w / 2, head - 18, TR("\u4f7f\u7528\u8bf4\u660e"), 24, 0xFFFFFF, 0, 0);
    int bottom = h - 40;
    /* keep the selected section visible */
    int i; (void)i;
    int first = 0;
    for (;;) {
        int yy = head + 8;
        int found = 0;
        for (int k = first; k < GUIDE_N; k++) {
            int hh = 34 + GUIDE[k].n * 30;
            if (yy + hh > bottom) break;
            if (k == g_guide_sel) { found = 1; break; }
            yy += hh + 8;
        }
        if (found || first >= g_guide_sel) break;
        first++;
    }
    int yy = head + 8;
    char fit[200];
    for (int k = first; k < GUIDE_N; k++) {
        const struct GuideSec* sec = &GUIDE[k];
        int hh = 34 + sec->n * 30;
        if (yy + hh > bottom) break;
        int sel = (k == g_guide_sel);
        rr_b(16, yy, w - 16, yy + hh, 10, sel ? tint(T->accent, 0.16) : T->panel);
        if (sel) rr_b_stroke(16, yy, w - 16, yy + hh, 10, 2, T->accent);
        TX(30, yy + 17, clip_fit(TR(sec->title), 18, w - 90, fit, sizeof(fit)), 18,
           sel ? T->highlight : T->fg, "lm");
        int ry = yy + 40;
        for (int j = 0; j < sec->n; j++) {
            const char* btn = TR(sec->btn[j]);
            int bw = measure(btn, 14) + 14;
            if (bw < 30) bw = 30;
            rr_b(30, ry - 11, 30 + bw, ry + 11, 5, T->panel_d);
            text_centered(30 + bw / 2, ry, btn, 14, T->highlight, 0, 0);
            TX(30 + bw + 12, ry, clip_fit(TR(sec->desc[j]), 15, w - 90 - bw - 20, fit, sizeof(fit)), 15,
               T->text_sub, "lm");
            ry += 30;
        }
        yy += hh + 8;
    }
    text_centered(w / 2, h - 22, TR("\u2191\u2193 \u7ffb\u770b \u00b7 B \u5173\u95ed"), 15, 0xC8CDD6, 0, 0);
}

static void render_panel(void)
{
    if (g_panel == PANEL_GUIDE) render_guide();
    else if (g_panel == PANEL_TRACKS) render_list_panel();
    else render_about();
}

/* ---------------- splash ---------------- */
static void render_splash(const char* status)
{
    int w = LW, h = LH;
    gfx_gradient(0, 0, w, h, 0xE53935, 0x7F1414);
    rect_stroke_b(0, 0, w - 1, h - 1, 0x000000, 2);
    const Img* logo = as_logo();
    if (logo && logo->rgba) {
        gfx_img(w / 2 - 100, h / 2 - 30 - 100, 200, 200, logo, 0, 0);
    } else {
        rr_b(w / 2 - 90, h / 2 - 130, w / 2 + 90, h / 2 + 50, 32, 0xFFFFFF);
        text_centered(w / 2, h / 2 - 40, "M", 72, 0xE53935, 0, 1);
    }
    text_centered(w / 2, h / 2 + 96, "MuMuVideo", 40, 0xFFFFFF, 0, 1);
    text_centered(w / 2, h / 2 + 134, TR("MuMu \u89c6\u9891 \u00b7 Switch \u7248"), 16, 0xE3F2FD, 0, 0);
    char ver[32];
    snprintf(ver, sizeof(ver), "v%s", MUMU_VERSION);
    text_centered(w / 2, h - 20, ver, 13, 0xBBDEFB, 0, 0);
    if (status && *status) text_centered(w / 2, h - 44, TR(status), 15, 0xE3F2FD, 0, 0);
}

/* ---------------- player page ---------------- */
static void win_geom(int w, int h, int* wx, int* wy, int* ww, int* wh,
                     int* qx, int* qw, int* qh, int* my, int* mh)
{
    int top = hint_off() + 8;
    int q_w = (int)(w * 0.315);
    int q_x = w - q_w - 10;
    int w_x = 10;
    int w_w = q_x - 20;
    int w_h = (int)(w_w * 9 / 16);
    int q_h = h - NAV_H - 10 - top;
    int m_y = top + w_h + 8;
    int m_h = q_h - w_h - 8;
    *wx = w_x; *wy = top; *ww = w_w; *wh = w_h;
    *qx = q_x; *qw = q_w; *qh = q_h; *my = m_y; *mh = m_h;
}

static void pip_dims(int* pw, int* ph)
{
    int wx, wy, ww, wh, qx, qw, qh, my, mh;
    win_geom(LW, LH, &wx, &wy, &ww, &wh, &qx, &qw, &qh, &my, &mh);
    int x0 = LSX(wx), x1 = LSX(wx + ww);
    int y0 = LSX(wy), y1 = LSX(wy + wh);
    *pw = x1 - x0;
    *ph = y1 - y0;
    if (*pw < 16) *pw = 16;
    if (*ph < 16) *ph = 16;
}

static void sync_pip_mode(void)
{
    int want_full = (g_page == PAGE_PLAYER && g_fullscreen && g_loaded);
    if (!want_full) {
        int pw, ph;
        pip_dims(&pw, &ph);
        if (g_pip_applied == 1 && g_pip_applied_w == pw && g_pip_applied_h == ph) return;
        player_set_pip(1, pw, ph);
        g_pip_applied = 1; g_pip_applied_w = pw; g_pip_applied_h = ph;
    } else {
        if (g_pip_applied == 0) return;
        player_set_pip(0, 0, 0);
        g_pip_applied = 0;
    }
}

static const char* decode_label(void)
{
    if (g_set.hwdec_idx == 2) return TR("\u8f6f\u4ef6\u89e3\u7801");
    return TR("\u786c\u4ef6\u89e3\u7801");
}

static void render_player_empty(int w, int h)
{
    rect_b(0, 0, w, h, 0x05060a);
    int cy = h / 2;
    icon_aa(w / 2, cy - 46, "film", tint(T->fg, 0.30), 30);
    text_centered(w / 2, cy + 6, TR("\u672a\u5728\u64ad\u653e"), 26, T->fg, 0, 0);
    const char* hint = lib_count() ? TR("\u5728\u89c6\u9891\u5e93\u91cc\u9009\u4e00\u90e8\u5f00\u59cb")
                                   : TR("\u628a\u89c6\u9891\u653e\u8fdb SD \u5361\u7684 video \u76ee\u5f55\u540e\u91cd\u65b0\u626b\u63cf");
    text_centered(w / 2, cy + 40, hint, 17, T->text_sub, w - 70, 0);
    Video* v = cur_video();
    if (v) {
        char fit[160];
        text_centered(w / 2, cy + 74, clip_fit(v->name, 16, w - 80, fit, sizeof(fit)), 16,
                      tint(T->fg, 0.45), 0, 0);
    }
}

static void render_video_meta(int x, int y, int w, int h)
{
    Video* v = cur_video();
    if (!v) return;
    /* the 960x540 canvas leaves less height under the video box than H700's
     * 720x480 layout; compress spacing when the info area is short */
    int compact = (h < 105);
    int gap = compact ? 2 : 8;
    int yy = y + 2;
    char fit[200];
    TX(x, yy, clip_fit(v->name, 20, w - 4, fit, sizeof(fit)), 20, T->fg, "la");
    yy += gfx_text_h(20) + gap;
    int mid = yy + gfx_text_h(14) / 2;
    char folder[160];
    path_base(v->folder, folder, sizeof(folder));
    if (!folder[0]) snprintf(folder, sizeof(folder), "%s", v->folder);
    char fclip[160];
    clip_fit(folder, 14, 120, fclip, sizeof(fclip));
    icon_aa(x + 7, mid + 1, "folder_video", T->text_sub, 7);
    int fx = x + 18;
    TX(fx, mid, fclip, 14, T->text_sub, "lm");
    char extu[16], dr[24], sz[24], rest[96];
    int ei = 0;
    for (const char* p = v->ext; *p && ei < 15; p++) {
        if (*p == '.') continue;
        extu[ei++] = (char)toupper((unsigned char)*p);
    }
    extu[ei] = 0;
    double dd = (g_loaded && g_f_dur > 0) ? g_f_dur : v->dur;
    if (dd > 0.05) fmt_time_buf(dr, sizeof(dr), dd); else snprintf(dr, sizeof(dr), "--:--");
    size_text(v->size, sz, sizeof(sz));
    snprintf(rest, sizeof(rest), "%s \u00b7 %s \u00b7 %s", extu, dr, sz);
    TX(fx + measure(fclip, 14) + 8, mid, rest, 14, T->text_sub, "lm");
    yy += gfx_text_h(14) + gap;
    int vw = 0, vh = 0;
    if (g_player_open) { vw = g_player.vwidth; vh = g_player.vheight; }
    int naud = g_player_open ? player_audio_count(&g_player) : 0;
    int nsub = g_player_open ? player_sub_count(&g_player) : 0;
    double sp = SPEEDS[g_speed_idx];
    char tags[4][40];
    int nt = 0;
    if (vw > 0) snprintf(tags[nt++], 40, "%d\u00d7%d", vw, vh);
    if (fabs(sp - 1.0) > 1e-6) snprintf(tags[nt++], 40, "%s", SPEED_NAMES[g_speed_idx]);
    if (naud > 1) snprintf(tags[nt++], 40, TR("\u97f3\u8f68 %d"), naud);
    if (nsub > 0) snprintf(tags[nt++], 40, TR("\u5b57\u5e55 %d"), nsub);
    int tx = x;
    for (int i = 0; i < nt; i++) {
        int tw = measure(tags[i], 13) + 14;
        if (tx + tw > x + w) break;
        rr_b(tx, yy, tx + tw, yy + 20, 10, tint(T->fg, 0.07));
        text_centered(tx + tw / 2, yy + 10, tags[i], 13, T->text_sub, 0, 0);
        tx += tw + 6;
    }
    int by = y + h - (compact ? 12 : 14);
    if (lib_is_fav(v->path)) {
        icon_aa(x + 9, by, "heart", T->heart, 9);
        TX(x + 24, by, TR("\u5df2\u6536\u85cf"), 14, T->heart, "lm");
    } else {
        icon_aa(x + 9, by, "heart_outline", T->text_sub, 9);
        TX(x + 24, by, TR("\u6536\u85cf"), 14, T->text_sub, "lm");
    }
    const char* hint = (g_focus_area == FA_VIDEO) ? TR("A \u5168\u5c4f\u64ad\u653e")
                     : (g_focus_area == FA_QUEUE) ? TR("A \u64ad\u653e\u8be5\u96c6") : TR("A \u6536\u85cf");
    TX(x + w, by, hint, 14, T->highlight, "rm");
    if (g_focus_area == FA_META) rr_b_stroke(x - 6, y - 6, x + w + 6, y + h + 6, 8, 2, T->accent);
}

static void queue_row(int x, int y, int w, int h, const char* path, int current, int focused)
{
    int tw = 76;
    int th = tw * 9 / 16;
    int ty = y + (h - th) / 2;
    if (focused) {
        rr_b(x - 9, y - 4, x + w + 9, y + h + 4, 8, tint(T->accent, 0.14));
        rr_b_stroke(x - 9, y - 4, x + w + 9, y + h + 4, 8, 2, T->accent);
    } else if (current) {
        rr_b_stroke(x - 9, y - 4, x + w + 9, y + h + 4, 8, 2, tint(T->accent, 0.55));
    }
    Video* v = lib_find(path);
    const Img* img = v ? thumb_img(v) : NULL;
    if (img) {
        gfx_img(x, ty, tw, th, img, 0, 4);
    } else {
        rr_b(x, ty, x + tw, ty + th, 4, tint(T->fg, 0.10));
        icon_aa(x + tw / 2, ty + th / 2, "film", tint(T->fg, 0.30), 10);
    }
    int lx = x + tw + 9;
    char nm[160];
    if (v) snprintf(nm, sizeof(nm), "%s", v->name);
    else path_stem(path, nm, sizeof(nm));
    char fit[160];
    TX(lx, y + 9, clip_fit(nm, 14, w - tw - 12, fit, sizeof(fit)), 14,
       (current || focused) ? T->fg : T->text_sub, "lm");
    char dr[24];
    if (v) dur_text(v, dr, sizeof(dr)); else snprintf(dr, sizeof(dr), "--:--");
    TX(lx, y + 30, dr, 13, T->text_sub, "lm");
    if (current) {
        icon_aa(lx + measure(dr, 13) + 12, y + 30, g_playing ? "pause" : "play", T->accent, 6);
        double ratio = (g_f_dur > 0) ? g_f_pos / g_f_dur : 0.0;
        if (ratio < 0) ratio = 0;
        if (ratio > 1) ratio = 1;
        int by = y + h - 1;
        rr_b(x, by, x + w, by + 3, 1, tint(T->fg, 0.10));
        rr_b(x, by, x + (int)(w * ratio < 2 ? 2 : w * ratio), by + 3, 1, T->accent);
    }
}

static void render_queue_panel(int x, int y, int w, int h)
{
    rr_b(x, y, x + w, y + h, 8, T->panel);
    if (g_focus_area == FA_QUEUE) rr_b_stroke(x, y, x + w, y + h, 8, 2, tint(T->accent, 0.6));
    if (g_vq.n <= 0) {
        icon_aa(x + w / 2, y + h / 2 - 14, "list", tint(T->fg, 0.25), 18);
        text_centered(x + w / 2, y + h / 2 + 16, TR("\u961f\u5217\u4e3a\u7a7a"), 15, T->text_sub, w - 20, 0);
        return;
    }
    int row_h = 56;
    int rows = (h - 30) / row_h;
    if (rows < 1) rows = 1;
    int cur = g_vq.index < 0 ? 0 : g_vq.index;
    int foc = (g_focus_area == FA_QUEUE) ? g_queue_sel : cur;
    int top_i = foc - rows / 2;
    int max_top = g_vq.n - rows;
    if (max_top < 0) max_top = 0;
    if (top_i > max_top) top_i = max_top;
    if (top_i < 0) top_i = 0;
    char num[24];
    snprintf(num, sizeof(num), "%d/%d", cur + 1, g_vq.n);
    TX(x + 12, y + 16, TR("\u64ad\u653e\u5217\u8868"), 15, T->text_sub, "lm");
    TX(x + w - 12, y + 16, num, 15, T->text_sub, "rm");
    int yy = y + 28;
    int lim = top_i + rows;
    if (lim > g_vq.n) lim = g_vq.n;
    for (int k = top_i; k < lim; k++) {
        queue_row(x + 14, yy, w - 28, row_h - 8, g_vq.paths[k], k == cur,
                  k == foc && g_focus_area == FA_QUEUE);
        yy += row_h;
    }
    if (g_vq.n > rows) {
        int bar_h = (int)((y + h - 6 - yy + row_h) * (double)rows / g_vq.n);
        if (bar_h < 14) bar_h = 14;
        int denom = g_vq.n - rows;
        if (denom < 1) denom = 1;
        int ty = y + 28 + (int)((yy - 6 - y - 28 - bar_h) * (double)top_i / denom);
        rr_b(x + w - 5, y + 28, x + w - 2, y + h - 6, 1, tint(T->fg, 0.06));
        rr_b(x + w - 5, ty, x + w - 2, ty + bar_h, 1, T->accent);
    }
}

static void draw_subtitles(int vx, int vy, int vw, int vh, int base_px)
{
    if (!g_set.sub_visible || !g_loaded) return;
    double pos = player_pos(&g_player);
    if (pos <= 0) return;
    const char* texts[4];
    int n = subs_active(pos, SUB_DELAYS[g_set.sub_delay_idx], texts, 4);
    if (n <= 0) return;
    int px = base_px * SUB_SIZES[g_set.sub_size] / 100;
    if (px < 10) px = 10;
    int lh = gfx_text_h(px);
    int cx = vx + vw / 2;
    int bottom = vy + vh - vh * 6 / 100 - (g_fullscreen ? 6 : 2);
    for (int ti = 0; ti < n; ti++) {
        const char* t = texts[ti];
        int lines = 1;
        for (const char* q = t; *q; q++) if (*q == '\n') lines++;
        int y = bottom - (lines - 1) * lh;
        const char* p = t;
        while (*p) {
            char line[400];
            int o = 0;
            while (*p && *p != '\n' && o < 399) line[o++] = *p++;
            if (*p == '\n') p++;
            line[o] = 0;
            if (line[0]) {
                static const int off[8][2] = { { -2, 0 }, { 2, 0 }, { 0, -2 }, { 0, 2 },
                                               { -1, -2 }, { 1, -2 }, { -1, 2 }, { 1, 2 } };
                for (int k = 0; k < 8; k++)
                    T_txt(cx + off[k][0], y + off[k][1], line, px, 0x000000, "mm", 0);
                T_txt(cx, y, line, px, 0xFFFFFF, "mm", 0);
            }
            y += lh;
        }
        bottom -= lines * lh + 2;
    }
}

static void render_mini_progress(int w, int h)
{
    if (g_set.hide_progress) return;
    double ratio = (g_f_dur > 0) ? g_f_pos / g_f_dur : 0.0;
    if (ratio < 0) ratio = 0;
    if (ratio > 1) ratio = 1;
    int bh = 3;
    int y0 = h - bh;
    rect_b(0, y0, w, h, 0x1A1D24);
    if (ratio > 0) {
        int rw = (int)(w * ratio);
        if (rw < 2) rw = 2;
        rect_b(0, y0, rw, h, T->accent);
    }
}

static void render_seek_osd(int w, int h)
{
    int cx = w / 2, cy = h / 2;
    int bw = 220, bh = 104;
    overlay_rr(cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2, 14, 0x0B0D12, 0.72);
    rr_b_stroke(cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2, 14, 2, tint(0xFFFFFF, 0.18));
    const char* kind = g_seek_osd_acc > 0 ? "forward" : "back";
    icon_aa(cx - 62, cy - 24, kind, T->accent, 15);
    char lbl[48];
    snprintf(lbl, sizeof(lbl), TR("%+d \u79d2"), g_seek_osd_acc);
    TX(cx - 38, cy - 24, lbl, 24, 0xFFFFFF, "lm");
    char t1[24], t2[24], tl[64];
    fmt_time_buf(t1, sizeof(t1), g_seek_from);
    fmt_time_buf(t2, sizeof(t2), g_seek_osd_target);
    snprintf(tl, sizeof(tl), "%s \u2192 %s", t1, t2);
    text_centered(cx, cy + 12, tl, 17, 0xC9CFDA, 0, 0);
    double ratio = (g_f_dur > 0) ? g_seek_osd_target / g_f_dur : 0.0;
    if (ratio < 0) ratio = 0;
    if (ratio > 1) ratio = 1;
    int py = cy + 34;
    rr_b(cx - bw / 2 + 24, py, cx + bw / 2 - 24, py + 5, 2, 0x333A46);
    rr_b(cx - bw / 2 + 24, py, cx - bw / 2 + 24 + (int)((bw - 48) * ratio), py + 5, 2, T->accent);
    circle_fill(cx - bw / 2 + 24 + (int)((bw - 48) * ratio), py + 2, 5, 0xFFFFFF);
}

static void render_fs_controls(int w, int h)
{
    int bh = 140;
    int y0 = h - bh;
    overlay_b(-2, y0, w + 2, h + 2, 0x080A0F, 0.82);
    overlay_b(-2, -2, w + 2, 36, 0x080A0F, 0.78);
    const char* tip = g_playing ? TR("Y \u6536\u8d77\u63a7\u4ef6 \u00b7 \u2190\u2192 \u5feb\u8fdb\u9000 \u00b7 A \u6682\u505c")
                                : TR("\u65b9\u5411\u952e\u9009\u62e9 \u00b7 A \u6267\u884c \u00b7 B \u56de\u5c0f\u7a97");
    text_centered(w / 2, 18, tip, 14, 0xC9CFDA, 0, 0);
    Video* v = cur_video();
    char fit[200];
    if (v) {
        TX(18, y0 + 18, clip_fit(v->name, 19, w - 150, fit, sizeof(fit)), 19, 0xF2F4F8, "lm");
        if (g_vq.n > 0) {
            char rt[160];
            snprintf(rt, sizeof(rt), "%s - %d/%d", decode_label(), g_vq.index + 1, g_vq.n);
            TX(w - 18, y0 + 18, rt, 15, 0xA8B0BE, "rm");
        }
    }
    double ratio = (g_f_dur > 0) ? g_f_pos / g_f_dur : 0.0;
    if (ratio < 0) ratio = 0;
    if (ratio > 1) ratio = 1;
    int py = y0 + 46;
    int on_prog = (g_fs_focus == -1);
    int bx0 = 92, bx1 = w - 92;
    int barh = on_prog ? 8 : 5;
    rr_b(bx0, py, bx1, py + barh, 3, 0x3A414D);
    int px = bx0 + (int)((bx1 - bx0) * ratio);
    int px2 = px < bx0 + 4 ? bx0 + 4 : px;
    rr_b(bx0, py, px2, py + barh, 3, T->accent);
    circle_fill(px, py + 2, on_prog ? 8 : 6, 0xFFFFFF);
    if (on_prog) rr_b_stroke(bx0 - 6, py - 7, bx1 + 6, py + 15, 6, 2, T->accent);
    char tc[24], td[24];
    fmt_time_buf(tc, sizeof(tc), g_f_pos);
    fmt_time_buf(td, sizeof(td), g_f_dur);
    TX(18, py + 3, tc, 15, 0xF2F4F8, "lm");
    TX(w - 18, py + 3, td, 15, 0xA8B0BE, "rm");
    int n = 7;
    double span = (w - 60) / (double)n;
    int cy = y0 + 96;
    for (int i = 0; i < n; i++) {
        int cx = (int)(30 + span * (i + 0.5));
        int focused = (g_fs_focus == i);
        uint32_t col;
        if (focused) { circle_fill(cx, cy, 24, T->accent); col = 0xFFFFFF; }
        else { circle_fill(cx, cy, 24, 0x1C212B); col = 0xC9CFDA; }
        const char* key = FS_CTRL[i];
        const char* icon = key;
        if (!strcmp(key, "play")) icon = g_playing ? "pause" : "play";
        else if (!strcmp(key, "sub")) icon = "subtitle";
        else if (!strcmp(key, "audio")) icon = "audio";
        else if (!strcmp(key, "window")) icon = "fullscreen";
        else if (!strcmp(key, "fav")) {
            int fav = v && lib_is_fav(v->path);
            icon = fav ? "heart" : "heart_outline";
            if (fav) col = focused ? 0xFFFFFF : T->heart;
        }
        icon_aa(cx, cy, icon, col, 11);
    }
}

static void render_fps(int w, int h)
{
    (void)h;
    if (!g_set.show_fps) return;
    char b[24];
    snprintf(b, sizeof(b), "%.0f fps", g_fps);
    TX(w - 16, 60, b, 13, 0xC3CAD6, "rm");
}

static void render_windowed(int w, int h)
{
    int wx, wy, ww, wh, qx, qw, qh, my, mh;
    win_geom(w, h, &wx, &wy, &ww, &wh, &qx, &qw, &qh, &my, &mh);
    rect_b(wx, wy, wx + ww, wy + wh, 0x0B0D12);
    const unsigned char* rgba = NULL;
    int pw = 0, ph = 0;
    int has_frame = player_pip_frame(&rgba, &pw, &ph);
    Video* v = cur_video();
    if (has_frame) {
        gfx_blit_direct(LSX(wx), LSX(wy), pw, ph, rgba);
    } else if (v) {
        const Img* img = thumb_img(v);
        if (img) {
            gfx_img(wx, wy, ww, wh, img, 0, 0);
        } else {
            thumbs_push_front(v);
            icon_aa(wx + ww / 2, wy + wh / 2, "film", tint(T->fg, 0.25), 26);
        }
    }
    uint32_t ocol = (g_focus_area == FA_VIDEO) ? T->accent : tint(T->fg, 0.14);
    int ow = (g_focus_area == FA_VIDEO) ? 3 : 2;
    gfx_rr_stroke(wx, wy, ww + 1, wh + 1, 1, ow, ocol);
    if (!g_playing && g_loaded) {
        int cx = wx + ww / 2, cy = wy + wh / 2;
        gfx_ring(cx, cy, 24, 2, 0xFFFFFF);
        icon_aa(cx, cy, "play", 0xFFFFFF, 11);
    }
    render_video_meta(wx, my, ww, mh);
    render_queue_panel(qx, wy, qw, qh);
    render_nav();
    render_fps(w, h);
}

static void render_player(void)
{
    int w = LW, h = LH;
    if (!cur_video()) {
        render_player_empty(w, h);
        render_nav();
        return;
    }
    render_windowed(w, h);
}

static void ui_overlay(void)
{
    int w = LW, h = LH;
    draw_subtitles(0, 0, w, h, 26);
    render_mini_progress(w, h);
    if (g_seek_osd_on && now_s() < g_seek_osd_until) render_seek_osd(w, h);
    if (!g_playing || ctrl_shown()) render_fs_controls(w, h);
    else overlay_b(-2, -2, w + 2, 5, 0x05070c, 0.45);
    render_fps(w, h);
    if (g_panel) render_panel();
    render_toast();
}

/* ---------------- playback logic ---------------- */
static const char* g_splash_status = "";

static void mark_seek(void)
{
    g_seek_at = now_s();
}

static void save_pos(void)
{
    if (g_cur_path[0] && g_f_dur > 0.0 && g_loaded)
        lib_remember(g_cur_path, g_f_pos, g_f_dur);
}

static void apply_settings_to_player(void)
{
    if (!g_player_open) return;
    player_set_volume(g_set.volume);
    player_set_aspect(g_set.aspect_idx);
    player_set_speed(SPEEDS[g_speed_idx]);
}

static const char* SUB_EXTS[] = {
    ".srt", ".ass", ".ssa", ".sub", ".smi", ".vtt", ".idx", ".usf", NULL
};
static const char* SUB_DIRS[] = {
    "subs", "Subs", "SUBS", "subtitles", "Subtitles", "SUBTITLES", "sub", "Sub",
    "caption", "Caption", NULL
};

static int find_external_sub(const char* vpath, char* out, int cap)
{
    if (!vpath || !*vpath) return 0;
    char base[PATH_LEN];
    snprintf(base, sizeof(base), "%s", vpath);
    char* dot = strrchr(base, '.');
    char* slash = strrchr(base, '/');
    if (dot && (!slash || dot > slash)) *dot = 0;
    for (int i = 0; SUB_EXTS[i]; i++) {
        char cand[PATH_LEN + 16];
        snprintf(cand, sizeof(cand), "%s%s", base, SUB_EXTS[i]);
        if (path_exists(cand)) { snprintf(out, cap, "%s", cand); return 1; }
        for (char* p = cand + strlen(base); *p; p++) *p = (char)toupper((unsigned char)*p);
        if (path_exists(cand)) { snprintf(out, cap, "%s", cand); return 1; }
    }
    char dir[PATH_LEN];
    path_dir(vpath, dir, sizeof(dir));
    char vbase[256];
    path_base(vpath, vbase, sizeof(vbase));
    char vlow[256];
    str_lower_ascii(vbase, vlow, sizeof(vlow));
    for (int i = 0; SUB_DIRS[i]; i++) {
        char dd[PATH_LEN + 32];
        path_join(dd, sizeof(dd), dir, SUB_DIRS[i]);
        DIR* d = opendir(dd);
        if (!d) continue;
        struct dirent* de;
        while ((de = readdir(d)) != NULL) {
            if (de->d_name[0] == '.') continue;
            int ok = 0;
            for (int k = 0; SUB_EXTS[k]; k++)
                if (has_suffix_ic(de->d_name, SUB_EXTS[k])) { ok = 1; break; }
            if (!ok) continue;
            char stem[256];
            path_stem(de->d_name, stem, sizeof(stem));
            char slow[256];
            str_lower_ascii(stem, slow, sizeof(slow));
            if (!slow[0]) continue;
            if (str_icontains(vlow, slow)) {
                path_join(out, cap, dd, de->d_name);
                closedir(d);
                return 1;
            }
        }
        closedir(d);
    }
    return 0;
}

static int load_external_sub(const char* path)
{
    if (!g_player_open) return 0;
    player_set_ext_sub(1);
    player_set_sub(&g_player, -1);
    int n = 0;
    if (subs_load_file(path, g_set.sub_charset_idx, &n) != 0 || n <= 0) {
        player_set_ext_sub(0);
        mlog("external sub load FAIL %s", path);
        return 0;
    }
    snprintf(g_ext_sub_path, PATH_LEN, "%s", path);
    path_base(path, g_ext_sub_name, sizeof(g_ext_sub_name));
    mlog("external sub loaded: %s events=%d", g_ext_sub_name, n);
    return 1;
}

static void setup_subs_after_open(void)
{
    g_ext_sub_path[0] = 0;
    g_ext_sub_name[0] = 0;
    player_set_ext_sub(0);
    player_set_sub(&g_player, -1);
    if (!g_set.sub_visible) return;
    int n = player_sub_count(&g_player);
    for (int i = 0; i < n; i++) {
        if (player_sub_supported(&g_player, i)) {
            player_set_sub(&g_player, i);
            return;
        }
    }
    Video* cv = cur_video();
    char sp[PATH_LEN];
    if (cv && find_external_sub(cv->path, sp, sizeof(sp))) {
        load_external_sub(sp);
    }
}

static void play_current(int play)
{
    Video* cur = cur_video();
    if (!cur) { toast("\u6ca1\u6709\u53ef\u64ad\u653e\u7684\u89c6\u9891"); return; }
    if (!path_exists(cur->path)) {
        toast("\u6587\u4ef6\u5df2\u4e0d\u5b58\u5728");
        mlog("missing file: %s", cur->path);
        return;
    }
    double start = (g_cur_path[0] && !strcmp(g_cur_path, g_resume_path)) ? g_resume_pos : 0.0;
    g_resume_pos = 0.0;
    if (g_player_open) { player_close(&g_player); g_player_open = 0; }
    g_loaded = 0;
    int hw = (g_set.hwdec_idx == 2 || g_force_sw) ? 2 : (g_set.hwdec_idx == 1 ? 1 : 0);
    g_pip_applied = -1;
    sync_pip_mode();
    mlog("play: %s start=%.1f full=%d play=%d hw=%d", cur->path, start, g_fullscreen, play, hw);
    if (player_open(&g_player, cur->path, start, play ? 0 : 1, hw) != 0) {
        toast("\u65e0\u6cd5\u6253\u5f00\u8be5\u6587\u4ef6");
        g_loaded = 0;
        g_playing = 0;
        return;
    }
    g_player_open = 1;
    g_loaded = 1;
    g_loaded_at = now_s();
    g_playing = play;
    g_f_pos = start;
    g_f_dur = player_dur(&g_player);
    g_eof_handled = 0;
    g_last_toggle = 0;
    g_fs_focus = FS_NONE;
    mark_seek();
    apply_settings_to_player();
    setup_subs_after_open();
    sync_pip_mode();
    {
        int want_hidden = !(g_page == PAGE_PLAYER && g_loaded);
        g_hidden_sent = want_hidden;
        player_set_video_hidden(want_hidden);
    }
    g_kick_at = now_s() + KICK_DELAY;
}

static void reopen_current_at(double start, int paused)
{
    if (!cur_video()) return;
    snprintf(g_resume_path, sizeof(g_resume_path), "%s", g_cur_path);
    g_resume_pos = start;
    play_current(paused ? 0 : 1);
}

static void play_video(Video* v, Video** items, int n, int index, int fullscreen)
{
    if (!v) return;
    if (items) vq_set(items, n, index);
    if (g_vq.index < 0) g_vq.index = 0;
    g_queue_sel = g_vq.index;
    set_cur(v->path);
    if (fullscreen) g_focus_area = FA_VIDEO;
    snprintf(g_resume_path, sizeof(g_resume_path), "%s", v->path);
    g_resume_pos = g_set.auto_resume ? lib_resume_of(v->path) : 0.0;
    g_eof_handled = 0;
    g_page = PAGE_PLAYER;
    g_fullscreen = fullscreen ? 1 : 0;
    g_force_sw = 0;
    show_ctrl();
    play_current(1);
}

static void play_queue_index(int idx, int fullscreen)
{
    if (idx < 0 || idx >= g_vq.n) return;
    g_vq.index = idx;
    Video* v = lib_find(g_vq.paths[idx]);
    if (!v) { toast("\u6587\u4ef6\u5df2\u4e0d\u5b58\u5728"); return; }
    play_video(v, NULL, 0, 0, fullscreen);
}

static void toggle_play(void)
{
    double now = now_s();
    if (now - g_last_toggle < TOGGLE_DEBOUNCE) return;
    g_last_toggle = now;
    g_fs_tap_t = 0;
    if (!g_loaded || !g_player_open) { play_current(1); return; }
    if (!g_playing && g_f_dur > 0 && g_f_pos >= g_f_dur - 1.0) {
        mlog("at end -> replay from 0");
        g_eof_handled = 0;
        player_seek(&g_player, 0.0);
        g_f_pos = 0;
        mark_seek();
        player_set_paused(&g_player, 0);
        g_playing = 1;
        show_ctrl();
        return;
    }
    g_playing = !g_playing;
    player_set_paused(&g_player, !g_playing);
    show_ctrl();
    mlog("pause=%d", !g_playing);
}

static void seek_abs(double sec)
{
    if (!g_player_open || !g_loaded) {
        if (cur_video()) { snprintf(g_resume_path, sizeof(g_resume_path), "%s", g_cur_path); g_resume_pos = sec < 0 ? 0 : sec; play_current(1); }
        return;
    }
    player_seek(&g_player, sec);
    g_f_pos = sec;
    mark_seek();
    show_ctrl();
}

static void seek_rel(int delta)
{
    double now = now_s();
    int acc;
    if (g_seek_osd_on && now < g_seek_osd_until && (now - g_seek_osd_t0) < 1.2) acc = g_seek_osd_acc + delta;
    else acc = delta;
    g_seek_from = g_f_pos;
    double target = g_f_pos + delta;
    if (target < 0) target = 0;
    if (g_f_dur > 0 && target > g_f_dur) target = g_f_dur;
    g_seek_osd_on = 1;
    g_seek_osd_acc = acc;
    g_seek_osd_until = now + 1.6;
    g_seek_osd_t0 = now;
    g_seek_osd_target = target;
    mlog("seek %+ds -> %.1f (acc %+d)", delta, target, acc);
    seek_abs(target);
}

static void next_video(int auto_)
{
    if (g_vq.n <= 0) { if (!auto_) toast("\u961f\u5217\u4e3a\u7a7a"); return; }
    int ni = g_vq.index + 1;
    if (ni >= g_vq.n) {
        if (auto_) { mlog("queue end, stop"); g_playing = 0; return; }
        ni = 0;
    }
    g_vq.index = ni;
    Video* v = lib_find(g_vq.paths[ni]);
    if (!v) { toast("\u6587\u4ef6\u5df2\u4e0d\u5b58\u5728"); return; }
    g_queue_sel = ni;
    set_cur(v->path);
    snprintf(g_resume_path, sizeof(g_resume_path), "%s", v->path);
    g_resume_pos = g_set.auto_resume ? lib_resume_of(v->path) : 0.0;
    g_force_sw = 0;
    g_eof_handled = 0;
    play_current(1);
    show_ctrl();
}

static void prev_video(void)
{
    if (g_vq.n <= 0) return;
    int ni = g_vq.index - 1;
    if (ni < 0) ni = g_vq.n - 1;
    g_vq.index = ni;
    Video* v = lib_find(g_vq.paths[ni]);
    if (!v) { toast("\u6587\u4ef6\u5df2\u4e0d\u5b58\u5728"); return; }
    g_queue_sel = ni;
    set_cur(v->path);
    snprintf(g_resume_path, sizeof(g_resume_path), "%s", v->path);
    g_resume_pos = g_set.auto_resume ? lib_resume_of(v->path) : 0.0;
    g_force_sw = 0;
    g_eof_handled = 0;
    play_current(1);
    show_ctrl();
}

static void toggle_fav(void)
{
    if (!g_cur_path[0]) return;
    int on = lib_toggle_fav(g_cur_path);
    toast(on ? "\u5df2\u6536\u85cf" : "\u5df2\u53d6\u6d88\u6536\u85cf");
}

static void on_finished(void)
{
    if (g_eof_handled) return;
    g_eof_handled = 1;
    save_pos();
    if (g_set.auto_next) next_video(1);
    else { g_playing = 0; mlog("played to end (auto_next off)"); }
}

static void enter_fullscreen(void)
{
    if (!cur_video()) {
        toast("\u6ca1\u6709\u53ef\u64ad\u653e\u7684\u89c6\u9891");
        g_page = PAGE_LIBRARY;
        return;
    }
    if (!g_loaded) {
        play_current(1);
        if (!g_loaded) return;
    }
    g_fullscreen = 1;
    g_fs_tap_t = 0;
    g_focus_area = FA_VIDEO;
    if (!g_playing && g_player_open) {
        if (g_f_dur > 0 && g_f_pos >= g_f_dur - 1.0) {
            g_eof_handled = 0;
            player_seek(&g_player, 0.0);
            g_f_pos = 0;
            mark_seek();
        }
        player_set_paused(&g_player, 0);
        g_playing = 1;
    }
    sync_pip_mode();
    mlog("window -> fullscreen");
}

static void toggle_fullscreen(void)
{
    g_fullscreen = !g_fullscreen;
    g_fs_tap_t = 0;
    if (!g_fullscreen) { g_focus_area = FA_VIDEO; g_fs_focus = FS_NONE; show_ctrl(); }
    sync_pip_mode();
    if (g_player_open && !g_playing) {
        player_seek(&g_player, g_f_pos);
        mark_seek();
    }
    mlog("mode -> %s", g_fullscreen ? "fullscreen" : "window");
}

static void pick_sub(int idx)
{
    if (!g_player_open) return;
    if (!player_sub_supported(&g_player, idx)) {
        toast("\u8be5\u5b57\u5e55\u8f68\u662f\u56fe\u7247\u5b57\u5e55,\u6682\u4e0d\u652f\u6301");
        return;
    }
    player_set_ext_sub(0);
    player_set_sub(&g_player, idx);
    g_set.sub_visible = 1;
    settings_save(&g_set);
    toast("\u5df2\u5207\u5230\u5b57\u5e55 %s", player_sub_label(&g_player, idx));
}

static void sub_off(void)
{
    g_set.sub_visible = 0;
    settings_save(&g_set);
    toast("\u5b57\u5e55 \u5173");
}

static void pick_audio(int idx)
{
    if (!g_player_open) return;
    if (idx == player_audio_cur(&g_player)) return;
    switch_audio_track(idx);
}

static void toggle_sub(void)
{
    if (!g_player_open) return;
    Video* cv = cur_video();
    int n = player_sub_count(&g_player);
    int any = 0;
    for (int i = 0; i < n; i++) if (player_sub_supported(&g_player, i)) { any = 1; break; }
    if (!any) {
        if (!g_ext_sub_path[0]) {
            char sp[PATH_LEN];
            if (cv && find_external_sub(cv->path, sp, sizeof(sp))) {
                if (load_external_sub(sp)) {
                    g_set.sub_visible = 1;
                    settings_save(&g_set);
                    toast("\u5b57\u5e55: %s", g_ext_sub_name);
                    show_ctrl();
                    return;
                }
            }
        }
        g_set.sub_visible = !g_set.sub_visible;
        toast(g_set.sub_visible ? "\u5b57\u5e55 \u5f00" : "\u5b57\u5e55 \u5173");
        settings_save(&g_set);
        show_ctrl();
        return;
    }
    if (g_set.sub_visible) {
        int cur = player_sub_cur(&g_player);
        int nxt = -1;
        for (int i = cur + 1; i < n; i++)
            if (player_sub_supported(&g_player, i)) { nxt = i; break; }
        if (nxt < 0) {
            g_set.sub_visible = 0;
            toast("\u5b57\u5e55 \u5173");
        } else {
            player_set_ext_sub(0);
            player_set_sub(&g_player, nxt);
            g_set.sub_visible = 1;
            toast("\u5df2\u5207\u5230\u5b57\u5e55 %s", player_sub_label(&g_player, nxt));
        }
    } else {
        int first = -1;
        for (int i = 0; i < n; i++)
            if (player_sub_supported(&g_player, i)) { first = i; break; }
        if (first >= 0) {
            player_set_ext_sub(0);
            player_set_sub(&g_player, first);
            g_set.sub_visible = 1;
            toast("\u5df2\u5207\u5230\u5b57\u5e55 %s", player_sub_label(&g_player, first));
        }
    }
    settings_save(&g_set);
    show_ctrl();
}

static void switch_audio_track(int idx)
{
    if (!g_player_open) return;
    double pos = player_pos(&g_player);
    int was_playing = !player_is_paused(&g_player);
    mlog("audio track -> %d at %.1f", idx, pos);
    player_set_audio_sel(idx);
    reopen_current_at(pos, !was_playing);
    g_playing = was_playing;
    toast("\u5df2\u5207\u5230\u97f3\u8f68 %s", player_audio_label(&g_player, idx));
    show_ctrl();
}

static void cycle_audio(void)
{
    if (!g_player_open) return;
    int n = player_audio_count(&g_player);
    if (n < 2) { toast("\u5355\u97f3\u8f68"); return; }
    int nxt = (player_audio_cur(&g_player) + 1) % n;
    switch_audio_track(nxt);
}

static char g_pending_ext[PATH_LEN] = { 0 };

static void open_sub_panel(void)
{
    if (!g_player_open) { toast("\u672a\u5728\u64ad\u653e"); return; }
    g_panel_data.n = 0;
    g_panel_data.sel = 0;
    snprintf(g_panel_data.title, sizeof(g_panel_data.title), "%s", TR("\u5b57\u5e55"));
    g_panel_data.hint[0] = 0;
    int n = player_sub_count(&g_player);
    int cur = player_sub_cur(&g_player);
    int ext = player_sub_is_external();
    int have = 0;
    int sel_idx = 0;
    for (int i = 0; i < n && g_panel_data.n < 16; i++) {
        PItem* it = &g_panel_data.items[g_panel_data.n];
        memset(it, 0, sizeof(*it));
        snprintf(it->label, sizeof(it->label), "%s", player_sub_label(&g_player, i));
        int sup = player_sub_supported(&g_player, i);
        if (sup) snprintf(it->sub, sizeof(it->sub), "%s", g_player.subs[i].codec);
        else snprintf(it->sub, sizeof(it->sub), "%s", TR("\u56fe\u7247"));
        it->disabled = !sup;
        it->selected = (sup && g_set.sub_visible && !ext && cur == i);
        it->act = ACT_SUB_PICK;
        it->arg = i;
        if (it->selected) sel_idx = g_panel_data.n;
        g_panel_data.n++;
        have = 1;
    }
    if (ext && g_ext_sub_path[0] && g_panel_data.n < 16) {
        PItem* it = &g_panel_data.items[g_panel_data.n];
        memset(it, 0, sizeof(*it));
        snprintf(it->label, sizeof(it->label), "%s", g_ext_sub_name);
        snprintf(it->sub, sizeof(it->sub), "%s", TR("\u5916\u6302"));
        it->selected = (g_set.sub_visible != 0);
        it->act = ACT_EXT_SUB_PICK;
        it->arg = 0;
        if (it->selected) sel_idx = g_panel_data.n;
        g_panel_data.n++;
        have = 1;
    } else if (!ext && g_panel_data.n < 16) {
        Video* cv = cur_video();
        char sp[PATH_LEN];
        if (cv && find_external_sub(cv->path, sp, sizeof(sp))) {
            snprintf(g_pending_ext, sizeof(g_pending_ext), "%s", sp);
            PItem* it = &g_panel_data.items[g_panel_data.n];
            memset(it, 0, sizeof(*it));
            path_base(sp, it->label, sizeof(it->label));
            snprintf(it->sub, sizeof(it->sub), "%s", TR("\u5916\u6302"));
            it->act = ACT_EXT_SUB_PICK;
            it->arg = 1;
            g_panel_data.n++;
            have = 1;
        }
    }
    if (have) {
        if (g_panel_data.n < 16) {
            PItem* it = &g_panel_data.items[g_panel_data.n];
            memset(it, 0, sizeof(*it));
            snprintf(it->label, sizeof(it->label), "%s", TR("\u5173\u95ed\u5b57\u5e55"));
            it->selected = !g_set.sub_visible;
            it->act = ACT_SUB_OFF;
            if (it->selected) sel_idx = g_panel_data.n;
            g_panel_data.n++;
        }
    } else if (g_panel_data.n < 16) {
        PItem* it = &g_panel_data.items[g_panel_data.n];
        memset(it, 0, sizeof(*it));
        snprintf(it->label, sizeof(it->label), "%s", TR("\u65e0\u5185\u5d4c\u5b57\u5e55"));
        snprintf(it->sub, sizeof(it->sub), "%s", TR("\u540c\u76ee\u5f55\u5916\u6302\u5b57\u5e55\u81ea\u52a8\u52a0\u8f7d"));
        it->disabled = 1;
        g_panel_data.n++;
    }
    g_panel_data.sel = sel_idx;
    g_panel = PANEL_TRACKS;
}

static void open_audio_panel(void)
{
    if (!g_player_open) { toast("\u672a\u5728\u64ad\u653e"); return; }
    g_panel_data.n = 0;
    g_panel_data.sel = 0;
    snprintf(g_panel_data.title, sizeof(g_panel_data.title), "%s", TR("\u97f3\u8f68"));
    g_panel_data.hint[0] = 0;
    int n = player_audio_count(&g_player);
    int cur = player_audio_cur(&g_player);
    int sel_idx = 0;
    if (n >= 2) {
        for (int i = 0; i < n && g_panel_data.n < 16; i++) {
            PItem* it = &g_panel_data.items[g_panel_data.n];
            memset(it, 0, sizeof(*it));
            snprintf(it->label, sizeof(it->label), "%s", player_audio_label(&g_player, i));
            if (i < g_player.natracks) snprintf(it->sub, sizeof(it->sub), "%s", g_player.atracks[i].codec);
            it->selected = (i == cur);
            if (it->selected) sel_idx = g_panel_data.n;
            it->act = ACT_AUDIO_PICK;
            it->arg = i;
            g_panel_data.n++;
        }
    } else if (n == 1) {
        PItem* it = &g_panel_data.items[0];
        memset(it, 0, sizeof(*it));
        snprintf(it->label, sizeof(it->label), "%s", player_audio_label(&g_player, 0));
        if (g_player.natracks > 0) snprintf(it->sub, sizeof(it->sub), "%s", g_player.atracks[0].codec);
        it->selected = 1;
        it->disabled = 1;
        g_panel_data.n = 1;
    } else {
        PItem* it = &g_panel_data.items[0];
        memset(it, 0, sizeof(*it));
        snprintf(it->label, sizeof(it->label), "%s", TR("\u65e0\u97f3\u8f68"));
        it->disabled = 1;
        g_panel_data.n = 1;
    }
    g_panel_data.sel = sel_idx;
    g_panel = PANEL_TRACKS;
}

static void ltrig(int which)
{
    if (!g_set.trig_double) {
        if (which == 0) prev_video(); else next_video(0);
        return;
    }
    double now = now_s();
    const char* name = which == 0 ? "ZL" : "ZR";
    if (now - g_trig_at[which] <= TRIG_DBL_WINDOW) {
        g_trig_at[which] = 0;
        if (which == 0) prev_video(); else next_video(0);
    } else {
        g_trig_at[which] = now;
        toast("\u53cc\u51fb\u624d\u5207\u96c6,\u518d\u6309\u4e00\u6b21 %s \u786e\u8ba4", name);
    }
}

static void exit_request(void)
{
    double now = now_s();
    if (now - g_exit_at < 2.0) {
        g_should_exit = 1;
        mlog("double B -> quit");
        return;
    }
    g_exit_at = now;
    toast("\u518d\u6309\u4e00\u6b21 B \u9000\u51fa");
}

/* ---------------- settings logic ---------------- */
static int* set_field(const char* key)
{
    if (!strcmp(key, "theme_idx")) return &g_set.theme_idx;
    if (!strcmp(key, "lang_idx")) return &g_set.lang_idx;
    if (!strcmp(key, "hints")) return &g_set.hints;
    if (!strcmp(key, "show_fps")) return &g_set.show_fps;
    if (!strcmp(key, "auto_next")) return &g_set.auto_next;
    if (!strcmp(key, "auto_resume")) return &g_set.auto_resume;
    if (!strcmp(key, "trig_double")) return &g_set.trig_double;
    if (!strcmp(key, "sub_visible")) return &g_set.sub_visible;
    if (!strcmp(key, "keep_screen_on")) return &g_set.keep_screen_on;
    if (!strcmp(key, "lid_blanking")) return &g_set.lid_blanking;
    if (!strcmp(key, "hide_progress")) return &g_set.hide_progress;
    if (!strcmp(key, "thumb")) return &g_set.thumb;
    return NULL;
}

static void set_changed(const char* key)
{
    if (!strcmp(key, "theme_idx")) {
        theme_apply(g_set.theme_idx);
        T = theme_cur();
    } else if (!strcmp(key, "lang_idx")) {
        i18n_set_lang(g_set.lang_idx);
    } else if (!strcmp(key, "sub_visible")) {
        /* turning subtitles on with no selected track: pick the first text track */
        if (g_set.sub_visible && g_player_open && !player_sub_is_external() && player_sub_cur(&g_player) < 0) {
            int n = player_sub_count(&g_player);
            for (int i = 0; i < n; i++) {
                if (player_sub_supported(&g_player, i)) { player_set_sub(&g_player, i); break; }
            }
        }
    } else if (!strcmp(key, "speed_idx")) {
        g_speed_idx = g_set.speed_idx;
        if (g_player_open) player_set_speed(SPEEDS[g_speed_idx]);
    } else if (!strcmp(key, "aspect")) {
        if (g_player_open) player_set_aspect(g_set.aspect_idx);
    } else if (!strcmp(key, "hwdec")) {
        if (g_player_open && g_loaded) {
            double pos = player_pos(&g_player);
            int was_playing = !player_is_paused(&g_player);
            g_force_sw = 0;
            reopen_current_at(pos, !was_playing);
            g_playing = was_playing;
        }
        toast("\u89e3\u7801\u65b9\u5f0f: %s", TR(HWDEC_NAMES[g_set.hwdec_idx]));
    } else if (!strcmp(key, "sub_charset_idx")) {
        if (g_player_open && g_ext_sub_path[0]) load_external_sub(g_ext_sub_path);
    } else if (!strcmp(key, "keep_screen_on")) {
        appletSetAutoSleepDisabled(g_set.keep_screen_on ? true : false);
    } else if (!strcmp(key, "scan_idx")) {
        toast("\u91cd\u542f\u540e\u751f\u6548: %s", TR(SCAN_SCOPES[g_set.scan_idx]));
    }
}

static void leave_options(void)
{
    g_set_level = 1;
    g_opt_row = -1;
    g_page_no = g_set_outer_page;
    g_set_sel = g_set_outer_sel;
}

static void opt_pick(int gi, int row_idx, int idx)
{
    int n = 0;
    const SetRow* rows = group_rows(gi, &n);
    if (!rows || row_idx < 0 || row_idx >= n) return;
    const SetRow* r = &rows[row_idx];
    const char* k = r->key;
    if (!strcmp(k, "speed_idx")) {
        g_set.speed_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "theme_idx")) {
        g_set.theme_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "lang_idx")) {
        g_set.lang_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "res")) {
        char b[64];
        toast("\u91cd\u542f\u540e\u751f\u6548: %s", opt_name(r, idx, b, sizeof(b)));
    } else if (!strcmp(k, "hwdec")) {
        g_set.hwdec_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "aspect")) {
        g_set.aspect_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "sub_size")) {
        g_set.sub_size = idx;
        settings_save(&g_set);
    } else if (!strcmp(k, "sub_delay_idx")) {
        g_set.sub_delay_idx = idx;
        settings_save(&g_set);
    } else if (!strcmp(k, "sub_charset_idx")) {
        g_set.sub_charset_idx = idx;
        settings_save(&g_set);
    } else if (!strcmp(k, "scan_idx")) {
        g_set.scan_idx = idx;
        settings_save(&g_set);
        set_changed(k);
    } else if (!strcmp(k, "view_idx")) {
        g_set.view_idx = idx;
        settings_save(&g_set);
    }
}

static void ask_exit_app(void)
{
    g_panel_data.n = 0;
    snprintf(g_panel_data.title, sizeof(g_panel_data.title), "%s", TR("\u9000\u51fa\u7a0b\u5e8f\uff1f"));
    snprintf(g_panel_data.hint, sizeof(g_panel_data.hint), "%s", TR("\u2191\u2193 \u9009\u62e9 \u00b7 A \u786e\u8ba4 \u00b7 B \u53d6\u6d88"));
    PItem* a = &g_panel_data.items[0];
    memset(a, 0, sizeof(*a));
    snprintf(a->label, sizeof(a->label), "%s", TR("\u786e\u8ba4\u9000\u51fa"));
    a->act = ACT_QUIT;
    PItem* b = &g_panel_data.items[1];
    memset(b, 0, sizeof(*b));
    snprintf(b->label, sizeof(b->label), "%s", TR("\u53d6\u6d88"));
    b->act = ACT_NONE;
    g_panel_data.n = 2;
    g_panel_data.sel = 1;
    g_panel = PANEL_TRACKS;
}

static void ask_reset_settings(void)
{
    g_panel_data.n = 0;
    snprintf(g_panel_data.title, sizeof(g_panel_data.title), "%s", TR("\u6062\u590d\u521d\u59cb\u8bbe\u7f6e\uff1f"));
    snprintf(g_panel_data.hint, sizeof(g_panel_data.hint), "%s", TR("\u2191\u2193 \u9009\u62e9 \u00b7 A \u786e\u8ba4 \u00b7 B \u53d6\u6d88"));
    PItem* a = &g_panel_data.items[0];
    memset(a, 0, sizeof(*a));
    snprintf(a->label, sizeof(a->label), "%s", TR("\u786e\u8ba4\u6062\u590d(\u5168\u90e8\u8bbe\u7f6e\u6062\u590d\u9ed8\u8ba4)"));
    a->act = ACT_RESET_SETTINGS;
    PItem* b = &g_panel_data.items[1];
    memset(b, 0, sizeof(*b));
    snprintf(b->label, sizeof(b->label), "%s", TR("\u53d6\u6d88"));
    b->act = ACT_NONE;
    g_panel_data.n = 2;
    g_panel_data.sel = 1;
    g_panel = PANEL_TRACKS;
}

static void reset_settings(void)
{
    int old_hw = g_set.hwdec_idx;
    settings_default(&g_set);
    settings_save(&g_set);
    theme_apply(g_set.theme_idx);
    T = theme_cur();
    i18n_set_lang(g_set.lang_idx);
    g_speed_idx = g_set.speed_idx;
    if (g_player_open) apply_settings_to_player();
    appletSetAutoSleepDisabled(g_set.keep_screen_on ? true : false);
    toast(old_hw != g_set.hwdec_idx ? "\u5df2\u6062\u590d\u521d\u59cb\u8bbe\u7f6e\uff0c\u9000\u51fa\u91cd\u8fdb\u540e\u751f\u6548" : "\u5df2\u6062\u590d\u521d\u59cb\u8bbe\u7f6e");
}

static void do_action(const char* key)
{
    const char* k = key;
    if (k && k[0] == '_' && k[1] == '_') k += 2;
    if (!k) return;
    if (!strcmp(k, "rescan")) {
        lib_clear_for_rescan();
        vq_relink();
        toast("\u6b63\u5728\u626b\u63cf\u2026");
        lib_scan_start(g_set.scan_idx == 1);
    } else if (!strcmp(k, "clear_thumb")) {
        int n = thumbs_clear_cache();
        toast("\u5df2\u6e05\u7a7a\u7f29\u7565\u56fe\u7f13\u5b58(%d \u4e2a\u6587\u4ef6)", n);
        thumbs_kick();
    } else if (!strcmp(k, "about")) {
        g_panel = PANEL_ABOUT;
    } else if (!strcmp(k, "guide")) {
        g_panel = PANEL_GUIDE;
        g_guide_sel = 0;
        g_guide_scroll = 0;
    } else if (!strcmp(k, "reset_settings")) {
        ask_reset_settings();
    } else if (!strcmp(k, "exit_app")) {
        ask_exit_app();
    }
}

static void apply_row(int gi, int row_idx)
{
    int n = 0;
    const SetRow* rows = group_rows(gi, &n);
    if (!rows || row_idx < 0 || row_idx >= n) return;
    const SetRow* r = &rows[row_idx];
    if (r->kind == SK_TOGGLE) {
        int* p = set_field(r->key);
        if (!p) return;
        *p = *p ? 0 : 1;
        settings_save(&g_set);
        set_changed(r->key);
    } else if (r->kind == SK_CYCLE) {
        g_set_outer_page = g_page_no;
        g_set_outer_sel = g_set_sel;
        g_set_level = 2;
        g_opt_row = row_idx;
        int per = page_rows(OPT_ROW_H);
        int cur = opt_current(r);
        if (cur < 0) cur = 0;
        g_page_no = cur / per;
        g_opt_sel = cur % per;
    } else {
        do_action(r->key);
    }
}

static void execute_panel_action(PItem* it)
{
    switch (it->act) {
        case ACT_SUB_PICK: pick_sub(it->arg); break;
        case ACT_SUB_OFF: sub_off(); break;
        case ACT_EXT_SUB_PICK:
            if (it->arg == 0) {
                g_set.sub_visible = 1;
                settings_save(&g_set);
                toast("\u5b57\u5e55: %s", g_ext_sub_name);
            } else if (load_external_sub(g_pending_ext)) {
                g_set.sub_visible = 1;
                settings_save(&g_set);
                toast("\u5b57\u5e55: %s", g_ext_sub_name);
            } else {
                toast("\u65e0\u6cd5\u6253\u5f00\u8be5\u6587\u4ef6");
            }
            break;
        case ACT_AUDIO_PICK: pick_audio(it->arg); break;
        case ACT_QUIT: g_should_exit = 1; mlog("exit: settings confirm"); break;
        case ACT_RESET_SETTINGS: reset_settings(); break;
        default: break;
    }
}

/* ---------------- input handlers ---------------- */
static void switch_page(int dir)
{
    g_page = (g_page + dir + 3) % 3;
    g_nav_sel = g_page;
    g_page_no = 0;
    int per = per_page();
    if (per < 1) per = 1;
    if (g_row_sel >= per) g_row_sel = per - 1;
    if (g_row_sel < 0) g_row_sel = 0;
    show_ctrl();
    if (g_page == PAGE_LIBRARY) thumbs_kick();
    mlog("page -> %d", g_page);
}

static void open_group(int gi)
{
    snprintf(g_cur_group, sizeof(g_cur_group), "%s", lib_group_key(gi));
    g_level = LEVEL_FOLDER;
    g_row_sel = 0;
    g_page_no = 0;
    thumbs_kick();
    mlog("open group %s n=%d", g_cur_group, lib_group_n(gi));
}

static void toggle_view(void)
{
    g_set.view_idx = is_grid() ? 0 : 1;
    settings_save(&g_set);
    int per = per_page();
    if (per < 1) per = 1;
    if (g_row_sel >= per) g_row_sel = per - 1;
    if (g_row_sel < 0) g_row_sel = 0;
    thumbs_kick();
    toast("\u89c6\u9891\u5e93\u89c6\u56fe %s", TR(VIEW_NAMES[g_set.view_idx]));
}

static void move_index(u64 k, int n, int per, int* sel)
{
    if (n <= 0) return;
    int pages = (n + per - 1) / per;
    if (pages < 1) pages = 1;
    int idx = g_page_no * per + *sel;
    if (k & B_UP) idx--;
    else if (k & B_DOWN) idx++;
    if (idx < 0) idx = 0;
    if (idx > n - 1) idx = n - 1;
    g_page_no = idx / per;
    if (g_page_no >= pages) g_page_no = pages - 1;
    if (g_page_no < 0) g_page_no = 0;
    int ns = idx - g_page_no * per;
    *sel = ns;
}

static void move_sel_clamp(int n, int per, int delta)
{
    if (n <= 0) { g_page_no = 0; g_row_sel = 0; return; }
    int pages = (n + per - 1) / per;
    if (pages < 1) pages = 1;
    int idx = g_page_no * per + g_row_sel + delta;
    if (idx < 0) idx = 0;
    if (idx > n - 1) idx = n - 1;
    g_page_no = idx / per;
    if (g_page_no >= pages) g_page_no = pages - 1;
    g_row_sel = idx - g_page_no * per;
}

static void nav_focus_fs(int dir)
{
    int n = 7;
    int cur = g_fs_focus;
    if (cur == FS_NONE) cur = 1;
    if (dir == 0) cur = (cur != -1) ? -1 : 1;
    else if (dir == 1) cur = (cur == -1) ? 1 : cur;
    else if (dir == 2) cur = (cur <= 0) ? -1 : cur - 1;
    else cur = (cur >= n - 1) ? -1 : cur + 1;
    g_fs_focus = cur;
    if (cur == -1) toast("\u8fdb\u5ea6\u6761 \u00b7 \u2190\u2192 \u8df3\u8f6c");
    else toast("%s", TR(FS_LABELS[cur]));
}

static void activate_fs(void)
{
    int cur = g_fs_focus;
    if (cur == FS_NONE) { toggle_play(); return; }
    if (cur == -1) { g_fs_focus = FS_NONE; toggle_play(); return; }
    const char* key = FS_CTRL[cur];
    g_fs_focus = FS_NONE;
    if (!strcmp(key, "play")) { toggle_play(); return; }
    if (!strcmp(key, "prev")) prev_video();
    else if (!strcmp(key, "next")) next_video(0);
    else if (!strcmp(key, "sub")) open_sub_panel();
    else if (!strcmp(key, "audio")) open_audio_panel();
    else if (!strcmp(key, "fav")) toggle_fav();
    else if (!strcmp(key, "window")) {
        g_fullscreen = 0;
        g_focus_area = FA_VIDEO;
        show_ctrl();
        sync_pip_mode();
        if (g_player_open && !g_playing) { player_seek(&g_player, g_f_pos); mark_seek(); }
    }
}

static void nav_focus_win(int dir)
{
    int items = g_vq.n;
    if (g_focus_area == FA_QUEUE) {
        if (dir == 2) g_focus_area = FA_VIDEO;
        else if (dir == 0) {
            if (g_queue_sel <= 0 || items <= 0) g_focus_area = FA_VIDEO;
            else g_queue_sel--;
        } else if (dir == 1 && items > 0) {
            if (g_queue_sel < items - 1) g_queue_sel++;
        }
        return;
    }
    if (g_focus_area == FA_META) {
        if (dir == 0 || dir == 2) g_focus_area = FA_VIDEO;
        else if (dir == 3 && items > 0) {
            g_focus_area = FA_QUEUE;
            g_queue_sel = g_vq.index > 0 ? g_vq.index : 0;
        }
        return;
    }
    if (dir == 3 && items > 0) {
        g_focus_area = FA_QUEUE;
        g_queue_sel = g_vq.index > 0 ? g_vq.index : 0;
    } else if (dir == 1) {
        g_focus_area = FA_META;
    } else if (dir == 0 || dir == 2) {
        toast("\u6309 A \u8fdb\u5168\u5c4f\u540e\u518d\u7528\u65b9\u5411\u952e");
    }
}

static void activate_focus(void)
{
    if (g_fullscreen) { toggle_play(); return; }
    if (g_focus_area == FA_QUEUE && g_vq.n > 0) {
        int idx = g_queue_sel;
        if (idx < 0) idx = 0;
        if (idx > g_vq.n - 1) idx = g_vq.n - 1;
        if (idx == g_vq.index) { toggle_play(); return; }
        mlog("queue focus -> play %s", g_vq.paths[idx]);
        play_queue_index(idx, 0);
        return;
    }
    if (g_focus_area == FA_META) { toggle_fav(); return; }
    enter_fullscreen();
}

static void handle_win_keys(u64 k)
{
    show_ctrl();
    if (k & HidNpadButton_A) { activate_focus(); return; }
    if (k & HidNpadButton_Y) { toggle_play(); return; }
    if (k & (B_UP | B_DOWN | B_LEFT | B_RIGHT)) {
        if (k & B_UP) nav_focus_win(0);
        else if (k & B_DOWN) nav_focus_win(1);
        else if (k & B_LEFT) nav_focus_win(2);
        else nav_focus_win(3);
        return;
    }
    if (k & HidNpadButton_B) {
        if (g_focus_area == FA_QUEUE) { g_focus_area = FA_VIDEO; return; }
        save_pos();
        g_page = PAGE_LIBRARY;
        g_focus = 0;
        mlog("window -> library (audio keeps going)");
        return;
    }
    if (k & HidNpadButton_L) { switch_page(-1); return; }
    if (k & HidNpadButton_R) { switch_page(1); return; }
    if (k & HidNpadButton_ZL) ltrig(0);
    if (k & HidNpadButton_ZR) ltrig(1);
    if (k & HidNpadButton_X) toggle_fav();
    if (k & HidNpadButton_StickL) toggle_sub();
    if (k & HidNpadButton_Plus) cycle_audio();
    if (k & HidNpadButton_Minus) enter_fullscreen();
}

static void handle_fs_keys(u64 k)
{
    int paused = (!g_playing && g_loaded);
    if (k & HidNpadButton_A) {
        if (paused && g_fs_focus != FS_NONE) { activate_fs(); return; }
        toggle_play();
        if (g_playing) g_fs_focus = FS_NONE;
        return;
    }
    if (k & HidNpadButton_Y) {
        if (paused) {
            if (g_fs_focus != FS_NONE) activate_fs();
            else toggle_play();
            return;
        }
        if (ctrl_shown()) g_ctrl_until = 0;
        else show_ctrl();
        return;
    }
    if (k & (B_UP | B_DOWN | B_LEFT | B_RIGHT)) {
        if (paused) {
            g_ff_dir = 0;
            if (k & B_UP) nav_focus_fs(0);
            else if (k & B_DOWN) nav_focus_fs(1);
            else if (k & B_LEFT) nav_focus_fs(2);
            else nav_focus_fs(3);
        } else if (k & B_LEFT) {
            g_ff_dir = -1;
            g_ff_t0 = g_ff_last = now_s();
            seek_rel(-SEEK_STEP);
        } else if (k & B_RIGHT) {
            g_ff_dir = 1;
            g_ff_t0 = g_ff_last = now_s();
            seek_rel(SEEK_STEP);
        }
        /* UP/DOWN have no app-level brightness/volume on Switch (system keys) */
        show_ctrl();
        return;
    }
    if (k & HidNpadButton_B) {
        if (!g_loaded) {
            save_pos();
            g_page = PAGE_LIBRARY;
            g_focus = 0;
            mlog("empty fullscreen -> library");
            return;
        }
        g_fullscreen = 0;
        g_focus_area = FA_VIDEO;
        g_fs_focus = FS_NONE;
        show_ctrl();
        sync_pip_mode();
        if (g_player_open && !g_playing) { player_seek(&g_player, g_f_pos); mark_seek(); }
        mlog("fullscreen -> window");
        return;
    }
    if (k & HidNpadButton_Minus) { toggle_fullscreen(); return; }
    if (k & (HidNpadButton_L | HidNpadButton_R)) { toast("\u5168\u5c4f\u4e2d \u00b7 \u6309 B \u51fa\u5c0f\u7a97"); return; }
    if (k & HidNpadButton_ZL) ltrig(0);
    if (k & HidNpadButton_ZR) ltrig(1);
    if (k & HidNpadButton_X) toggle_fav();
    if (k & HidNpadButton_StickL) toggle_sub();
    if (k & HidNpadButton_Plus) cycle_audio();
}

static void handle_library(u64 k)
{
    if (g_level == LEVEL_ROOT) {
        int n = lib_group_count();
        int per = page_rows(GROUP_ROW_H);
        int pages = (n + per - 1) / per;
        if (pages < 1) pages = 1;
        if (k & (B_UP | B_DOWN)) {
            move_index(k, n, per, &g_row_sel);
        } else if (k & B_LEFT) {
            g_page_no--;
            if (g_page_no < 0) g_page_no = 0;
            g_row_sel = clamp_sel(n, per, g_row_sel);
        } else if (k & B_RIGHT) {
            g_page_no++;
            if (g_page_no > pages - 1) g_page_no = pages - 1;
            g_row_sel = clamp_sel(n, per, g_row_sel);
        } else if (k & HidNpadButton_L) {
            switch_page(-1);
        } else if (k & HidNpadButton_R) {
            switch_page(1);
        } else if (k & HidNpadButton_A) {
            int idx = abs_sel(n, per, g_row_sel);
            if (idx >= 0 && idx < n) {
                g_root_page = g_page_no;
                g_root_sel = g_row_sel;
                open_group(idx);
            }
        } else if (k & HidNpadButton_B) {
            exit_request();
        }
        return;
    }
    int nr = lib_videos_of(g_cur_group, g_rows, ROWS_MAX);
    int grid = is_grid();
    int cols = 1;
    if (grid) { int gap, cw, ch; grid_dims(LW, &cols, &gap, &cw, &ch); }
    int per = per_page();
    int pages = (nr + per - 1) / per;
    if (pages < 1) pages = 1;
    if (k & (B_UP | B_DOWN | B_LEFT | B_RIGHT)) {
        if (grid) {
            int step = 0;
            if (k & B_UP) step = -cols;
            else if (k & B_DOWN) step = cols;
            else if (k & B_LEFT) step = -1;
            else step = 1;
            move_sel_clamp(nr, per, step);
        } else if (k & B_UP) {
            move_sel_clamp(nr, per, -1);
        } else if (k & B_DOWN) {
            move_sel_clamp(nr, per, 1);
        } else if (k & B_LEFT) {
            g_page_no--;
            if (g_page_no < 0) g_page_no = 0;
            g_row_sel = clamp_sel(nr, per, g_row_sel);
        } else {
            g_page_no++;
            if (g_page_no > pages - 1) g_page_no = pages - 1;
            g_row_sel = clamp_sel(nr, per, g_row_sel);
        }
    } else if (k & HidNpadButton_L) {
        switch_page(-1);
    } else if (k & HidNpadButton_R) {
        switch_page(1);
    } else if (k & HidNpadButton_A) {
        int idx = abs_sel(nr, per, g_row_sel);
        if (idx >= 0 && idx < nr) play_video(g_rows[idx], g_rows, nr, idx, 1);
    } else if (k & HidNpadButton_X) {
        int idx = g_page_no * per + g_row_sel;
        if (idx >= 0 && idx < nr) {
            int on = lib_toggle_fav(g_rows[idx]->path);
            toast(on ? "\u5df2\u6536\u85cf" : "\u5df2\u53d6\u6d88\u6536\u85cf");
        }
    } else if (k & HidNpadButton_Y) {
        toggle_view();
    } else if (k & HidNpadButton_B) {
        g_level = LEVEL_ROOT;
        g_page_no = g_root_page;
        g_row_sel = g_root_sel;
        g_focus = 0;
    }
}

static void handle_settings(u64 k)
{
    if (g_set_level == 2) {
        int n = 0;
        const SetRow* rows = group_rows(g_set_tab, &n);
        if (!rows || g_opt_row < 0 || g_opt_row >= n) { leave_options(); return; }
        const SetRow* r = &rows[g_opt_row];
        int cnt = opt_count(r);
        int per = page_rows(OPT_ROW_H);
        int pages = (cnt + per - 1) / per;
        if (pages < 1) pages = 1;
        if (k & (B_UP | B_DOWN)) {
            move_index(k, cnt, per, &g_opt_sel);
        } else if (k & B_LEFT) {
            g_page_no--;
            if (g_page_no < 0) g_page_no = 0;
            g_opt_sel = clamp_sel(cnt, per, g_opt_sel);
        } else if (k & B_RIGHT) {
            g_page_no++;
            if (g_page_no > pages - 1) g_page_no = pages - 1;
            g_opt_sel = clamp_sel(cnt, per, g_opt_sel);
        } else if (k & HidNpadButton_L) {
            switch_page(-1);
        } else if (k & HidNpadButton_R) {
            switch_page(1);
        } else if (k & HidNpadButton_B) {
            leave_options();
        } else if (k & HidNpadButton_A) {
            int idx = abs_sel(cnt, per, g_opt_sel);
            if (idx >= 0 && idx < cnt) {
                opt_pick(g_set_tab, g_opt_row, idx);
                leave_options();
            }
        }
        return;
    }
    if (g_set_level == 0) {
        int per = page_rows(GROUP_ROW_H);
        int pages = (GROUP_N + per - 1) / per;
        if (pages < 1) pages = 1;
        if (k & (B_UP | B_DOWN)) {
            move_index(k, GROUP_N, per, &g_set_sel);
        } else if (k & B_LEFT) {
            g_page_no--;
            if (g_page_no < 0) g_page_no = 0;
            g_set_sel = clamp_sel(GROUP_N, per, g_set_sel);
        } else if (k & B_RIGHT) {
            g_page_no++;
            if (g_page_no > pages - 1) g_page_no = pages - 1;
            g_set_sel = clamp_sel(GROUP_N, per, g_set_sel);
        } else if (k & HidNpadButton_L) {
            switch_page(-1);
        } else if (k & HidNpadButton_R) {
            switch_page(1);
        } else if (k & HidNpadButton_A) {
            int idx = abs_sel(GROUP_N, per, g_set_sel);
            if (idx >= 0 && idx < GROUP_N) {
                if (GROUPS[idx].action) { ask_exit_app(); return; }
                g_set_tab = idx;
                g_set_level = 1;
                g_set_sel = 0;
                g_page_no = 0;
            }
        } else if (k & HidNpadButton_B) {
            g_page = PAGE_PLAYER;
            g_set_level = 0;
            g_focus = 1;
            mlog("settings -> player");
        }
        return;
    }
    int n = 0;
    const SetRow* rows = group_rows(g_set_tab, &n);
    int per = page_rows(SET_ROW_H);
    int pages = (n + per - 1) / per;
    if (pages < 1) pages = 1;
    if (k & (B_UP | B_DOWN)) {
        move_index(k, n, per, &g_set_sel);
    } else if (k & B_LEFT) {
        g_page_no--;
        if (g_page_no < 0) g_page_no = 0;
        g_set_sel = clamp_sel(n, per, g_set_sel);
    } else if (k & B_RIGHT) {
        g_page_no++;
        if (g_page_no > pages - 1) g_page_no = pages - 1;
        g_set_sel = clamp_sel(n, per, g_set_sel);
    } else if (k & HidNpadButton_L) {
        switch_page(-1);
    } else if (k & HidNpadButton_R) {
        switch_page(1);
    } else if (k & HidNpadButton_B) {
        g_set_level = 0;
        g_page_no = 0;
        g_set_sel = g_set_tab;
    } else if (k & HidNpadButton_A) {
        int idx = abs_sel(n, per, g_set_sel);
        if (idx >= 0 && idx < n && rows) apply_row(g_set_tab, idx);
    }
}

static void handle_panel(u64 k)
{
    if (g_panel == PANEL_GUIDE) {
        if (k & B_UP) { if (g_guide_sel > 0) g_guide_sel--; }
        if (k & (B_DOWN | HidNpadButton_A)) { if (g_guide_sel < GUIDE_N - 1) g_guide_sel++; }
        if (k & (HidNpadButton_B | HidNpadButton_Y | HidNpadButton_Plus | HidNpadButton_Minus)) g_panel = PANEL_NONE;
        return;
    }
    if (g_panel == PANEL_ABOUT) {
        if (k & (HidNpadButton_A | HidNpadButton_B | HidNpadButton_Y | HidNpadButton_Plus | HidNpadButton_Minus))
            g_panel = PANEL_NONE;
        return;
    }
    if (k & (HidNpadButton_B | HidNpadButton_Plus)) { g_panel = PANEL_NONE; return; }
    int n = g_panel_data.n;
    int sel = g_panel_data.sel;
    if (k & B_UP) {
        int i = sel - 1;
        while (i >= 0 && (g_panel_data.items[i].header || g_panel_data.items[i].disabled)) i--;
        if (i >= 0) g_panel_data.sel = i;
    } else if (k & B_DOWN) {
        int i = sel + 1;
        while (i < n && (g_panel_data.items[i].header || g_panel_data.items[i].disabled)) i++;
        if (i < n) g_panel_data.sel = i;
    } else if (k & HidNpadButton_A) {
        if (sel >= 0 && sel < n && !g_panel_data.items[sel].header && !g_panel_data.items[sel].disabled) {
            PItem it = g_panel_data.items[sel];
            g_panel = PANEL_NONE;
            execute_panel_action(&it);
        }
    }
}

static void handle_key(u64 k)
{
    if (!k) return;
    g_ui_dirty = 1;
    if (g_screen == SCR_SPLASH) { g_splash_skip = 1; return; }
    if (g_panel) { handle_panel(k); return; }
    if (g_page == PAGE_PLAYER) {
        if (g_fullscreen) handle_fs_keys(k);
        else handle_win_keys(k);
    } else if (g_page == PAGE_LIBRARY) {
        handle_library(k);
    } else {
        handle_settings(k);
    }
}

/* ---------------- touch ---------------- */
#define TOUCH_NATIVE_W 1280
#define TOUCH_NATIVE_H 720
static int g_t_down, g_t_moved, g_t_lx, g_t_ly, g_t_sx, g_t_sy, g_t_acc;

static int in_box(int p, int a, int b) { return p >= a && p <= b; }

static void touch_goto_page(int i)
{
    if (i < 0 || i > 2) return;
    if (g_page == i) return;
    g_page = i;
    g_nav_sel = i;
    g_page_no = 0;
    int per = per_page();
    if (per < 1) per = 1;
    if (g_row_sel >= per) g_row_sel = per - 1;
    if (g_row_sel < 0) g_row_sel = 0;
    if (i == PAGE_SETTINGS) g_set_level = 0;
    if (i == PAGE_LIBRARY) thumbs_kick();
    show_ctrl();
    mlog("touch nav -> %s", PAGE_LABELS[i]);
}

static int touch_row_h(int slx, int sly)
{
    if (g_panel == PANEL_GUIDE) return 60;
    if (g_panel) return 0;
    if (g_page == PAGE_LIBRARY)
        return g_level == LEVEL_ROOT ? (GROUP_ROW_H + SET_GAP)
                                     : (is_grid() ? 0 : VIDEO_ROW_H + 4);
    if (g_page == PAGE_PLAYER && !g_fullscreen) {
        /* dragging inside the right-hand queue panel scrolls the queue */
        int wx, wy, ww, wh, qx, qw, qh, my, mh;
        win_geom(LW, LH, &wx, &wy, &ww, &wh, &qx, &qw, &qh, &my, &mh);
        if (slx >= qx && slx <= qx + qw && sly >= wy && sly <= wy + qh) return 56;
        return 0;
    }
    if (g_page == PAGE_SETTINGS) {
        if (g_set_level == 0) return GROUP_ROW_H + SET_GAP;
        if (g_set_level == 1) return SET_ROW_H + SET_GAP;
        return OPT_ROW_H + SET_GAP;
    }
    return 0;
}

static void touch_scroll(int dir)
{
    if (g_panel == PANEL_GUIDE) {
        g_guide_sel += dir;
        if (g_guide_sel < 0) g_guide_sel = 0;
        if (g_guide_sel >= GUIDE_N) g_guide_sel = GUIDE_N - 1;
        return;
    }
    if (g_panel) return;
    if (g_page == PAGE_LIBRARY) {
        if (g_level == LEVEL_ROOT) {
            int n = lib_group_count();
            int per = page_rows(GROUP_ROW_H);
            if (n <= 0) return;
            int idx = g_page_no * per + g_row_sel + dir;
            if (idx < 0) idx = 0;
            if (idx > n - 1) idx = n - 1;
            g_page_no = idx / per;
            g_row_sel = idx % per;
        } else {
            int nr = lib_videos_of(g_cur_group, g_rows, ROWS_MAX);
            if (nr <= 0) return;
            int per = per_page();
            int idx = g_page_no * per + g_row_sel + dir;
            if (idx < 0) idx = 0;
            if (idx > nr - 1) idx = nr - 1;
            g_page_no = idx / per;
            g_row_sel = idx % per;
        }
        return;
    }
    if (g_page == PAGE_PLAYER && !g_fullscreen) {
        if (g_vq.n <= 0) return;
        if (g_focus_area != FA_QUEUE) {
            g_focus_area = FA_QUEUE;
            g_queue_sel = g_vq.index >= 0 ? g_vq.index : 0;
        }
        g_queue_sel += dir;
        if (g_queue_sel < 0) g_queue_sel = 0;
        if (g_queue_sel > g_vq.n - 1) g_queue_sel = g_vq.n - 1;
        g_ui_dirty = 1;
        return;
    }
    if (g_page == PAGE_SETTINGS) {
        if (g_set_level == 0) {
            int per = page_rows(GROUP_ROW_H);
            int idx = g_page_no * per + g_set_sel + dir;
            if (idx < 0) idx = 0;
            if (idx > GROUP_N - 1) idx = GROUP_N - 1;
            g_page_no = idx / per;
            g_set_sel = idx % per;
        } else if (g_set_level == 1) {
            int n = 0;
            group_rows(g_set_tab, &n);
            if (n <= 0) return;
            int per = page_rows(SET_ROW_H);
            int idx = g_page_no * per + g_set_sel + dir;
            if (idx < 0) idx = 0;
            if (idx > n - 1) idx = n - 1;
            g_page_no = idx / per;
            g_set_sel = idx % per;
        } else {
            int n = 0;
            const SetRow* rows = group_rows(g_set_tab, &n);
            if (!rows || g_opt_row < 0 || g_opt_row >= n) return;
            int cnt = opt_count(&rows[g_opt_row]);
            int per = page_rows(OPT_ROW_H);
            int idx = g_page_no * per + g_opt_sel + dir;
            if (idx < 0) idx = 0;
            if (idx > cnt - 1) idx = cnt - 1;
            g_page_no = idx / per;
            g_opt_sel = idx % per;
        }
    }
}

static void handle_tap(int lx, int ly)
{
    g_ui_dirty = 1;
    if (g_screen == SCR_SPLASH) { g_splash_skip = 1; return; }

    if (g_panel) {
        if (g_panel == PANEL_GUIDE || g_panel == PANEL_ABOUT) { g_panel = PANEL_NONE; return; }
        int n = g_panel_data.n;
        int rowh = 42, head = 46, maxrows = 8;
        int bw = LW - 40;
        if (bw > 460) bw = 460;
        int x0 = (LW - bw) / 2;
        int vis = n < maxrows ? n : maxrows;
        int bh = head + vis * rowh + 30;
        int y0 = (LH - bh) / 2;
        if (!in_box(lx, x0, x0 + bw) || !in_box(ly, y0, y0 + bh)) { g_panel = PANEL_NONE; return; }
        if (ly < y0 + head) return;
        int sel = g_panel_data.sel;
        int start = sel >= maxrows ? sel - maxrows + 1 : 0;
        int k = (ly - (y0 + head)) / rowh;
        if (k >= 0 && k < vis) {
            int i = start + k;
            if (i < n) {
                PItem* it = &g_panel_data.items[i];
                if (!it->header && !it->disabled) {
                    g_panel_data.sel = i;
                    PItem cp = *it;
                    g_panel = PANEL_NONE;
                    execute_panel_action(&cp);
                }
            }
        }
        return;
    }

    /* fullscreen owns the whole screen: its own control layer sits over the
     * bottom 140 logical px (the nav bar is not drawn here) */
    if (g_page == PAGE_PLAYER && g_fullscreen) {
        if (!player_has_frame()) return;
        int w = LW, h = LH;
        double nowt = now_s();
        int controls = ctrl_shown() || !g_playing;
        if (controls) {
            int bh = 140;
            int y0 = h - bh;
            double span = (w - 60) / 7.0;
            int cy = y0 + 96;
            if (ly >= cy - 30 && ly <= cy + 30) {
                int i = (int)((lx - 30) / span);
                if (i >= 0 && i < 7) {
                    double bcx = 30 + span * (i + 0.5);
                    if (fabs((double)lx - bcx) <= 34.0) {
                        g_fs_focus = i;
                        g_fs_tap_t = 0;
                        activate_fs();
                        show_ctrl();
                        return;
                    }
                }
            }
            int py = y0 + 46;
            if (ly >= py - 16 && ly <= py + 20 && lx >= 70 && lx <= w - 70) {
                double ratio = (double)(lx - 92) / (double)(w - 184);
                if (ratio < 0) ratio = 0;
                if (ratio > 1) ratio = 1;
                if (g_f_dur > 0) seek_abs(ratio * g_f_dur);
                g_seek_osd_on = 0;
                g_fs_tap_t = 0;
                return;
            }
        }
        /* empty area: double tap pauses/resumes, single tap shows / hides controls */
        int is_dbl = (g_fs_tap_t > 0 && nowt - g_fs_tap_t < 0.32 &&
                      abs(lx - g_fs_tap_x) < 140 && abs(ly - g_fs_tap_y) < 140);
        if (is_dbl) {
            g_fs_tap_t = 0;
            toggle_play();
            show_ctrl();
            return;
        }
        /* single tap never toggles playback: paused stays paused until a
         * double tap (or the play button / A / Y) */
        if (g_playing) {
            if (!ctrl_shown()) show_ctrl();
            else g_ctrl_until = 0;  /* tap again hides immediately */
        }
        g_fs_tap_t = nowt;
        g_fs_tap_x = lx;
        g_fs_tap_y = ly;
        return;
    }

    int tb0 = hint_off(), tb1 = hint_off() + TOPBAR_H + 2;
    if (ly >= tb0 && ly <= tb1) {
        if (lx <= 46) {
            if (g_page == PAGE_LIBRARY && g_level == LEVEL_FOLDER) {
                g_level = LEVEL_ROOT;
                g_page_no = g_root_page;
                g_row_sel = g_root_sel;
                return;
            }
            if (g_page == PAGE_SETTINGS && g_set_level >= 1) {
                if (g_set_level == 2) leave_options();
                else { g_set_level = 0; g_page_no = 0; g_set_sel = g_set_tab; }
                return;
            }
        }
        return;
    }

    int navtop = LH - NAV_H;
    if (ly >= navtop) {
        int step = LW / 3;
        touch_goto_page(step > 0 ? lx / step : 0);
        return;
    }

    if (g_page == PAGE_LIBRARY) {
        if (g_level == LEVEL_ROOT) {
            int top = chrome_top() + 6 + 4;
            int per = page_rows(GROUP_ROW_H);
            if (ly < top) return;
            int k = (ly - top) / (GROUP_ROW_H + SET_GAP);
            int idx = g_page_no * per + k;
            if (k >= 0 && k < per && idx >= 0 && idx < lib_group_count()) {
                int yy = top + k * (GROUP_ROW_H + SET_GAP);
                if (ly <= yy + GROUP_ROW_H) {
                    g_row_sel = k;
                    g_root_page = g_page_no;
                    g_root_sel = g_row_sel;
                    open_group(idx);
                }
            }
            return;
        }
        int nr = lib_videos_of(g_cur_group, g_rows, ROWS_MAX);
        int per = per_page();
        int top = chrome_top() + 4;
        if (ly < top) return;
        if (is_grid() && g_set.thumb) {
            int cols, gap, cw, ch;
            grid_dims(LW, &cols, &gap, &cw, &ch);
            int cell_h = ch + 26;
            int y = top + 2;
            int lo = g_page_no * per;
            int hi = lo + per;
            if (hi > nr) hi = nr;
            int k = 0;
            for (int i = lo; i < hi; i++, k++) {
                int col = k % cols;
                if (col == 0 && k > 0) y += cell_h + gap;
                int x = gap + col * (cw + gap);
                if (lx >= x && lx <= x + cw && ly >= y && ly <= y + cell_h) {
                    g_row_sel = k;
                    play_video(g_rows[i], g_rows, nr, i, 1);
                    return;
                }
            }
        } else {
            int k = (ly - top) / (VIDEO_ROW_H + 4);
            int i = g_page_no * per + k;
            if (k >= 0 && k < per && i < nr) {
                int yy = top + k * (VIDEO_ROW_H + 4);
                if (ly <= yy + VIDEO_ROW_H) {
                    g_row_sel = k;
                    play_video(g_rows[i], g_rows, nr, i, 1);
                }
            }
        }
        return;
    }

    if (g_page == PAGE_PLAYER && !g_fullscreen) {
        int wx, wy, ww, wh, qx, qw, qh, my, mh;
        win_geom(LW, LH, &wx, &wy, &ww, &wh, &qx, &qw, &qh, &my, &mh);
        if (lx >= wx && lx <= wx + ww && ly >= wy && ly <= wy + wh) {
            g_focus_area = FA_VIDEO;
            enter_fullscreen();
            return;
        }
        if (lx >= wx && lx <= wx + ww && ly >= my && ly <= my + mh) {
            g_focus_area = FA_META;
            toggle_fav();
            return;
        }
        if (lx >= qx && lx <= qx + qw && ly >= wy && ly <= wy + qh) {
            int row_h = 56;
            int rows = (qh - 30) / row_h;
            if (rows < 1) rows = 1;
            int cur = g_vq.index < 0 ? 0 : g_vq.index;
            int top_i = cur - rows / 2;
            int max_top = g_vq.n - rows;
            if (max_top < 0) max_top = 0;
            if (top_i > max_top) top_i = max_top;
            if (top_i < 0) top_i = 0;
            int yy = wy + 28;
            if (ly >= yy) {
                int k = (ly - yy) / row_h;
                if (k >= 0 && k < rows) {
                    int idx = top_i + k;
                    if (idx >= 0 && idx < g_vq.n) {
                        g_focus_area = FA_QUEUE;
                        g_queue_sel = idx;
                        if (idx == g_vq.index) toggle_play();
                        else play_queue_index(idx, 0);
                    }
                }
            }
            return;
        }
        return;
    }

    if (g_page == PAGE_SETTINGS) {
        if (g_set_level == 0) {
            int top = chrome_top() + 6 + 4;
            int per = page_rows(GROUP_ROW_H);
            if (ly < top) return;
            int k = (ly - top) / (GROUP_ROW_H + SET_GAP);
            int idx = g_page_no * per + k;
            if (k >= 0 && k < per && idx >= 0 && idx < GROUP_N) {
                int yy = top + k * (GROUP_ROW_H + SET_GAP);
                if (ly <= yy + GROUP_ROW_H) {
                    g_set_sel = k;
                    if (GROUPS[idx].action) ask_exit_app();
                    else { g_set_tab = idx; g_set_level = 1; g_set_sel = 0; g_page_no = 0; }
                }
            }
            return;
        }
        if (g_set_level == 1) {
            int top = chrome_top() + 6 + 2;
            int per = page_rows(SET_ROW_H);
            int n = 0;
            group_rows(g_set_tab, &n);
            if (ly < top) return;
            int k = (ly - top) / (SET_ROW_H + SET_GAP);
            int idx = g_page_no * per + k;
            if (k >= 0 && k < per && idx >= 0 && idx < n) {
                int yy = top + k * (SET_ROW_H + SET_GAP);
                if (ly <= yy + SET_ROW_H) { g_set_sel = k; apply_row(g_set_tab, idx); }
            }
            return;
        }
        int top = chrome_top() + 6 + 2;
        int per = page_rows(OPT_ROW_H);
        int n = 0;
        const SetRow* rows = group_rows(g_set_tab, &n);
        if (!rows || g_opt_row < 0 || g_opt_row >= n) return;
        int cnt = opt_count(&rows[g_opt_row]);
        if (ly < top) return;
        int k = (ly - top) / (OPT_ROW_H + SET_GAP);
        int idx = g_page_no * per + k;
        if (k >= 0 && k < per && idx >= 0 && idx < cnt) {
            int yy = top + k * (OPT_ROW_H + SET_GAP);
            if (ly <= yy + OPT_ROW_H) {
                g_opt_sel = k;
                opt_pick(g_set_tab, g_opt_row, idx);
                leave_options();
            }
        }
        return;
    }
}

static void poll_touch(void)
{
    HidTouchScreenState st;
    int active = 0, ax = 0, ay = 0;
    if (hidGetTouchScreenStates(&st, 1) > 0 && st.count > 0) {
        HidTouchState* t = &st.touches[0];
        if (!(t->attributes & HidTouchAttribute_End)) { active = 1; ax = (int)t->x; ay = (int)t->y; }
    }
    if (active && !g_t_down) {
        g_t_down = 1; g_t_moved = 0; g_t_acc = 0;
        g_t_sx = ax; g_t_sy = ay; g_t_lx = ax; g_t_ly = ay;
    } else if (active && g_t_down) {
        int dy = ay - g_t_ly;
        g_t_lx = ax; g_t_ly = ay;
        if (!g_t_moved && (abs(ax - g_t_sx) + abs(ay - g_t_sy) > 24)) g_t_moved = 1;
        if (g_t_moved) {
            int slx = g_t_sx * LW / TOUCH_NATIVE_W;
            int sly = g_t_sy * LH / TOUCH_NATIVE_H;
            int step = touch_row_h(slx, sly);
            if (step > 0) {
                int step_raw = step * TOUCH_NATIVE_H / LH;
                if (step_raw < 1) step_raw = 1;
                g_t_acc += dy;
                while (g_t_acc >= step_raw) { touch_scroll(-1); g_t_acc -= step_raw; }
                while (g_t_acc <= -step_raw) { touch_scroll(1); g_t_acc += step_raw; }
            }
        }
    } else if (!active && g_t_down) {
        g_t_down = 0;
        if (!g_t_moved) {
            int lx = g_t_lx * LW / TOUCH_NATIVE_W;
            int ly = g_t_ly * LH / TOUCH_NATIVE_H;
            mlog("touch raw=(%d,%d) -> tap=(%d,%d) page=%d lvl=%d panel=%d", g_t_lx, g_t_ly, lx, ly, g_page, g_level, g_panel);
            handle_tap(lx, ly);
        }
    }
}

/* ---------------- tick ---------------- */
static void tick(double dt, double now)
{
    (void)dt;
    g_fps_n++;
    if (now - g_fps_t >= 2.0) {
        g_fps = g_fps_n / (now - g_fps_t);
        g_fps_n = 0;
        g_fps_t = now;
    }

    if (lib_scan_pending()) {
        lib_scan_apply();
        vq_relink();
        thumbs_kick();
        if (g_page == PAGE_LIBRARY && g_level == LEVEL_FOLDER) {
            if (!strcmp(g_cur_group, GKEY_ALL) || !strcmp(g_cur_group, GKEY_FAV) || !strcmp(g_cur_group, GKEY_RECENT)) {
                /* fixed groups stay valid */
            } else {
                int ok = 0;
                for (int i = 0; i < lib_group_count(); i++)
                    if (!strcmp(lib_group_key(i), g_cur_group)) { ok = 1; break; }
                if (!ok) { g_level = LEVEL_ROOT; g_page_no = 0; g_row_sel = 0; }
            }
        }
        if (g_loaded && g_page == PAGE_PLAYER) {
            /* library changed under the queue; keep current path if present */
        }
    }

    if (g_ff_dir) {
        int want = g_ff_dir < 0 ? B_LEFT : B_RIGHT;
        if (!(g_held & want) || !(g_page == PAGE_PLAYER && g_playing && g_loaded)) {
            g_ff_dir = 0;
        } else {
            double elapsed = now - g_ff_t0;
            if (elapsed >= FF_DELAY) {
                int step = (int)(SEEK_STEP * (1.0 + (elapsed - FF_DELAY) * FF_RATE));
                if (step > FF_MAX_STEP) step = FF_MAX_STEP;
                double interval = FF_INTERVAL0 - (elapsed - FF_DELAY) * 0.05;
                if (interval < FF_INTERVAL_MIN) interval = FF_INTERVAL_MIN;
                if (now - g_ff_last >= interval) {
                    g_ff_last = now;
                    seek_rel(g_ff_dir < 0 ? -step : step);
                }
            }
        }
    }

    /* audio-only mode while the video is not on screen (library/settings):
     * demux drops video packets so audio keeps playing without stalling UI */
    {
        int want_hidden = !(g_page == PAGE_PLAYER && g_loaded);
        if (g_player_open && g_loaded) {
            if (want_hidden != g_hidden_sent) {
                g_hidden_sent = want_hidden;
                player_set_video_hidden(want_hidden);
                if (!want_hidden) {
                    double t = player_audio_pos(&g_player);
                    player_seek(&g_player, t);
                    mark_seek();
                }
            }
        } else if (g_hidden_sent) {
            g_hidden_sent = 0;
            player_set_video_hidden(0);
        }
    }

    if (g_player_open && g_loaded) {
        int rc = player_step(&g_player);
        if (rc == 1) {
            if (!g_eof_handled) on_finished();
        } else if (rc == 2) {
            double pos = player_pos(&g_player);
            int was_playing = !player_is_paused(&g_player);
            mlog("hwdec fallback -> reopen software at %.1f", pos);
            g_force_sw = 1;
            if (g_player_open) { player_close(&g_player); g_player_open = 0; g_loaded = 0; }
            reopen_current_at(pos, !was_playing);
        }
        if (g_page == PAGE_PLAYER && g_loaded) {
            double p = player_pos(&g_player);
            if (p > 0.0) g_f_pos = p;
            double d = player_dur(&g_player);
            if (d > 0.0) g_f_dur = d;
        }
    }

    if (g_loaded && now - g_state_save_t > 10.0) {
        g_state_save_t = now;
        state_save(g_cur_path, g_f_pos, g_f_dur, &g_vq);
    }

    if (now - g_hb_t > 20.0) {
        g_hb_t = now;
        mlog("HB page=%d full=%d playing=%d paused=%d pos=%.1f dur=%.1f lib=%d q=%d/%d hw=%d",
             g_page, g_fullscreen, g_playing, g_player_open ? player_is_paused(&g_player) : -1,
             g_f_pos, g_f_dur, lib_count(), g_vq.index + 1, g_vq.n, player_hw_active(&g_player));
    }

    thumbs_set_pause(g_page == PAGE_PLAYER && g_playing && g_loaded);
}

/* ---------------- frame ---------------- */
static int toast_showing(void)
{
    return g_toast[0] && now_s() < g_toast_until;
}

static uint64_t ui_sig_calc(void)
{
    uint64_t h = 1469598103934665603ULL;
#define MIXV(v) do { h ^= (uint64_t)(v); h *= 1099511628211ULL; } while (0)
    MIXV(g_page); MIXV(g_level); MIXV(g_page_no); MIXV(g_row_sel);
    MIXV(g_set_level); MIXV(g_set_tab); MIXV(g_set_sel); MIXV(g_opt_sel); MIXV(g_opt_row);
    MIXV(g_panel); MIXV(g_guide_sel); MIXV(g_panel_data.sel); MIXV(g_panel_data.n);
    MIXV(g_playing); MIXV(g_loaded); MIXV(g_fullscreen); MIXV(g_focus_area);
    MIXV(g_queue_sel); MIXV(g_fs_focus);
    MIXV(g_vq.index); MIXV(g_vq.n);
    MIXV(g_set.theme_idx); MIXV(g_set.lang_idx); MIXV(g_set.view_idx); MIXV(g_set.thumb);
    MIXV(g_set.hints); MIXV(g_set.show_fps); MIXV(g_set.sub_visible); MIXV(g_set.hide_progress);
    MIXV(g_set.trig_double); MIXV(g_set.volume); MIXV(g_set.aspect_idx); MIXV(g_set.hwdec_idx);
    MIXV(g_set.sub_size); MIXV(g_set.sub_delay_idx); MIXV(g_set.sub_charset_idx);
    MIXV(g_set.auto_next); MIXV(g_set.auto_resume); MIXV(g_set.scan_idx);
    MIXV(g_set.keep_screen_on); MIXV(g_set.lid_blanking); MIXV(g_set.speed_idx);
    MIXV(g_speed_idx);
    MIXV(lib_count()); MIXV(lib_group_count()); MIXV(thumbs_pending());
    MIXV((int)(g_f_pos / 2.0)); MIXV((int)g_f_dur); MIXV((int)g_fps);
    MIXV(fnv64(g_cur_path)); MIXV(fnv64(g_toast)); MIXV(toast_showing());
    MIXV(lib_scanning()); MIXV(lib_scan_pending());
    MIXV(g_panel_data.title[0] ? fnv64(g_panel_data.title) : 0);
    MIXV(g_ext_sub_path[0] ? fnv64(g_ext_sub_path) : 0);
    MIXV((int)(time(NULL) / 60));
#undef MIXV
    return h;
}

static void render_frame(void)
{
    if (g_screen == SCR_SPLASH) {
        gfx_begin();
        gfx_clear(T->bg);
        render_splash(g_splash_status);
        render_toast();
        gfx_present();
        return;
    }
    if (g_page == PAGE_PLAYER && g_fullscreen && g_loaded) {
        if (player_has_frame()) {
            if (player_is_paused(&g_player)) player_repaint();
        } else {
            gfx_begin();
            gfx_clear(0x000000);
            ui_overlay();
            gfx_present();
        }
        return;
    }
    int live = (g_page == PAGE_PLAYER && !g_fullscreen && g_loaded);
    uint64_t sig = ui_sig_calc();
    if (sig != g_ui_sig) g_ui_dirty = 1;
    unsigned pipseq = live ? player_pip_seq() : 0;
    int need = g_ui_dirty || (live && pipseq != g_pip_seen);
    if (!need) return;

    gfx_begin();
    if (g_ui_dirty) {
        if (!g_ui_cache) g_ui_cache = (uint32_t*)malloc((size_t)GFX_W * GFX_H * 4);
        gfx_clear(T->bg);
        if (g_page == PAGE_LIBRARY) {
            render_library();
            render_nav();
        } else if (g_page == PAGE_PLAYER) {
            render_player();
        } else {
            render_settings();
            render_nav();
        }
        if (g_panel) render_panel();
        render_toast();
        if (g_ui_cache) {
            uint32_t stride = 0;
            uint32_t* buf = gfx_getbuf(&stride);
            for (int y = 0; y < GFX_H; y++)
                memcpy(g_ui_cache + (size_t)y * GFX_W, buf + (size_t)y * stride, (size_t)GFX_W * 4);
        }
        g_ui_sig = sig;
        g_ui_dirty = 0;
    } else if (g_ui_cache) {
        uint32_t stride = 0;
        uint32_t* buf = gfx_getbuf(&stride);
        for (int y = 0; y < GFX_H; y++)
            memcpy(buf + (size_t)y * stride, g_ui_cache + (size_t)y * GFX_W, (size_t)GFX_W * 4);
    }
    if (live) {
        int wx, wy, ww, wh, qx, qw, qh, my, mh;
        win_geom(LW, LH, &wx, &wy, &ww, &wh, &qx, &qw, &qh, &my, &mh);
        const unsigned char* rgba = NULL;
        int pw = 0, ph = 0;
        if (player_pip_frame(&rgba, &pw, &ph)) {
            gfx_blit_direct(LSX(wx), LSX(wy), pw, ph, rgba);
            draw_subtitles(wx, wy, ww, wh, wh * 26 / LH < 12 ? 12 : wh * 26 / LH);
        }
        g_pip_seen = pipseq;
    }
    gfx_present();
}

/* ---------------- debug channel (dev builds) ---------------- */
#if MUMU_DEBUG_CMD
static u64 g_dbg_keys = 0;

static void dbg_key(const char* name)
{
    u64 b = 0;
    if (!strcasecmp(name, "A")) b = HidNpadButton_A;
    else if (!strcasecmp(name, "B")) b = HidNpadButton_B;
    else if (!strcasecmp(name, "X")) b = HidNpadButton_X;
    else if (!strcasecmp(name, "Y")) b = HidNpadButton_Y;
    else if (!strcasecmp(name, "L")) b = HidNpadButton_L;
    else if (!strcasecmp(name, "R")) b = HidNpadButton_R;
    else if (!strcasecmp(name, "ZL")) b = HidNpadButton_ZL;
    else if (!strcasecmp(name, "ZR")) b = HidNpadButton_ZR;
    else if (!strcasecmp(name, "UP")) b = B_UP;
    else if (!strcasecmp(name, "DOWN")) b = B_DOWN;
    else if (!strcasecmp(name, "LEFT")) b = B_LEFT;
    else if (!strcasecmp(name, "RIGHT")) b = B_RIGHT;
    else if (!strcasecmp(name, "PLUS") || !strcasecmp(name, "+")) b = HidNpadButton_Plus;
    else if (!strcasecmp(name, "MINUS") || !strcasecmp(name, "-")) b = HidNpadButton_Minus;
    else if (!strcasecmp(name, "L3")) b = HidNpadButton_StickL;
    else if (!strcasecmp(name, "R3")) b = HidNpadButton_StickR;
    if (b) g_dbg_keys |= b;
    else mlog("dbg: unknown key '%s'", name);
}

static void dbg_dump(void)
{
    mlog("DUMP scr=%d page=%d level=%d full=%d loaded=%d playing=%d pos=%.1f dur=%.1f lib=%d groups=%d",
         g_screen, g_page, g_level, g_fullscreen, g_loaded, g_playing, g_f_pos, g_f_dur,
         lib_count(), lib_group_count());
    mlog("DUMP set lvl=%d tab=%d sel=%d/%d/%d optrow=%d pageno=%d focus_area=%d fs_focus=%d",
         g_set_level, g_set_tab, g_set_sel, g_opt_sel, g_row_sel, g_opt_row, g_page_no,
         g_focus_area, g_fs_focus);
    mlog("DUMP vq=%d/%d cur=%s panel=%d playing=%d hw=%d/%d speed=%.2f aspect=%d vol=%d",
         g_vq.index + 1, g_vq.n, g_cur_path, g_panel, g_playing,
         g_player_open ? g_player.hwdec : -1, g_player_open ? g_player.hw_ok : -1,
         SPEEDS[g_speed_idx], g_set.aspect_idx, g_set.volume);
    if (g_player_open)
        mlog("DUMP tracks audio=%d/%d sub=%d/%d ext=%d events=%d",
             player_audio_cur(&g_player) + 1, player_audio_count(&g_player),
             player_sub_cur(&g_player), player_sub_count(&g_player),
             player_sub_is_external(), subs_count());
}

static void dbg_logfile(const char* arg)
{
    int lines = arg && *arg ? atoi(arg) : 60;
    if (lines < 1) lines = 1;
    if (lines > 200) lines = 200;
    FILE* fp = log_get_fp();
    if (!fp) { mlog("LOGFILE: no log file"); return; }
    static char ring[200][200];
    int w = 0, total = 0;
    fflush(fp);
    fseek(fp, 0, SEEK_SET);
    while (fgets(ring[w], sizeof(ring[0]), fp)) { w = (w + 1) % 200; total++; }
    log_reopen();
    int n = total < lines ? total : lines;
    int start = (w - n + 200) % 200;
    for (int i = 0; i < n; i++) {
        char* ln = ring[(start + i) % 200];
        size_t l = strlen(ln);
        while (l && (ln[l - 1] == '\n' || ln[l - 1] == '\r')) ln[--l] = 0;
        mlog("LOG| %s", ln);
    }
}

static void dbg_ls(const char* path)
{
    DIR* d = opendir(path);
    if (!d) { mlog("LS %s: opendir FAIL errno=%d", path, errno); return; }
    struct dirent* de;
    int n = 0;
    while ((de = readdir(d)) != NULL && n < 80) {
        char child[PATH_LEN];
        path_join(child, sizeof(child), path, de->d_name);
        struct stat st;
        int sr = stat(child, &st);
        mlog("LS [%s] d_type=%d stat=%d dir=%d size=%ld", de->d_name, (int)de->d_type, sr,
             sr == 0 ? (S_ISDIR(st.st_mode) ? 1 : 0) : -1, sr == 0 ? (long)st.st_size : 0);
        n++;
    }
    closedir(d);
    mlog("LS %s: %d entries shown", path, n);
}

static void run_cmds(void)
{
    char cmd[CMD_LINE_MAX];
    while (cmd_poll(cmd, sizeof(cmd))) {
        if (!strncasecmp(cmd, "KEY ", 4)) dbg_key(cmd + 4);
        else if (!strncasecmp(cmd, "TAP ", 4)) {
            int x = 0, y = 0;
            if (sscanf(cmd + 4, "%d %d", &x, &y) == 2) { mlog("dbg TAP %d,%d", x, y); handle_tap(x, y); }
        } else if (!strcasecmp(cmd, "DUMP")) dbg_dump();
        else if (!strncasecmp(cmd, "LOGFILE", 7) || !strncasecmp(cmd, "LOG ", 4)) {
            const char* arg = strchr(cmd, ' ');
            dbg_logfile(arg ? arg + 1 : "");
        } else if (!strncasecmp(cmd, "LS ", 3)) dbg_ls(cmd + 3);
        else if (!strcasecmp(cmd, "SCAN")) {
            lib_clear_for_rescan();
            vq_relink();
            lib_scan_start(g_set.scan_idx == 1);
        } else if (!strncasecmp(cmd, "PLAY", 4)) {
            const char* arg = cmd + 4;
            while (*arg == ' ') arg++;
            if (*arg) {
                Video* v = lib_find(arg);
                if (v) play_video(v, NULL, 0, 0, 0);
                else mlog("PLAY: not in lib: %s", arg);
            } else if (cur_video()) play_current(1);
        } else if (!strncasecmp(cmd, "SEEK ", 5)) seek_abs(atof(cmd + 5));
        else mlog("dbg: unknown cmd '%s'", cmd);
    }
}
#endif

/* ================= main ================= */
int main(void)
{
    padConfigureInput(1, HidNpadStyleSet_NpadStandard);
    padInitializeDefault(&g_pad);
    hidInitializeTouchScreen();
    if (gfx_init() != 0) {
        consoleInit(NULL);
        printf("gfx init failed\nPress + to exit\n");
        while (appletMainLoop()) {
            padUpdate(&g_pad);
            if (padGetButtonsDown(&g_pad) & HidNpadButton_Plus) break;
            consoleUpdate(NULL);
        }
        consoleExit(NULL);
        return 1;
    }
    theme_init();
    assets_init();
    settings_load(&g_set);
    g_speed_idx = g_set.speed_idx;
    i18n_set_lang(g_set.lang_idx);
    theme_apply(g_set.theme_idx);
    T = theme_cur();
    g_boot_t = now_s();
    g_fps_t = g_boot_t;
    g_hb_t = g_boot_t;
    g_state_save_t = g_boot_t;
    g_battery_t = -100.0;
    g_net_t = -100.0;

    g_splash_status = "\u521d\u59cb\u5316\u7f51\u7edc\u2026";
    gfx_begin();
    render_splash(g_splash_status);
    gfx_present();

    net_init();
    log_init();
    mlog("MuMuVideo Switch v%s start", MUMU_VERSION);
    int lrc = log_net_start(28500);
    mlog("log_net_start rc=%d", lrc);
    mlog("assets: logo %dx%d", as_logo()->w, as_logo()->h);

    audio_start();
    player_set_volume(g_set.volume);
    player_set_overlay(ui_overlay);
    thumbs_init();
    lib_init();

    g_splash_status = "\u626b\u63cf\u89c6\u9891\u4e2d\u2026";
    gfx_begin();
    gfx_clear(T->bg);
    render_splash(g_splash_status);
    gfx_present();
    lib_scan_start(g_set.scan_idx == 1);
    while (lib_scanning()) {
        usleep(30000);
        padUpdate(&g_pad);
        gfx_begin();
        gfx_clear(T->bg);
        render_splash(g_splash_status);
        gfx_present();
    }
    lib_scan_apply();

    char sp[PATH_LEN];
    double spos = 0, sdur = 0;
    sp[0] = 0;
    state_load(sp, &spos, &sdur, &g_vq);
    vq_relink();
    if (g_vq.n > 0) set_cur(g_vq.paths[g_vq.index]);
    else if (sp[0] && lib_find(sp)) set_cur(sp);
    lib_save_db();
    thumbs_kick();

    {
        double end = g_boot_t + 1.2;
        while (now_s() < end && !g_splash_skip) {
            usleep(40000);
            padUpdate(&g_pad);
            if (padGetButtonsDown(&g_pad)) g_splash_skip = 1;
            gfx_begin();
            gfx_clear(T->bg);
            render_splash("");
            gfx_present();
        }
    }

    g_screen = SCR_NORMAL;
    g_page = PAGE_PLAYER;
    g_focus = 0;
    g_nav_sel = PAGE_PLAYER;
    mlog("lib ready: %d videos, %d groups", lib_count(), lib_group_count());

    /* startup: load the last video in the windowed box, paused (H700 behavior) */
    {
        Video* v = cur_video();
        if (v) {
            snprintf(g_resume_path, sizeof(g_resume_path), "%s", v->path);
            g_resume_pos = g_set.auto_resume ? lib_resume_of(v->path) : 0.0;
            g_f_pos = g_resume_pos;
            g_f_dur = v->dur;
            g_fullscreen = 0;
            g_page = PAGE_PLAYER;
            play_current(0);
            mlog("startup restore: %s @ %.1fs (window, paused)", v->name, g_resume_pos);
        } else {
            g_cur_path[0] = 0;
            mlog("enter UI: no video restored");
        }
    }

    double last = now_s();
    double combo_t0 = 0;
    int first_iter = 1;
    while (!g_should_exit) {
        if (first_iter) { first_iter = 0; appletSetAutoSleepDisabled(g_set.keep_screen_on ? true : false); }
        if (!appletMainLoop()) { mlog("exit: appletMainLoop false (HOME/system)"); break; }
        double t0 = now_s();
        double dt = t0 - last;
        last = t0;
        padUpdate(&g_pad);
        u64 k = padGetButtonsDown(&g_pad);
        g_held = padGetButtons(&g_pad);
#if MUMU_DEBUG_CMD
        run_cmds();
        k |= g_dbg_keys;
        g_dbg_keys = 0;
#endif
        if ((g_held & (HidNpadButton_ZL | HidNpadButton_ZR)) == (HidNpadButton_ZL | HidNpadButton_ZR)) {
            if (!combo_t0) combo_t0 = t0;
            else if (t0 - combo_t0 > 1.0) { g_should_exit = 1; mlog("quit combo"); }
        } else combo_t0 = 0;
        poll_touch();
        if (k) mlog("input keys=0x%llx page=%d", (unsigned long long)k, g_page);
        handle_key(k);
        tick(dt, t0);
        render_frame();
        double endt = now_s() + ((g_player_open && g_loaded && g_playing) ? ((g_page == PAGE_PLAYER) ? 0.0 : 0.010) : 0.03);
        while (now_s() < endt) {
            usleep(5000);
            poll_touch();
        }
    }

    mlog("exit: loop left (key=%d)", g_should_exit);
    state_save(g_cur_path, g_f_pos, g_f_dur, &g_vq);
    save_pos();
    lib_save_db();
    settings_save(&g_set);
    mlog("exit: state saved");
    if (g_player_open) { player_close(&g_player); g_player_open = 0; }
    mlog("exit: player closed");
    thumbs_stop();
    mlog("exit: thumbs joined");
    audio_exit();
    mlog("exit: audio closed");
    log_net_stop();
    net_exit();
    gfx_exit();
    mlog("exit: done");
    return 0;
}

