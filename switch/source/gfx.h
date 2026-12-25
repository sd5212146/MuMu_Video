// MuMuVideo Switch - drawing layer (logical H700 720x480-style coordinate space)
// The physical framebuffer is 1280x720. All drawing code uses the H700 layout
// space 960x540; this layer scales by 4/3 (exact) so H700 app.py coordinates,
// font pixel sizes and spacing map 1:1. Colors are 0xRRGGBB, alpha 0..255.
#ifndef MUMU_GFX_H
#define MUMU_GFX_H
#include <stdint.h>
#include <stddef.h>

#define GFX_W 1280
#define GFX_H 720
#define LW 960
#define LH 540

// horizontal alignment (PIL anchor: l/c/m/r)
#define HA_L 0
#define HA_C 1
#define HA_R 2
// vertical alignment (PIL anchor: a=ascender, m=middle, s=baseline, d=descender)
#define VA_TOP 0
#define VA_MID 1
#define VA_BASE 2
#define VA_BOT 3

typedef struct {
    unsigned char* rgba;   // w*h*4, may be NULL
    int w, h;
} Img;

int  gfx_init(void);
void gfx_exit(void);
void gfx_begin(void);
void gfx_present(void);
// raw framebuffer access between gfx_begin() and gfx_present() (video output).
// Pixels are 0xFF000000 | b<<16 | g<<8 | r (see gfx_pack).
uint32_t* gfx_getbuf(uint32_t* stride);
uint32_t  gfx_pack(uint32_t rgb);

void gfx_clear(uint32_t rgb);
void gfx_rect(int x, int y, int w, int h, uint32_t rgb);
void gfx_rect_a(int x, int y, int w, int h, uint32_t rgb, int alpha);
void gfx_rr(int x, int y, int w, int h, int r, uint32_t rgb);
void gfx_rr_a(int x, int y, int w, int h, int r, uint32_t rgb, int alpha);
void gfx_rr_stroke(int x, int y, int w, int h, int r, int thick, uint32_t rgb);
void gfx_gradient(int x, int y, int w, int h, uint32_t top, uint32_t bot);
void gfx_gradient_a(int x, int y, int w, int h, uint32_t rgb, int a_top, int a_bot);
void gfx_line(int x0, int y0, int x1, int y1, uint32_t rgb, int thick);
void gfx_circle(int cx, int cy, int r, uint32_t rgb);
void gfx_circle_a(int cx, int cy, int r, uint32_t rgb, int alpha);
void gfx_ring(int cx, int cy, int r, int thick, uint32_t rgb);
void gfx_arc(int cx, int cy, int r, int thick, double a0, double a1, uint32_t rgb);
void gfx_poly(const double pts[][2], int n, uint32_t rgb);
void gfx_poly_stroke(const double pts[][2], int n, uint32_t rgb, int thick);
// anti-aliased heart icon (implicit curve, 6x6 supersampled + cached tile)
void gfx_heart(int cx, int cy, int r, uint32_t rgb, int filled);

// text in H700 pixel sizes (px), utf-8; bold mimics graphic.text bold (>=30px only)
void gfx_text(int x, int y, const char* s, uint32_t rgb, int px, int ha, int va, int bold);
int  gfx_text_w(const char* s, int px);
int  gfx_text_h(int px);   // ascender+descender logical px (PIL line_h)
void gfx_text_fit(const char* s, int maxpx, int px, char* out, int cap);

void gfx_img(int x, int y, int w, int h, const Img* im, int cover, int rounded);
void gfx_img_a(int x, int y, int w, int h, const Img* im, int cover, int rounded, int alpha);
// 1:1 RGBA copy straight into the framebuffer (physical pixels; alpha ignored).
// Used for the PiP video frame where the buffer is already at the exact size.
void gfx_blit_direct(int x, int y, int w, int h, const unsigned char* rgba);

uint32_t gfx_mix(uint32_t a, uint32_t b, int pa);
double   gfx_now(void);

#endif
