// MuMuVideo Switch - embedded picture assets (built into the .nro via bin2s)
// data/*.bin layout: [u32 w][u32 h][w*h RGBA8888], produced by
// Dev/tools/gen_switch_video_assets.py from h700/logo.png.
#ifndef MUMU_ASSETS_H
#define MUMU_ASSETS_H
#include "gfx.h"

void        assets_init(void);
const Img*  as_logo(void);       // 256x256 app logo

#endif
