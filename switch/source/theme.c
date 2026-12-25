// MuMuVideo Switch - theme palette implementation (ported from h700/ui/theme.py)
#include "theme.h"
#include "i18n.h"
#include <string.h>

typedef struct {
    const char* id; const char* name; const char* name_en;
    uint32_t bg, panel, panel_d, fg, text_sub;
    uint32_t accent, highlight, heart, bar_bg, button;
} Raw;

static const Raw RAW[] = {
    { "pink_white", "\u7c89\u767d", "Pink White",
      0xEFF1F5, 0xFFFFFF, 0xF5F6F9, 0x18191C, 0x5F6673,
      0xF4819F, 0xB84A6B, 0xF0688E, 0xE2E6EC, 0xF7F8FA },
    { "ink_black", "\u58a8\u9ed1", "Ink Black",
      0x0E1116, 0x181E27, 0x131922, 0xE9EDF3, 0x8B95A6,
      0xE8574A, 0xF5A623, 0xFF5A5A, 0x262E3B, 0x232B37 },
    { "graphite_blue", "\u77f3\u58a8\u84dd", "Graphite Blue",
      0x101821, 0x1A2532, 0x15202B, 0xDDE7F2, 0x7E90A6,
      0x4A9FE8, 0x5BC8E8, 0xFF6B8A, 0x243244, 0x223040 },
    { "midnight_plum", "\u591c\u7d2b", "Midnight Plum",
      0x141019, 0x1F1829, 0x1A1422, 0xE8E0F0, 0x9487A6,
      0x9B6FE8, 0xE07AC8, 0xFF6B9D, 0x2C2338, 0x291F36 },
    { "deep_forest", "\u6df1\u6797\u7eff", "Deep Forest",
      0x0E1512, 0x17211C, 0x121B17, 0xDCEAE1, 0x7E9689,
      0x3FB984, 0x7ED9A8, 0xFF7A7A, 0x213028, 0x1E2C25 },
    { "amber_brown", "\u7425\u73c0\u68d5", "Amber Brown",
      0x16110C, 0x221A12, 0x1C150E, 0xF0E4D2, 0xA08B6E,
      0xE8A33D, 0xF5C86B, 0xFF6B5A, 0x302519, 0x2B2116 },
    { "slate_gray", "\u4e2d\u6027\u7070", "Slate Gray",
      0x191B1E, 0x24272B, 0x1E2124, 0xE2E4E7, 0x8A8F97,
      0x8E9BAE, 0xC9D2DE, 0xE06C75, 0x2E3238, 0x2B2F35 },
    { "daylight", "\u6674\u65e5\u767d", "Daylight",
      0xF1F3F6, 0xFFFFFF, 0xE7EAEF, 0x14171C, 0x4B5462,
      0xC0311F, 0x155BB5, 0xD42140, 0xD6DAE1, 0xE4E8EE },
};
#define RAW_N ((int)(sizeof(RAW) / sizeof(RAW[0])))

static Theme g_themes[8];
static int   g_n = 0;
static Theme g_cur;

static uint32_t mix_rgb(uint32_t a, uint32_t b, double t)
{
    uint32_t ar = (a >> 16) & 0xFF, ag = (a >> 8) & 0xFF, ab = a & 0xFF;
    uint32_t br = (b >> 16) & 0xFF, bg = (b >> 8) & 0xFF, bb = b & 0xFF;
    uint32_t r = (uint32_t)(ar * t + br * (1.0 - t));
    uint32_t g = (uint32_t)(ag * t + bg * (1.0 - t));
    uint32_t u = (uint32_t)(ab * t + bb * (1.0 - t));
    return (r << 16) | (g << 8) | u;
}

void theme_init(void)
{
    if (g_n) return;
    for (int i = 0; i < RAW_N; i++) {
        const Raw* r = &RAW[i];
        Theme* t = &g_themes[g_n++];
        t->id = r->id; t->name = r->name; t->name_en = r->name_en;
        t->bg = r->bg;
        t->panel = r->panel;
        t->panel_d = r->panel_d;
        t->fg = r->fg;
        t->text_sub = r->text_sub;
        t->accent = r->accent;
        t->accent_d = mix_rgb(r->accent, 0x000000, 0.80);
        t->accent_l = mix_rgb(r->accent, 0xFFFFFF, 0.18);
        t->highlight = r->highlight;
        t->heart = r->heart;
        t->bar_bg = r->bar_bg;
        t->button = r->button;
        t->is_dark = (((r->bg >> 16) & 0xFF) + ((r->bg >> 8) & 0xFF) + (r->bg & 0xFF)) < 380;
    }
    theme_apply(0);
}

void theme_apply(int idx)
{
    if (!g_n) theme_init();
    if (idx < 0) idx = 0;
    g_cur = g_themes[idx % g_n];
}

const Theme* theme_cur(void)
{
    if (!g_n) theme_init();
    return &g_cur;
}

int theme_count(void)
{
    if (!g_n) theme_init();
    return g_n;
}

int theme_index_of(const char* id)
{
    if (!g_n) theme_init();
    for (int i = 0; i < g_n; i++)
        if (strcmp(g_themes[i].id, id) == 0) return i;
    return 0;
}

const char* theme_label(int idx)
{
    if (!g_n) theme_init();
    if (idx < 0 || idx >= g_n) idx = 0;
    if (i18n_lang() == 1 && g_themes[idx].name_en) return g_themes[idx].name_en;
    return g_themes[idx].name;
}

uint32_t ui_tint(uint32_t c, int pa)
{
    if (pa < 0) pa = 0;
    if (pa > 100) pa = 100;
    return mix_rgb(c, g_cur.bg, pa / 100.0);
}
