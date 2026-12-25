// MuMuVideo Switch - embedded asset access (logo from data/logo.bin via bin2s)
#include "assets.h"
#include "log.h"
#include <string.h>
#include "logo_bin.h"

static Img g_logo;
static int g_done = 0;

static void bind(Img* im, const unsigned char* bin, size_t bytes)
{
    memset(im, 0, sizeof(*im));
    if (bytes < 8) return;
    unsigned w = 0, h = 0;
    memcpy(&w, bin, 4);
    memcpy(&h, bin + 4, 4);
    if (w == 0 || h == 0 || bytes < 8 + (size_t)w * h * 4) return;
    im->rgba = (unsigned char*)(bin + 8);
    im->w = (int)w;
    im->h = (int)h;
}

void assets_init(void)
{
    if (g_done) return;
    g_done = 1;
    bind(&g_logo, logo_bin, logo_bin_size);
    mlog("assets: logo %dx%d", g_logo.w, g_logo.h);
}

const Img* as_logo(void) { return &g_logo; }
