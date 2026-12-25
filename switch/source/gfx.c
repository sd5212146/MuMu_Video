// MuMuVideo Switch - drawing layer implementation.
// Logical drawing space is 960x540 (H700 720x480-style layout numbers fit);
// every primitive scales by 1280/960 = 4/3 into the physical frame buffer.
#include "gfx.h"
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_SYNTHESIS_H

#define S 1.3333333333f
static inline int sx(int v) { return (int)lroundf((float)v * S); }

static Framebuffer g_fb;
static u32*        g_buf;
static u32         g_stride;       // physical pixels per row

static FT_Library  g_ft;
static FT_Face     g_std;
static FT_Face     g_cjk;
static int         g_pt = -1;
static struct { char key[56]; int px, w, valid; } g_wc[128];

double gfx_now(void)
{
    return (double)armGetSystemTick() / (double)armGetSystemTickFreq();
}

int gfx_init(void)
{
    if (R_FAILED(plInitialize(PlServiceType_User))) return -1;
    PlFontData f;
    if (R_FAILED(plGetSharedFontByType(&f, PlSharedFontType_Standard))) { plExit(); return -1; }
    if (FT_Init_FreeType(&g_ft)) { plExit(); return -1; }
    if (FT_New_Memory_Face(g_ft, f.address, f.size, 0, &g_std)) { plExit(); return -1; }
    PlFontData c;
    if (R_SUCCEEDED(plGetSharedFontByType(&c, PlSharedFontType_ChineseSimplified))) {
        if (FT_New_Memory_Face(g_ft, c.address, c.size, 0, &g_cjk)) g_cjk = NULL;
    }
    if (framebufferCreate(&g_fb, nwindowGetDefault(), GFX_W, GFX_H, PIXEL_FORMAT_RGBA_8888, 2)) {
        plExit(); return -1;
    }
    framebufferMakeLinear(&g_fb);
    return 0;
}

void gfx_exit(void)
{
    framebufferClose(&g_fb);
    if (g_cjk) FT_Done_Face(g_cjk);
    if (g_std) FT_Done_Face(g_std);
    FT_Done_FreeType(g_ft);
    plExit();
}

void gfx_begin(void)
{
    u32 stride;
    g_buf = (u32*)framebufferBegin(&g_fb, &stride);
    g_stride = stride / sizeof(u32);
}

void gfx_present(void) { framebufferEnd(&g_fb); }

uint32_t* gfx_getbuf(uint32_t* stride)
{
    if (stride) *stride = g_stride;
    return g_buf;
}

uint32_t gfx_pack(uint32_t c)
{
    return 0xFF000000u | ((c & 0xFF) << 16) | (((c >> 8) & 0xFF) << 8) | ((c >> 16) & 0xFF);
}

static inline u32 packrgb(uint32_t c)
{
    u32 r = (c >> 16) & 0xFF, g = (c >> 8) & 0xFF, b = c & 0xFF;
    return 0xFF000000u | (b << 16) | (g << 8) | r;
}

static inline void blend_px(int x, int y, u32 r, u32 g, u32 b, int a)
{
    if (x < 0 || x >= GFX_W || y < 0 || y >= GFX_H || !g_buf) return;
    u32* px = g_buf + (size_t)y * g_stride + x;
    if (a >= 255) { *px = 0xFF000000u | (b << 16) | (g << 8) | r; return; }
    if (a <= 0) return;
    u32 d = *px;
    u32 dr = d & 0xFF, dg = (d >> 8) & 0xFF, db = (d >> 16) & 0xFF;
    *px = 0xFF000000u
        | (((db * (255 - a) + b * a) / 255) << 16)
        | (((dg * (255 - a) + g * a) / 255) << 8)
        | ((dr * (255 - a) + r * a) / 255);
}

static inline void aa_px(int x, int y, u32 r, u32 g, u32 b, double cov)
{
    if (cov <= 0.0) return;
    if (cov > 1.0) cov = 1.0;
    blend_px(x, y, r, g, b, (int)(cov * 255.0 + 0.5));
}

uint32_t gfx_mix(uint32_t a, uint32_t b, int pa)
{
    if (pa < 0) pa = 0;
    if (pa > 100) pa = 100;
    u32 ar = (a >> 16) & 0xFF, ag = (a >> 8) & 0xFF, ab = a & 0xFF;
    u32 br = (b >> 16) & 0xFF, bg = (b >> 8) & 0xFF, bb = b & 0xFF;
    u32 r = (ar * pa + br * (100 - pa)) / 100;
    u32 g = (ag * pa + bg * (100 - pa)) / 100;
    u32 u = (ab * pa + bb * (100 - pa)) / 100;
    return (r << 16) | (g << 8) | u;
}

void gfx_clear(uint32_t rgb)
{
    if (!g_buf) return;
    u32 px = packrgb(rgb);
    for (int y = 0; y < GFX_H; y++) {
        u32* row = g_buf + (size_t)y * g_stride;
        for (int x = 0; x < GFX_W; x++) row[x] = px;
    }
}

void gfx_rect(int x, int y, int w, int h, uint32_t rgb)
{
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    u32 r = (rgb >> 16) & 0xFF, g = (rgb >> 8) & 0xFF, b = rgb & 0xFF;
    for (int j = y0; j < y1; j++)
        for (int i = x0; i < x1; i++) blend_px(i, j, r, g, b, 255);
}

void gfx_rect_a(int x, int y, int w, int h, uint32_t rgb, int alpha)
{
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    u32 r = (rgb >> 16) & 0xFF, g = (rgb >> 8) & 0xFF, b = rgb & 0xFF;
    for (int j = y0; j < y1; j++)
        for (int i = x0; i < x1; i++) blend_px(i, j, r, g, b, alpha);
}

static int in_rr(int px, int py, int x, int y, int w, int h, int r)
{
    if (px < x || px >= x + w || py < y || py >= y + h) return 0;
    if (r <= 0) return 1;
    int lx = x + r, rx = x + w - 1 - r;
    int ty = y + r, by = y + h - 1 - r;
    int cx = px, cy = py;
    if (px < lx) cx = lx; else if (px > rx) cx = rx;
    if (py < ty) cy = ty; else if (py > by) cy = by;
    int dx = px - cx, dy = py - cy;
    return dx * dx + dy * dy <= r * r;
}

/* signed distance to a rounded rect: negative inside, 0 on the boundary.
 * px/py are pixel-center coordinates in physical pixels. */
static inline double rr_sd(double px, double py, int x, int y, int w, int h, int r)
{
    double cx = x + w * 0.5, cy = y + h * 0.5;
    double hx = w * 0.5 - r, hy = h * 0.5 - r;
    double qx = fabs(px - cx) - hx;
    double qy = fabs(py - cy) - hy;
    double ox = qx > 0 ? qx : 0, oy = qy > 0 ? qy : 0;
    double m = qx > qy ? qx : qy;
    return sqrt(ox * ox + oy * oy) + (m < 0 ? m : 0) - r;
}

/* fast coverage query: straight edges use simple min distance; only the
 * four corner squares need the full rounded-rect distance. */
static inline double rr_sd_fast(double ix, double iy, int x0, int y0, int pw, int ph, int pr)
{
    int x1 = x0 + pw, y1 = y0 + ph;
    if (pr > 0 && (ix < x0 + pr || ix > x1 - pr) && (iy < y0 + pr || iy > y1 - pr))
        return rr_sd(ix, iy, x0, y0, pw, ph, pr);
    double dx = x0 - ix; if (ix - x1 > dx) dx = ix - x1;
    double dy = y0 - iy; if (iy - y1 > dy) dy = iy - y1;
    return dx > dy ? dx : dy;
}

void gfx_rr(int x, int y, int w, int h, int r, uint32_t rgb)
{
    if (!g_buf) return;
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    int pw = x1 - x0, ph = y1 - y0;
    if (pw <= 0 || ph <= 0) return;
    int pr = sx(r);
    if (pr * 2 > pw) pr = pw / 2;
    if (pr * 2 > ph) pr = ph / 2;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    for (int fy = y0; fy < y1; fy++) {
        if (fy < 0 || fy >= GFX_H) continue;
        for (int fx = x0; fx < x1; fx++) {
            if (fx < 0 || fx >= GFX_W) continue;
            double cov = 1.0;
            if (pr > 0) {
                cov = 0.5 - rr_sd_fast(fx + 0.5, fy + 0.5, x0, y0, pw, ph, pr);
                if (cov <= 0) continue;
                if (cov > 1) cov = 1;
            }
            blend_px(fx, fy, cr, cg, cb, (int)(cov * 255.0 + 0.5));
        }
    }
}

void gfx_rr_a(int x, int y, int w, int h, int r, uint32_t rgb, int alpha)
{
    if (alpha >= 255) { gfx_rr(x, y, w, h, r, rgb); return; }
    if (alpha <= 0 || !g_buf) return;
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    int pw = x1 - x0, ph = y1 - y0;
    if (pw <= 0 || ph <= 0) return;
    int pr = sx(r);
    if (pr * 2 > pw) pr = pw / 2;
    if (pr * 2 > ph) pr = ph / 2;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    for (int fy = y0; fy < y1; fy++) {
        if (fy < 0 || fy >= GFX_H) continue;
        for (int fx = x0; fx < x1; fx++) {
            if (fx < 0 || fx >= GFX_W) continue;
            double cov = 1.0;
            if (pr > 0) {
                cov = 0.5 - rr_sd_fast(fx + 0.5, fy + 0.5, x0, y0, pw, ph, pr);
                if (cov <= 0) continue;
                if (cov > 1) cov = 1;
            }
            blend_px(fx, fy, cr, cg, cb, (int)(cov * alpha + 0.5));
        }
    }
}

void gfx_rr_stroke(int x, int y, int w, int h, int r, int thick, uint32_t rgb)
{
    if (!g_buf) return;
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    int pw = x1 - x0, ph = y1 - y0;
    if (pw <= 0 || ph <= 0) return;
    int pr = sx(r);
    if (pr * 2 > pw) pr = pw / 2;
    if (pr * 2 > ph) pr = ph / 2;
    double th = (double)sx(thick);
    if (th < 1.0) th = 1.0;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    for (int j = y0; j < y1; j++) {
        if (j < 0 || j >= GFX_H) continue;
        for (int i = x0; i < x1; i++) {
            if (i < 0 || i >= GFX_W) continue;
            double sd = rr_sd_fast(i + 0.5, j + 0.5, x0, y0, pw, ph, pr);
            double a1 = 0.5 - sd;          // outer edge
            double a2 = sd + th + 0.5;     // inner edge (stroke lives in [-th, 0])
            double cov = a1 < a2 ? a1 : a2;
            if (cov <= 0) continue;
            if (cov > 1) cov = 1;
            blend_px(i, j, cr, cg, cb, (int)(cov * 255.0 + 0.5));
        }
    }
}

void gfx_gradient(int x, int y, int w, int h, uint32_t top, uint32_t bot)
{
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    u32 tr = (top >> 16) & 0xFF, tg = (top >> 8) & 0xFF, tb = top & 0xFF;
    u32 br = (bot >> 16) & 0xFF, bg = (bot >> 8) & 0xFF, bb = bot & 0xFF;
    int ph = y1 - y0;
    for (int fy = y0; fy < y1; fy++) {
        if (fy < 0 || fy >= GFX_H || !g_buf) continue;
        int t = ph > 1 ? ((fy - y0) * 255 / (ph - 1)) : 0;
        u32 px = 0xFF000000u
            | (((tb * (255 - t) + bb * t) / 255) << 16)
            | (((tg * (255 - t) + bg * t) / 255) << 8)
            | ((tr * (255 - t) + br * t) / 255);
        u32* row = g_buf + (size_t)fy * g_stride;
        for (int fx = x0; fx < x1; fx++) {
            if (fx < 0 || fx >= GFX_W) continue;
            row[fx] = px;
        }
    }
}

void gfx_gradient_a(int x, int y, int w, int h, uint32_t rgb, int a_top, int a_bot)
{
    int x0 = sx(x), x1 = sx(x + w), y0 = sx(y), y1 = sx(y + h);
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    int ph = y1 - y0;
    for (int fy = y0; fy < y1; fy++) {
        if (fy < 0 || fy >= GFX_H) continue;
        int t = ph > 1 ? ((fy - y0) * 100 / (ph - 1)) : 0;
        int a = (a_top * (100 - t) + a_bot * t) / 100;
        if (a <= 0 || !g_buf) continue;
        u32* row = g_buf + (size_t)fy * g_stride;
        for (int fx = x0; fx < x1; fx++) {
            if (fx < 0 || fx >= GFX_W) continue;
            u32 d = row[fx];
            u32 dr = d & 0xFF, dg = (d >> 8) & 0xFF, db = (d >> 16) & 0xFF;
            row[fx] = 0xFF000000u
                | (((db * (255 - a) + cb * a) / 255) << 16)
                | (((dg * (255 - a) + cg * a) / 255) << 8)
                | ((dr * (255 - a) + cr * a) / 255);
        }
    }
}

/* anti-aliased capsule between two physical pixel-center points */
static void line_cap(double ax, double ay, double bx, double by, double t, uint32_t rgb)
{
    if (t < 1.0) t = 1.0;
    double hw = t * 0.5;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    double minx = (ax < bx ? ax : bx) - hw - 1.0;
    double maxx = (ax > bx ? ax : bx) + hw + 1.0;
    double miny = (ay < by ? ay : by) - hw - 1.0;
    double maxy = (ay > by ? ay : by) + hw + 1.0;
    int ix0 = (int)floor(minx), ix1 = (int)ceil(maxx);
    int iy0 = (int)floor(miny), iy1 = (int)ceil(maxy);
    double vx = bx - ax, vy = by - ay;
    double len2 = vx * vx + vy * vy;
    for (int y = iy0; y <= iy1; y++) {
        if (y < 0 || y >= GFX_H) continue;
        double py = y + 0.5;
        for (int x = ix0; x <= ix1; x++) {
            if (x < 0 || x >= GFX_W) continue;
            double px = x + 0.5;
            double cx, cy;
            if (len2 <= 1e-9) { cx = ax; cy = ay; }
            else {
                double k = ((px - ax) * vx + (py - ay) * vy) / len2;
                if (k < 0) k = 0; else if (k > 1) k = 1;
                cx = ax + vx * k; cy = ay + vy * k;
            }
            double dx = px - cx, dy = py - cy;
            double cov = hw + 0.5 - sqrt(dx * dx + dy * dy);
            if (cov <= 0) continue;
            aa_px(x, y, cr, cg, cb, cov);
        }
    }
}

void gfx_line(int x0, int y0, int x1, int y1, uint32_t rgb, int thick)
{
    if (!g_buf) return;
    line_cap((double)sx(x0) + 0.5, (double)sx(y0) + 0.5,
             (double)sx(x1) + 0.5, (double)sx(y1) + 0.5,
             (double)sx(thick), rgb);
}


void gfx_circle(int cx, int cy, int r, uint32_t rgb)
{
    if (!g_buf) return;
    double ccx = (double)sx(cx) + 0.5, ccy = (double)sx(cy) + 0.5;
    double pr = (double)sx(r);
    if (pr <= 0) return;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    int x0 = (int)floor(ccx - pr - 1), x1 = (int)ceil(ccx + pr + 1);
    int y0 = (int)floor(ccy - pr - 1), y1 = (int)ceil(ccy + pr + 1);
    for (int y = y0; y <= y1; y++) {
        if (y < 0 || y >= GFX_H) continue;
        double dy = (y + 0.5) - ccy;
        for (int x = x0; x <= x1; x++) {
            if (x < 0 || x >= GFX_W) continue;
            double dx = (x + 0.5) - ccx;
            double cov = pr + 0.5 - sqrt(dx * dx + dy * dy);
            if (cov <= 0) continue;
            aa_px(x, y, cr, cg, cb, cov);
        }
    }
}

void gfx_circle_a(int cx, int cy, int r, uint32_t rgb, int alpha)
{
    if (!g_buf || alpha <= 0) return;
    double ccx = (double)sx(cx) + 0.5, ccy = (double)sx(cy) + 0.5;
    double pr = (double)sx(r);
    if (pr <= 0) return;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    double am = (double)alpha / 255.0;
    int x0 = (int)floor(ccx - pr - 1), x1 = (int)ceil(ccx + pr + 1);
    int y0 = (int)floor(ccy - pr - 1), y1 = (int)ceil(ccy + pr + 1);
    for (int y = y0; y <= y1; y++) {
        if (y < 0 || y >= GFX_H) continue;
        double dy = (y + 0.5) - ccy;
        for (int x = x0; x <= x1; x++) {
            if (x < 0 || x >= GFX_W) continue;
            double dx = (x + 0.5) - ccx;
            double cov = pr + 0.5 - sqrt(dx * dx + dy * dy);
            if (cov <= 0) continue;
            if (cov > 1) cov = 1;
            aa_px(x, y, cr, cg, cb, cov * am);
        }
    }
}

void gfx_ring(int cx, int cy, int r, int thick, uint32_t rgb)
{
    if (!g_buf) return;
    double ccx = (double)sx(cx) + 0.5, ccy = (double)sx(cy) + 0.5;
    double pr = (double)sx(r);
    double t = (double)sx(thick);
    if (t < 1.0) t = 1.0;
    double ro = pr + t * 0.5, ri = pr - t * 0.5;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    int x0 = (int)floor(ccx - ro - 1), x1 = (int)ceil(ccx + ro + 1);
    int y0 = (int)floor(ccy - ro - 1), y1 = (int)ceil(ccy + ro + 1);
    for (int y = y0; y <= y1; y++) {
        if (y < 0 || y >= GFX_H) continue;
        double dy = (y + 0.5) - ccy;
        for (int x = x0; x <= x1; x++) {
            if (x < 0 || x >= GFX_W) continue;
            double dx = (x + 0.5) - ccx;
            double d = sqrt(dx * dx + dy * dy);
            double cov = ro + 0.5 - d;
            if (cov <= 0) continue;
            double inner = d - ri + 0.5;
            if (inner < cov) cov = inner;
            if (cov <= 0) continue;
            aa_px(x, y, cr, cg, cb, cov);
        }
    }
}

void gfx_arc(int cx, int cy, int r, int thick, double a0, double a1, uint32_t rgb)
{
    if (!g_buf) return;
    double ccx = (double)sx(cx) + 0.5, ccy = (double)sx(cy) + 0.5;
    double pr = (double)sx(r);
    if (pr <= 0) return;
    double rad0 = a0 * M_PI / 180.0, rad1 = a1 * M_PI / 180.0;
    while (rad1 < rad0) rad1 += 2.0 * M_PI;
    double span = rad1 - rad0;
    if (span <= 0.0) return;
    if (span >= 2.0 * M_PI - 1e-4) {
        gfx_ring(cx, cy, r, thick, rgb);
        return;
    }
    /* anti-aliased: walk the arc as a polyline of capsule segments */
    double t = (double)sx(thick);
    if (t < 1.0) t = 1.0;
    int steps = (int)ceil(span * pr / 1.5);
    if (steps < 2) steps = 2;
    if (steps > 256) steps = 256;
    double px0 = 0, py0 = 0;
    for (int i = 0; i <= steps; i++) {
        double a = rad0 + span * (double)i / (double)steps;
        double px = ccx + pr * cos(a), py = ccy + pr * sin(a);
        if (i > 0) line_cap(px0, py0, px, py, t, rgb);
        px0 = px; py0 = py;
    }
}

static int pip(const double pts[][2], int n, double px, double py)
{
    int inside = 0;
    for (int i = 0, j = n - 1; i < n; j = i++) {
        if (((pts[i][1] > py) != (pts[j][1] > py)) &&
            (px < (pts[j][0] - pts[i][0]) * (py - pts[i][1]) /
                  (pts[j][1] - pts[i][1] + 1e-9) + pts[i][0]))
            inside = !inside;
    }
    return inside;
}

void gfx_poly(const double pts[][2], int n, uint32_t rgb)
{
    if (n < 3 || !g_buf) return;
    double sp[64][2];
    if (n > 64) n = 64;
    double minx = 1e9, maxx = -1e9, miny = 1e9, maxy = -1e9;
    for (int i = 0; i < n; i++) {
        sp[i][0] = pts[i][0] * S;
        sp[i][1] = pts[i][1] * S;
        if (sp[i][0] < minx) minx = sp[i][0];
        if (sp[i][0] > maxx) maxx = sp[i][0];
        if (sp[i][1] < miny) miny = sp[i][1];
        if (sp[i][1] > maxy) maxy = sp[i][1];
    }
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    int x0 = (int)floor(minx), x1 = (int)ceil(maxx);
    int y0 = (int)floor(miny), y1 = (int)ceil(maxy);
    const int SS = 3;
    for (int py = y0; py <= y1; py++) {
        if (py < 0 || py >= GFX_H) continue;
        for (int px = x0; px <= x1; px++) {
            if (px < 0 || px >= GFX_W) continue;
            int hit = 0;
            for (int sy = 0; sy < SS; sy++)
                for (int sxx = 0; sxx < SS; sxx++)
                    if (pip(sp, n, px + (sxx + 0.5) / SS, py + (sy + 0.5) / SS)) hit++;
            if (!hit) continue;
            blend_px(px, py, cr, cg, cb, hit * 255 / (SS * SS));
        }
    }
}

void gfx_poly_stroke(const double pts[][2], int n, uint32_t rgb, int thick)
{
    if (n < 2) return;
    for (int i = 0; i < n; i++) {
        int j = (i + 1) % n;
        gfx_line((int)pts[i][0], (int)pts[i][1], (int)pts[j][0], (int)pts[j][1], rgb, thick);
    }
}

/* ---------------- text ---------------- */
static void set_pt(int pt)
{
    if (pt == g_pt) return;
    if (pt < 6) pt = 6;
    g_pt = pt;
    if (g_std) FT_Set_Char_Size(g_std, 0, pt * 64, 96, 96);
    if (g_cjk) FT_Set_Char_Size(g_cjk, 0, pt * 64, 96, 96);
}

static int pt_for_px(int px)
{
    int pt = (int)lroundf((float)px * 0.75f * S);
    if (pt < 6) pt = 6;
    return pt;
}

static FT_Face face_for(uint32_t cp, FT_UInt* gi)
{
    FT_Face f = g_std;
    *gi = f ? FT_Get_Char_Index(f, cp) : 0;
    if (*gi == 0 && g_cjk) { f = g_cjk; *gi = FT_Get_Char_Index(f, cp); }
    return f;
}

static int phys_text_w(const char* s)
{
    if (!s || !g_std) return 0;
    const uint8_t* p = (const uint8_t*)s;
    int w = 0;
    uint32_t cp;
    while (*p) {
        ssize_t n = decode_utf8(&cp, p);
        if (n <= 0) break;
        p += n;
        FT_UInt gi = 0;
        FT_Face f = face_for(cp, &gi);
        if (gi == 0) { w += g_pt; continue; }
        if (FT_Load_Glyph(f, gi, FT_LOAD_DEFAULT)) { w += g_pt; continue; }
        w += f->glyph->advance.x >> 6;
    }
    return w;
}

int gfx_text_w(const char* s, int px)
{
    if (!s || !g_std) return 0;
    /* small direct-mapped width cache (text measuring is called a lot by
     * layout code and FT_Load_Glyph per char is expensive on Switch) */
    int len = (int)strlen(s);
    if (len > 0 && len < 56) {
        unsigned idx = (unsigned)(len * 131 + px * 17 + (unsigned char)s[0] * 7 +
                                  (unsigned char)s[len - 1] * 13) % 128u;
        if (g_wc[idx].valid && g_wc[idx].px == px && strcmp(g_wc[idx].key, s) == 0)
            return g_wc[idx].w;
        set_pt(pt_for_px(px));
        int w = (int)lroundf(phys_text_w(s) / S);
        g_wc[idx].valid = 1;
        g_wc[idx].px = px;
        g_wc[idx].w = w;
        snprintf(g_wc[idx].key, sizeof(g_wc[idx].key), "%s", s);
        return w;
    }
    set_pt(pt_for_px(px));
    return (int)lroundf(phys_text_w(s) / S);
}

// draw utf-8 text with the physical pen at (px,py); align handled by caller
static void draw_text_phys(int x, int y, const char* s, uint32_t rgb, int bold)
{
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    int penx = x;
    const uint8_t* p = (const uint8_t*)s;
    uint32_t cp;
    while (*p) {
        ssize_t n = decode_utf8(&cp, p);
        if (n <= 0) break;
        p += n;
        FT_UInt gi = 0;
        FT_Face f = face_for(cp, &gi);
        if (gi == 0) { penx += g_pt; continue; }
        if (FT_Load_Glyph(f, gi, FT_LOAD_DEFAULT)) continue;
        if (bold) FT_GlyphSlot_Embolden(f->glyph);
        if (FT_Render_Glyph(f->glyph, FT_RENDER_MODE_NORMAL)) continue;
        FT_GlyphSlot sl = f->glyph;
        FT_Bitmap* bm = &sl->bitmap;
        int gx = penx + sl->bitmap_left, gy = y - sl->bitmap_top;
        for (unsigned ty = 0; ty < bm->rows; ty++) {
            int fy = gy + (int)ty;
            if (fy < 0 || fy >= GFX_H) continue;
            u32* row = g_buf + (size_t)fy * g_stride;
            u8* src = bm->buffer + (size_t)ty * bm->pitch;
            for (unsigned tx = 0; tx < bm->width; tx++) {
                int fx = gx + (int)tx;
                if (fx < 0 || fx >= GFX_W) continue;
                u32 a = src[tx];
                if (!a) continue;
                u32 d = row[fx];
                u32 dr = d & 0xFF, dg = (d >> 8) & 0xFF, db = (d >> 16) & 0xFF;
                row[fx] = 0xFF000000u
                    | (((db * (255 - a) + cb * a) / 255) << 16)
                    | (((dg * (255 - a) + cg * a) / 255) << 8)
                    | ((dr * (255 - a) + cr * a) / 255);
            }
        }
        penx += sl->advance.x >> 6;
    }
}

static int phys_asc(void)
{
    long a = g_std ? (g_std->size->metrics.ascender >> 6) : g_pt;
    if (g_cjk) { long a2 = g_cjk->size->metrics.ascender >> 6; if (a2 > a) a = a2; }
    return (int)a;
}

static int phys_desc(void)
{
    long d = g_std ? -(g_std->size->metrics.descender >> 6) : g_pt / 3;
    if (g_cjk) { long d2 = -(g_cjk->size->metrics.descender >> 6); if (d2 > d) d = d2; }
    return (int)d;
}

void gfx_text(int x, int y, const char* s, uint32_t rgb, int px, int ha, int va, int bold)
{
    if (!s || !*s || !g_buf || !g_std) return;
    set_pt(pt_for_px(px));
    int w = phys_text_w(s);
    int ox = sx(x) - (ha == HA_C ? w / 2 : ha == HA_R ? w : 0);
    int asc = phys_asc(), desc = phys_desc();
    int oy;
    if (va == VA_TOP) oy = sx(y) + asc;
    else if (va == VA_MID) oy = sx(y) + (asc - desc) / 2;
    else if (va == VA_BOT) oy = sx(y) - desc;
    else oy = sx(y);
    // mimic graphic.py: stroke width 1 only for bold >= 30px
    int dobold = (bold && px >= 30);
    draw_text_phys(ox, oy, s, rgb, dobold);
}

int gfx_text_h(int px)
{
    if (!g_std) return px;
    set_pt(pt_for_px(px));
    int h = phys_asc() + phys_desc();
    return (int)lroundf((float)h / S);
}

void gfx_text_fit(const char* s, int maxpx, int px, char* out, int cap)
{
    if (!out || cap <= 0) return;
    if (!s) { out[0] = 0; return; }
    if (gfx_text_w(s, px) <= maxpx) { snprintf(out, cap, "%s", s); return; }
    set_pt(pt_for_px(px));
    char tmp[512];
    size_t o = 0;
    int ell = gfx_text_w("\u2026", px);
    int acc = 0;
    const uint8_t* p = (const uint8_t*)s;
    uint32_t cp;
    while (*p) {
        ssize_t n = decode_utf8(&cp, p);
        if (n <= 0) break;
        char seg[8];
        if ((size_t)n >= sizeof(seg)) n = (ssize_t)sizeof(seg) - 1;
        memcpy(seg, p, (size_t)n);
        seg[n] = 0;
        p += n;
        int gw = gfx_text_w(seg, px);
        if (acc + gw + ell > maxpx) break;
        if (o + (size_t)n >= sizeof(tmp)) break;
        memcpy(tmp + o, seg, (size_t)n);
        o += (size_t)n;
        acc += gw;
    }
    tmp[o] = 0;
    snprintf(out, cap, "%s\u2026", tmp);
}

/* ---------------- image blit ---------------- */
void gfx_blit_direct(int x, int y, int w, int h, const unsigned char* rgba)
{
    if (!g_buf || !rgba || w <= 0 || h <= 0) return;
    if (x >= GFX_W || y >= GFX_H || x + w <= 0 || y + h <= 0) return;
    /* framebuffer pixels are stored as RGBA bytes (same layout sws produces),
     * alpha is ignored by the display so a straight memcpy per row works */
    for (int j = 0; j < h; j++) {
        int fy = y + j;
        if (fy < 0 || fy >= GFX_H) continue;
        int x0 = 0, x1 = w;
        if (x < 0) x0 = -x;
        if (x + w > GFX_W) x1 = GFX_W - x;
        if (x1 <= x0) continue;
        memcpy(g_buf + (size_t)fy * g_stride + x + x0,
               rgba + (size_t)j * (size_t)w * 4 + (size_t)x0 * 4, (size_t)(x1 - x0) * 4);
    }
}

void gfx_img_a(int x, int y, int w, int h, const Img* im, int cover, int rounded, int alpha)
{
    if (!g_buf || !im || !im->rgba || im->w <= 0 || im->h <= 0 || w <= 0 || h <= 0) return;
    int X = sx(x), Y = sx(y), W = sx(x + w) - X, H = sx(y + h) - Y;
    int R = sx(rounded);
    if (R * 2 > W) R = W / 2;
    if (R * 2 > H) R = H / 2;
    if (alpha >= 256) alpha = 255;
    if (alpha <= 0 || W <= 0 || H <= 0 || W > GFX_W) return;
    double a = (double)W / im->w, b = (double)H / im->h;
    double s = cover ? (a > b ? a : b) : (a < b ? a : b);
    if (s <= 0) return;
    int sw = (int)(im->w * s), sh = (int)(im->h * s);
    int offx = (W - sw) / 2, offy = (H - sh) / 2;
    int iw = im->w, ih = im->h;
    double inv = 1.0 / s;
    /* horizontal source samples, precomputed once per blit (integer fixed
     * point weights: 256 == 1.0) */
    static int s_x0[GFX_W], s_x1[GFX_W], s_xw[GFX_W];
    static unsigned char s_xv[GFX_W];
    for (int i = 0; i < W; i++) {
        int sx2 = i - offx;
        if (sx2 < 0 || sx2 >= sw) { s_xv[i] = 0; continue; }
        s_xv[i] = 1;
        double gx = (sx2 - 0.5) * inv;
        double fl = floor(gx);
        int x0i = (int)fl;
        if (x0i < 0) { x0i = 0; fl = 0; }
        int x1i = x0i + 1;
        if (x1i > iw - 1) x1i = iw - 1;
        double wx = gx - fl;
        if (wx < 0) wx = 0;
        if (wx > 1) wx = 1;
        s_x0[i] = x0i;
        s_x1[i] = x1i;
        s_xw[i] = (int)(wx * 256.0);
    }
    for (int j = 0; j < H; j++) {
        int fy = Y + j;
        if (fy < 0 || fy >= GFX_H) continue;
        int sy2 = j - offy;
        if (sy2 < 0 || sy2 >= sh) continue;
        u32* row = g_buf + (size_t)fy * g_stride;
        double gy = (sy2 - 0.5) * inv;
        double fyl = floor(gy);
        int y0i = (int)fyl;
        if (y0i < 0) { y0i = 0; fyl = 0; }
        int y1i = y0i + 1;
        if (y1i > ih - 1) y1i = ih - 1;
        double wy = gy - fyl;
        if (wy < 0) wy = 0;
        if (wy > 1) wy = 1;
        int fyq = (int)(wy * 256.0);
        int fyr = 256 - fyq;
        const unsigned char* r0 = im->rgba + (size_t)y0i * iw * 4;
        const unsigned char* r1 = im->rgba + (size_t)y1i * iw * 4;
        for (int i = 0; i < W; i++) {
            if (!s_xv[i]) continue;
            int fx = X + i;
            if (fx < 0 || fx >= GFX_W) continue;
            double rcov = 1.0;
            if (R > 0) {
                rcov = 0.5 - rr_sd_fast(fx + 0.5, fy + 0.5, X, Y, W, H, R);
                if (rcov <= 0) continue;
                if (rcov > 1) rcov = 1;
            }
            int fxq = s_xw[i];
            int fxr = 256 - fxq;
            int w00 = fxr * fyr;
            int w10 = fxq * fyr;
            int w01 = fxr * fyq;
            int w11 = fxq * fyq;
            const unsigned char* p00 = r0 + (size_t)s_x0[i] * 4;
            const unsigned char* p10 = r0 + (size_t)s_x1[i] * 4;
            const unsigned char* p01 = r1 + (size_t)s_x0[i] * 4;
            const unsigned char* p11 = r1 + (size_t)s_x1[i] * 4;
            int r = (p00[0] * w00 + p10[0] * w10 + p01[0] * w01 + p11[0] * w11) >> 16;
            int g = (p00[1] * w00 + p10[1] * w10 + p01[1] * w01 + p11[1] * w11) >> 16;
            int bl = (p00[2] * w00 + p10[2] * w10 + p01[2] * w01 + p11[2] * w11) >> 16;
            int al = (p00[3] * w00 + p10[3] * w10 + p01[3] * w01 + p11[3] * w11) >> 16;
            if (alpha < 255) al = (al * alpha) / 255;
            if (rcov < 1.0) al = (int)(al * rcov + 0.5);
            if (al <= 0) continue;
            if (al >= 255) { row[fx] = 0xFF000000u | (bl << 16) | (g << 8) | r; continue; }
            u32 d = row[fx];
            u32 dr = d & 0xFF, dg = (d >> 8) & 0xFF, db = (d >> 16) & 0xFF;
            row[fx] = 0xFF000000u
                | (((db * (255 - al) + bl * al) / 255) << 16)
                | (((dg * (255 - al) + g * al) / 255) << 8)
                | ((dr * (255 - al) + r * al) / 255);
        }
    }
}

void gfx_img(int x, int y, int w, int h, const Img* im, int cover, int rounded)
{
    gfx_img_a(x, y, w, h, im, cover, rounded, 255);
}

/* ---------------- anti-aliased heart icon ---------------- */
/* implicit heart: (x^2+y^2-1)^3 - x^2*y^3 <= 0 (y up); bbox x[-1.138,1.138],
 * y[-0.998,1.236] -> scaled so the max dimension equals 2*r logical pixels.
 * Tiles are rendered once with 6x6 supersampling and cached by (R, lw, filled). */
typedef struct {
    int valid;
    int R, filled, lw;
    int w, h;
    unsigned char* alpha;
} HeartTile;
#define HEART_CACHE 24
static HeartTile g_ht[HEART_CACHE];
static int g_ht_next = 0;

static int heart_inside(double X, double Y)
{
    double a = X * X + Y * Y - 1.0;
    return (a * a * a - X * X * Y * Y * Y) <= 0.0;
}

void gfx_heart(int cx, int cy, int r, uint32_t rgb, int filled)
{
    if (!g_buf) return;
    if (r < 2) r = 2;
    int R = sx(r);
    if (R < 3) R = 3;
    int lw = filled ? 0 : (int)lroundf((float)r * 0.26f * S);
    if (!filled && lw < 2) lw = 2;
    HeartTile* t = NULL;
    for (int i = 0; i < HEART_CACHE; i++) {
        if (g_ht[i].valid && g_ht[i].R == R && g_ht[i].filled == filled && g_ht[i].lw == lw) {
            t = &g_ht[i];
            break;
        }
    }
    if (!t) {
        t = &g_ht[g_ht_next];
        g_ht_next = (g_ht_next + 1) % HEART_CACHE;
        if (t->alpha) { free(t->alpha); t->alpha = NULL; }
        int side = 2 * R + 4;
        t->alpha = (unsigned char*)malloc((size_t)side * (size_t)side);
        t->valid = 0; t->R = R; t->filled = filled; t->lw = lw; t->w = side; t->h = side;
        if (!t->alpha) return;
        const double K = 1.138;
        const double CYB = 0.119;
        double kin = 1.0;
        if (!filled) {
            kin = (double)(R - lw) / (double)R;
            if (kin < 0.2) kin = 0.2;
        }
        const int SS = 6;
        for (int j = 0; j < side; j++) {
            for (int i = 0; i < side; i++) {
                int hit = 0;
                for (int sy = 0; sy < SS; sy++) {
                    for (int sxx = 0; sxx < SS; sxx++) {
                        double px = (double)i - side * 0.5 + (sxx + 0.5) / SS;
                        double py = (double)j - side * 0.5 + (sy + 0.5) / SS;
                        double X = px * (K / (double)R);
                        double Y = CYB - py * (K / (double)R);
                        if (!heart_inside(X, Y)) continue;
                        if (!filled) {
                            double X2 = X / kin;
                            double Y2 = CYB + (Y - CYB) / kin;
                            if (heart_inside(X2, Y2)) continue;
                        }
                        hit++;
                    }
                }
                t->alpha[j * side + i] = (unsigned char)(hit * 255 / (SS * SS));
            }
        }
        t->valid = 1;
    }
    if (!t || !t->valid || !t->alpha) return;
    int X0 = sx(cx) - t->w / 2;
    int Y0 = sx(cy) - t->h / 2;
    u32 cr = (rgb >> 16) & 0xFF, cg = (rgb >> 8) & 0xFF, cb = rgb & 0xFF;
    for (int j = 0; j < t->h; j++) {
        int fy = Y0 + j;
        if (fy < 0 || fy >= GFX_H) continue;
        u32* row = g_buf + (size_t)fy * g_stride;
        const unsigned char* a = t->alpha + (size_t)j * t->w;
        for (int i = 0; i < t->w; i++) {
            int al = a[i];
            if (!al) continue;
            int fx = X0 + i;
            if (fx < 0 || fx >= GFX_W) continue;
            if (al >= 255) { row[fx] = 0xFF000000u | (cb << 16) | (cg << 8) | cr; continue; }
            u32 d = row[fx];
            u32 dr = d & 0xFF, dg = (d >> 8) & 0xFF, db = (d >> 16) & 0xFF;
            row[fx] = 0xFF000000u
                | (((db * (255 - al) + cb * al) / 255) << 16)
                | (((dg * (255 - al) + cg * al) / 255) << 8)
                | ((dr * (255 - al) + cr * al) / 255);
        }
    }
}
