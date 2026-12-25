// MuMuVideo Switch - video player: ffmpeg demux/decode (NVDEC hwaccel) -> gfx, audren audio.
// Three threads like MuMuTV: demux thread / audio decode thread / main-thread video decode.
// Audio is the master clock.
#ifndef MUMU_PLAYER_H
#define MUMU_PLAYER_H
#include <stdbool.h>
#include <stdint.h>
#include <pthread.h>
#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
#include <libswscale/swscale.h>
#include <libswresample/swresample.h>
#include "settings.h"

#define PKTQ_MAX      120
#define PL_MAX_AUDIO  8
#define PL_MAX_SUB    32

typedef struct { AVPacket* buf[PKTQ_MAX]; int head, count; int eof; } PktQ;

typedef struct {
    int  stream_idx;
    char label[64];
    char codec[32];
} AudioTrackInfo;

typedef struct {
    int  stream_idx;
    int  codec_id;
    int  supported;      // text subtitle we can parse
    char label[80];
    char codec[32];
} SubTrackInfo;

typedef struct {
    AVFormatContext* fmt;
    AVCodecContext*  vctx;
    AVCodecContext*  actx;
    struct SwsContext* sws;
    SwrContext*      swr;
    AVFrame*         vframe;
    AVFrame*         xframe;
    AVFrame*         aframe;
    int vstream, astream;
    bool have_video, have_audio;
    int16_t* abuf;
    int      abuf_cap;
    double   duration_sec;
    double   position_sec;
    bool     is_live;

    pthread_mutex_t mtx;
    PktQ     vq, aq;
    pthread_t dth, ath;
    volatile int state;
    volatile int paused;
    volatile int gen;
    int      vgen, agen;
    volatile int seek_req;
    double   seek_sec;
    double   video_pts, audio_pts;
    volatile int apts_ready;
    double   vbase, abase;
    double   vstart, astart;
    int      sw_fmt, sw_w, sw_h;
    int      sw_sar_num, sw_sar_den;
    int      sw_ox, sw_oy, sw_dw, sw_dh;
    int      rect_dirty;
    int      xfer_mode;
    int      hwdec;
    int      hw_ok;
    int      hw_err;
    unsigned v_sent;
    volatile int vframe_ready;
    unsigned frames_shown, frames_dropped;
    unsigned long long beg_us, sws_us, pres_us, ovl_us;
    unsigned timing_n;
    double   stat_t;
    unsigned stat_shown;

    int      vwidth, vheight;
    int      astream_n, astream_sel;
    double   sar_num, sar_den;
    AudioTrackInfo atracks[PL_MAX_AUDIO];
    int      natracks;
    SubTrackInfo   subs[PL_MAX_SUB];
    int      nsubs;
    volatile int sub_sel;        // -1 off, else index into subs[]
} Player;

// open a local video (sdmc path). start_sec resume point, paused=0 starts playing.
// hw_mode: 0 auto, 1 force hw (NVDEC, falls back), 2 software only.
int  player_open(Player* p, const char* path, double start_sec, int paused, int hw_mode);
void player_close(Player* p);
// main thread: decode/render one step. 0 = continue, 1 = finished, 2 = reopen in SW
int  player_step(Player* p);
void player_set_paused(Player* p, int on);
int  player_is_paused(Player* p);
void player_seek(Player* p, double sec);
void player_seek_rel(Player* p, double delta);
double player_pos(Player* p);
double player_dur(Player* p);
double player_audio_pos(Player* p);   // content seconds from the audio clock
int  player_hw_active(Player* p);
int  player_has_frame(void);
// audio-only mode while the video is not on screen (library/settings pages):
// demux drops video packets so audio keeps playing without blocking the UI.
// Call player_seek(..., player_audio_pos()) when turning it back off.
void player_set_video_hidden(int on);
int  player_video_hidden(void);

// aspect: 0 keep, 1 fill (crop), 2 stretch, 3 16:9, 4 4:3
void player_set_aspect(int mode);
void player_set_speed(double speed);
void player_set_volume(int volume_pct);       // 0..100 (user scale)

typedef void (*PlayerOverlayFn)(void);
void player_set_overlay(PlayerOverlayFn fn);
void player_repaint(void);

// output target: on=1 PiP mode (scale into w*h RGBA buffer, no fb present)
void player_set_pip(int on, int w, int h);
int  player_pip_on(void);
int  player_pip_frame(const unsigned char** rgba, int* w, int* h);
unsigned player_pip_seq(void);   // bumps whenever the PiP buffer got a new frame

int  player_audio_count(Player* p);
const char* player_audio_label(Player* p, int idx);
int  player_audio_cur(Player* p);
void player_set_audio_sel(int idx);   // 0-based audio track for the next open
int  player_audio_sel(void);

int  player_sub_count(Player* p);
const char* player_sub_label(Player* p, int idx);
int  player_sub_supported(Player* p, int idx);
int  player_sub_cur(Player* p);
void player_set_sub(Player* p, int sel);      // -1 off, 0..n-1 embedded
void player_set_ext_sub(int on);              // 1 = external subtitle owns the subs module
int  player_sub_is_external(void);

#endif
