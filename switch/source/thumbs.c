// MuMuVideo Switch - thumbnail extraction implementation.
// Worker threads open the video with ffmpeg, seek to ~15%, decode one frame,
// scale to 320x180 (letterboxed, like H700's ffmpeg -vf scale+pad) and write
// a JPEG into sdmc:/switch/MuMuVideo/cache/thumbs/<fnv>.jpg. The resulting
// duration is fed back into the library.
#include "thumbs.h"
#include "log.h"
#include "util.h"
#include "gfx.h"
#include "image.h"
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/stat.h>

#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
#include <libswscale/swscale.h>
#include <libavutil/imgutils.h>
#include <jpeglib.h>

#define TH_NQ     1024
#define TH_WORKERS 2

typedef struct {
    char path[PATH_LEN];
    unsigned long long size;
} TJob;

static TJob g_q[TH_NQ];
static int g_qn = 0;
static pthread_t g_th[TH_WORKERS];
static int g_nth = 0, g_started = 0;
static volatile int g_run = 0, g_pause = 0, g_active = 0;
static pthread_mutex_t g_m = PTHREAD_MUTEX_INITIALIZER;

static char g_fail[128][PATH_LEN];
static int g_failn = 0;

static int is_failed(const char* path)
{
    for (int i = 0; i < g_failn; i++) if (strcmp(g_fail[i], path) == 0) return 1;
    return 0;
}

static void add_failed(const char* path)
{
    if (is_failed(path) || g_failn >= 128) return;
    snprintf(g_fail[g_failn++], PATH_LEN, "%s", path);
}

static void cache_path(const char* path, unsigned long long size, char* out, int cap)
{
    char key[PATH_LEN + 32];
    snprintf(key, sizeof(key), "%s|%llu", path, size);
    snprintf(out, cap, DIR_THUMB "/%016llx.jpg", (unsigned long long)fnv64(key));
}

static int jpeg_encode_rgba(const unsigned char* rgba, int w, int h, const char* out)
{
    FILE* fp = fopen(out, "wb");
    if (!fp) return -1;
    struct jpeg_compress_struct ci;
    struct jpeg_error_mgr jerr;
    ci.err = jpeg_std_error(&jerr);
    jpeg_create_compress(&ci);
    jpeg_stdio_dest(&ci, fp);
    ci.image_width = (JDIMENSION)w;
    ci.image_height = (JDIMENSION)h;
    ci.input_components = 3;
    ci.in_color_space = JCS_RGB;
    jpeg_set_defaults(&ci);
    jpeg_set_quality(&ci, 82, TRUE);
    jpeg_start_compress(&ci, TRUE);
    unsigned char* row = (unsigned char*)malloc((size_t)w * 3);
    if (!row) { jpeg_destroy_compress(&ci); fclose(fp); return -1; }
    while (ci.next_scanline < ci.image_height) {
        const unsigned char* s = rgba + (size_t)ci.next_scanline * w * 4;
        for (int x = 0; x < w; x++) {
            row[x * 3 + 0] = s[x * 4 + 0];
            row[x * 3 + 1] = s[x * 4 + 1];
            row[x * 3 + 2] = s[x * 4 + 2];
        }
        JSAMPROW rp = row;
        jpeg_write_scanlines(&ci, &rp, 1);
    }
    free(row);
    jpeg_finish_compress(&ci);
    jpeg_destroy_compress(&ci);
    fclose(fp);
    return 0;
}

int thumbs_extract(const char* path, unsigned long long size, double* dur_out)
{
    char out[PATH_LEN + 64];
    cache_path(path, size, out, sizeof(out));
    if (dur_out) *dur_out = 0;

    char target[PATH_LEN + 8];
    if (strncmp(path, "file:", 5) == 0) snprintf(target, sizeof(target), "%s", path);
    else snprintf(target, sizeof(target), "file:%s", path);

    AVFormatContext* fmt = NULL;
    AVCodecContext* ctx = NULL;
    AVFrame* fr = NULL;
    AVPacket* pkt = NULL;
    struct SwsContext* sws = NULL;
    unsigned char* canvas = NULL;
    int rc = -1;

    if (avformat_open_input(&fmt, target, NULL, NULL) < 0) { mlog("thumb: open fail %s", path); return -1; }
    if (avformat_find_stream_info(fmt, NULL) < 0) goto done;
    double dur = fmt->duration > 0 ? (double)fmt->duration / (double)AV_TIME_BASE : 0.0;
    if (dur_out) *dur_out = dur;
    int vs = av_find_best_stream(fmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    if (vs < 0) goto done;
    const AVCodec* dec = avcodec_find_decoder(fmt->streams[vs]->codecpar->codec_id);
    if (!dec) goto done;
    ctx = avcodec_alloc_context3(dec);
    if (!ctx) goto done;
    if (avcodec_parameters_to_context(ctx, fmt->streams[vs]->codecpar) < 0) goto done;
    ctx->thread_count = 1;
    if (avcodec_open2(ctx, dec, NULL) < 0) goto done;

    if (dur > 2.0) {
        double seek = dur * 0.15;
        if (seek < 1.0) seek = 1.0;
        int64_t ts = (int64_t)(seek * (double)AV_TIME_BASE);
        av_seek_frame(fmt, -1, ts, AVSEEK_FLAG_BACKWARD);
    }
    avcodec_flush_buffers(ctx);

    fr = av_frame_alloc();
    pkt = av_packet_alloc();
    if (!fr || !pkt) goto done;

    int got = 0;
    for (int tries = 0; tries < 600 && !got; tries++) {
        int r = av_read_frame(fmt, pkt);
        if (r < 0) break;
        if (pkt->stream_index != vs) { av_packet_unref(pkt); continue; }
        if (avcodec_send_packet(ctx, pkt) == 0) {
            while (avcodec_receive_frame(ctx, fr) == 0) {
                if (fr->width > 0 && fr->height > 0) got = 1;
                if (!got) av_frame_unref(fr);
                if (got) break;
            }
        }
        av_packet_unref(pkt);
    }
    if (!got) goto done;

    {
        int W = THUMB_GEN_W, H = THUMB_GEN_H;
        canvas = (unsigned char*)calloc((size_t)W * H * 4, 1);
        if (!canvas) goto done;
        for (int i = 0; i < W * H; i++) canvas[i * 4 + 3] = 255;
        double rx = (double)W / fr->width, ry = (double)H / fr->height;
        double r = rx < ry ? rx : ry;
        int nw = (int)(fr->width * r) & ~1, nh = (int)(fr->height * r) & ~1;
        if (nw < 2) nw = 2;
        if (nh < 2) nh = 2;
        if (nw > W) nw = W;
        if (nh > H) nh = H;
        sws = sws_getContext(fr->width, fr->height, (enum AVPixelFormat)fr->format,
                             nw, nh, AV_PIX_FMT_RGBA, SWS_FAST_BILINEAR, NULL, NULL, NULL);
        if (!sws) goto done;
        int ox = (W - nw) / 2, oy = (H - nh) / 2;
        uint8_t* dst[4] = { canvas + ((size_t)oy * W + ox) * 4, NULL, NULL, NULL };
        int dsts[4] = { W * 4, 0, 0, 0 };
        sws_scale(sws, (const uint8_t* const*)fr->data, fr->linesize, 0, fr->height, dst, dsts);
        if (jpeg_encode_rgba(canvas, W, H, out) == 0) rc = 0;
    }

done:
    if (sws) sws_freeContext(sws);
    if (canvas) free(canvas);
    if (pkt) av_packet_free(&pkt);
    if (fr) av_frame_free(&fr);
    if (ctx) avcodec_free_context(&ctx);
    if (fmt) avformat_close_input(&fmt);
    return rc;
}

static void* thumb_thread(void* arg)
{
    (void)arg;
    int unsaved = 0;
    while (g_run) {
        if (g_pause) { usleep(120000); continue; }
        TJob job;
        int have = 0;
        pthread_mutex_lock(&g_m);
        if (g_qn > 0) {
            job = g_q[0];
            memmove(&g_q[0], &g_q[1], sizeof(TJob) * (size_t)(g_qn - 1));
            g_qn--;
            have = 1;
        }
        int left = g_qn;
        pthread_mutex_unlock(&g_m);
        if (!have) {
            if (unsaved > 0) { lib_save_db(); unsaved = 0; }
            usleep(80000);
            continue;
        }
        g_active++;
        char out[PATH_LEN + 64];
        cache_path(job.path, job.size, out, sizeof(out));
        if (path_exists(out)) {
            lib_mark_thumb(job.path);
        } else {
            double dur = 0;
            double t0 = gfx_now();
            int rc = thumbs_extract(job.path, job.size, &dur);
            if (rc == 0) {
                lib_mark_thumb(job.path);
                mlog("thumb ok %.0fms %s", (gfx_now() - t0) * 1000.0, job.path);
            } else {
                add_failed(job.path);
                mlog("thumb FAIL %s", job.path);
            }
            if (dur > 0.5 && lib_set_dur(job.path, dur)) unsaved++;
            if (unsaved >= 6 || (unsaved > 0 && left == 0)) { lib_save_db(); unsaved = 0; }
        }
        g_active--;
        usleep(15000);
    }
    if (unsaved > 0) lib_save_db();
    return NULL;
}

void thumbs_init(void)
{
    if (g_started) return;
    mkdir_p(DIR_THUMB);
    g_started = 1;
    g_run = 1;
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 512 * 1024);
    for (int i = 0; i < TH_WORKERS; i++) {
        if (pthread_create(&g_th[i], &at, thumb_thread, NULL) == 0) g_nth++;
        else break;
    }
    pthread_attr_destroy(&at);
    mlog("thumbs: workers=%d", g_nth);
}

void thumbs_stop(void)
{
    if (!g_started) return;
    g_run = 0;
    for (int i = 0; i < g_nth; i++) pthread_join(g_th[i], NULL);
    g_nth = 0;
    g_started = 0;
}

void thumbs_set_pause(int on) { g_pause = on ? 1 : 0; }

static int queued(const char* path)
{
    for (int i = 0; i < g_qn; i++)
        if (strcmp(g_q[i].path, path) == 0) return 1;
    return 0;
}

void thumbs_push_front(const Video* v)
{
    if (!v || !g_started) return;
    if (v->thumb_ok) return;
    if (is_failed(v->path)) return;
    pthread_mutex_lock(&g_m);
    if (queued(v->path)) {
        /* move to front */
        for (int i = 0; i < g_qn; i++) {
            if (strcmp(g_q[i].path, v->path) == 0) {
                TJob j = g_q[i];
                memmove(&g_q[1], &g_q[0], sizeof(TJob) * (size_t)i);
                g_q[0] = j;
                break;
            }
        }
        pthread_mutex_unlock(&g_m);
        return;
    }
    if (g_qn >= TH_NQ) {
        memmove(&g_q[1], &g_q[0], sizeof(TJob) * (TH_NQ - 1));
        g_qn = TH_NQ - 1;
    } else {
        memmove(&g_q[1], &g_q[0], sizeof(TJob) * (size_t)g_qn);
        g_qn++;
    }
    snprintf(g_q[0].path, PATH_LEN, "%s", v->path);
    g_q[0].size = v->size;
    pthread_mutex_unlock(&g_m);
}

void thumbs_kick(void)
{
    if (!g_started) return;
    pthread_mutex_lock(&g_m);
    g_qn = 0;
    pthread_mutex_unlock(&g_m);
    g_failn = 0;
    int n = lib_count();
    for (int i = 0; i < n; i++) {
        Video* v = lib_at(i);
        if (!v || v->thumb_ok) continue;
        pthread_mutex_lock(&g_m);
        if (g_qn < TH_NQ && !queued(v->path)) {
            snprintf(g_q[g_qn].path, PATH_LEN, "%s", v->path);
            g_q[g_qn].size = v->size;
            g_qn++;
        }
        pthread_mutex_unlock(&g_m);
    }
    mlog("thumbs: queued=%d of %d", g_qn, n);
}

int thumbs_pending(void)
{
    pthread_mutex_lock(&g_m);
    int n = g_qn;
    pthread_mutex_unlock(&g_m);
    return n + g_active;
}

int thumbs_clear_cache(void)
{
    int n = 0;
    DIR* d = opendir(DIR_THUMB);
    if (d) {
        struct dirent* de;
        char p[PATH_LEN + 64];
        while ((de = readdir(d)) != NULL) {
            if (de->d_name[0] == '.') continue;
            path_join(p, sizeof(p), DIR_THUMB, de->d_name);
            if (remove(p) == 0) n++;
        }
        closedir(d);
    }
    img_cache_clear();
    /* reset in-memory flags */
    for (int i = 0; i < lib_count(); i++) {
        Video* v = lib_at(i);
        if (v) v->thumb_ok = 0;
    }
    return n;
}
