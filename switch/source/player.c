// MuMuVideo Switch - video player implementation.
// Threads:  demux thread  : av_read_frame -> video queue / audio queue / subtitle events
//           audio thread  : audio packets -> decode -> swr (48k s16) -> [atempo] -> audio_push
//           main thread   : video packets -> decode (NVDEC or SW) -> audio clock sync -> draw
// Based on the MuMuTV Switch player (proven on device), extended with aspect
// modes, PiP output, speed (libavfilter atempo), audio/subtitle tracks.
#include "player.h"
#include "gfx.h"
#include "audio.h"
#include "log.h"
#include "subs.h"
#include "util.h"
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <math.h>
#include <unistd.h>
#include <errno.h>
#include <libavutil/opt.h>
#include <libavutil/channel_layout.h>
#include <libavutil/imgutils.h>
#include <libavutil/time.h>
#include <libavutil/hwcontext.h>
#include <libavcodec/codec_desc.h>
#include <libavfilter/avfilter.h>
#include <libavfilter/buffersrc.h>
#include <libavfilter/buffersink.h>

/* ---------------- globals ---------------- */
static PlayerOverlayFn g_overlay = NULL;
void player_set_overlay(PlayerOverlayFn fn) { g_overlay = fn; }

static volatile int g_cancel = 0;
static int interrupt_cb(void* u) { (void)u; return g_cancel; }

static int    g_hw_mode = 0;       // 0 auto, 1 hw, 2 sw
static int    g_aspect = 0;        // 0 keep 1 fill 2 stretch 3 16:9 4 4:3
static double g_speed = 1.0;
static volatile int g_vol = 70;
static int    g_audio_sel = 0;
static volatile int g_sub_external = 0;
static volatile int g_video_hidden = 0;

void player_set_video_hidden(int on)
{
    on = on ? 1 : 0;
    if (g_video_hidden == on) return;
    g_video_hidden = on;
    mlog("video hidden=%d", on);
}
int player_video_hidden(void) { return g_video_hidden; }

static int g_view_w = GFX_W, g_view_h = GFX_H;
static int g_pip_on = 0;
static unsigned char* g_pip_buf = NULL;
static int g_pip_w = 0, g_pip_h = 0;
static volatile int g_pip_ready = 0;
static volatile unsigned g_pip_seq = 0;
static uint32_t* g_last_frame = NULL;
static volatile int g_frame_shown = 0;

static AVBufferRef* g_hwdev = NULL;
static int g_hwdev_tried = 0;

/* ---------------- packet queues ---------------- */
static void q_flush(Player* p, PktQ* q)
{
    pthread_mutex_lock(&p->mtx);
    while (q->count > 0) {
        av_packet_free(&q->buf[q->head]);
        q->head = (q->head + 1) % PKTQ_MAX;
        q->count--;
    }
    q->eof = 0;
    pthread_mutex_unlock(&p->mtx);
}

static void q_push(Player* p, PktQ* q, AVPacket* pkt)
{
    while (p->state) {
        pthread_mutex_lock(&p->mtx);
        if (q->count < PKTQ_MAX) {
            q->buf[(q->head + q->count) % PKTQ_MAX] = pkt;
            q->count++;
            pthread_mutex_unlock(&p->mtx);
            return;
        }
        pthread_mutex_unlock(&p->mtx);
        usleep(8000);
    }
    av_packet_free(&pkt);
}

static AVPacket* q_pop(Player* p, PktQ* q)
{
    pthread_mutex_lock(&p->mtx);
    AVPacket* pkt = NULL;
    if (q->count > 0) {
        pkt = q->buf[q->head];
        q->head = (q->head + 1) % PKTQ_MAX;
        q->count--;
    }
    pthread_mutex_unlock(&p->mtx);
    return pkt;
}

static int q_ended(Player* p, PktQ* q)
{
    pthread_mutex_lock(&p->mtx);
    int e = q->eof && q->count == 0;
    pthread_mutex_unlock(&p->mtx);
    return e;
}

static void q_mark_eof(Player* p)
{
    pthread_mutex_lock(&p->mtx);
    p->vq.eof = 1;
    p->aq.eof = 1;
    pthread_mutex_unlock(&p->mtx);
}

/* ---------------- time helpers ---------------- */
static double frame_sec(AVFrame* f, AVRational tb)
{
    int64_t pts = f->best_effort_timestamp;
    if (pts == AV_NOPTS_VALUE) pts = f->pts;
    if (pts == AV_NOPTS_VALUE || tb.den <= 0) return -1.0;
    return (double)pts * (double)tb.num / (double)tb.den;
}

static double stream_start_sec(AVFormatContext* fmt, int idx)
{
    if (idx < 0 || (unsigned)idx >= fmt->nb_streams) return -1.0;
    AVStream* st = fmt->streams[idx];
    if (st->start_time != AV_NOPTS_VALUE && st->time_base.den > 0)
        return (double)st->start_time * st->time_base.num / st->time_base.den;
    return -1.0;
}

static void stream_label(AVStream* st, char* out, int cap)
{
    const char* title = NULL;
    const char* lang = NULL;
    if (st->metadata) {
        AVDictionaryEntry* e = av_dict_get(st->metadata, "title", NULL, 0);
        if (e) title = e->value;
        e = av_dict_get(st->metadata, "language", NULL, 0);
        if (e) lang = e->value;
    }
    if (title && *title) snprintf(out, cap, "%s", title);
    else if (lang && *lang && strcasecmp(lang, "und") != 0) snprintf(out, cap, "%s", lang);
    else snprintf(out, cap, "#%d", st->index);
}

/* ---------------- hardware decode (NVDEC) ---------------- */
static AVBufferRef* hwdev_get(void)
{
    if (g_hwdev_tried) return g_hwdev;
    g_hwdev_tried = 1;
    AVBufferRef* ref = NULL;
    int rc = av_hwdevice_ctx_create(&ref, AV_HWDEVICE_TYPE_NVTEGRA, NULL, NULL, 0);
    mlog("nvtegra hwdevice rc=%d ref=%p", rc, (void*)ref);
    if (rc < 0 || !ref) { if (ref) av_buffer_unref(&ref); g_hwdev = NULL; return NULL; }
    g_hwdev = ref;
    return g_hwdev;
}

int player_hw_active(Player* p) { return p ? p->hw_ok : 0; }

/* ---------------- PiP output ---------------- */
void player_set_pip(int on, int w, int h)
{
    if (on) {
        if (w < 16) w = 16;
        if (h < 16) h = 16;
        if (!g_pip_buf || g_pip_w != w || g_pip_h != h) {
            free(g_pip_buf);
            g_pip_buf = (unsigned char*)malloc((size_t)w * (size_t)h * 4);
            g_pip_w = w; g_pip_h = h;
        }
        g_pip_ready = 0;
        g_pip_on = 1;
        g_view_w = w; g_view_h = h;
    } else {
        g_pip_on = 0;
        g_pip_ready = 0;
        g_view_w = GFX_W; g_view_h = GFX_H;
    }
    g_frame_shown = 0;
    mlog("player pip=%d %dx%d", g_pip_on, g_view_w, g_view_h);
}

int player_pip_on(void) { return g_pip_on; }

int player_pip_frame(const unsigned char** rgba, int* w, int* h)
{
    if (!g_pip_on || !g_pip_buf || !g_pip_ready) return 0;
    if (rgba) *rgba = g_pip_buf;
    if (w) *w = g_pip_w;
    if (h) *h = g_pip_h;
    return 1;
}

int player_has_frame(void) { return g_frame_shown; }
unsigned player_pip_seq(void) { return g_pip_seq; }

void player_set_aspect(int mode)
{
    if (mode < 0 || mode > 4) mode = 0;
    if (g_aspect != mode) { g_aspect = mode; }
    mlog("aspect=%d", g_aspect);
}

void player_set_speed(double s)
{
    if (s < 0.5) s = 0.5;
    if (s > 2.0) s = 2.0;
    g_speed = s;
    mlog("speed=%.2f", s);
}

void player_set_volume(int volume_pct)
{
    if (volume_pct < 0) volume_pct = 0;
    if (volume_pct > 100) volume_pct = 100;
    g_vol = volume_pct;
    audio_set_volume((float)volume_pct / 100.0f);
}

/* ---------------- audio tempo (libavfilter atempo) ---------------- */
typedef struct {
    AVFilterGraph* g;
    AVFilterContext* src;
    AVFilterContext* sink;
    double speed;
    int64_t pts;
    int inited;
} Tempo;

static void tempo_free(Tempo* t)
{
    if (t->g) avfilter_graph_free(&t->g);
    t->g = NULL; t->src = NULL; t->sink = NULL; t->inited = 0; t->pts = 0;
}

static int tempo_build(Tempo* t, double speed)
{
    tempo_free(t);
    t->g = avfilter_graph_alloc();
    if (!t->g) return -1;
    char args[160];
    snprintf(args, sizeof(args),
             "time_base=1/48000:sample_rate=48000:sample_fmt=s16:channel_layout=stereo");
    if (avfilter_graph_create_filter(&t->src, avfilter_get_by_name("abuffer"), "in", args, NULL, t->g) < 0)
        goto fail;
    if (avfilter_graph_create_filter(&t->sink, avfilter_get_by_name("abuffersink"), "out", NULL, NULL, t->g) < 0)
        goto fail;
    AVFilterContext* f = NULL;
    char opt[48];
    snprintf(opt, sizeof(opt), "tempo=%.4f", speed);
    if (avfilter_graph_create_filter(&f, avfilter_get_by_name("atempo"), "t", opt, NULL, t->g) < 0)
        goto fail;
    if (avfilter_link(t->src, 0, f, 0) < 0) goto fail;
    if (avfilter_link(f, 0, t->sink, 0) < 0) goto fail;
    if (avfilter_graph_config(t->g, NULL) < 0) goto fail;
    t->speed = speed;
    t->pts = 0;
    t->inited = 1;
    mlog("tempo: graph ok speed=%.2f", speed);
    return 0;
fail:
    mlog("tempo: graph build FAIL speed=%.2f", speed);
    tempo_free(t);
    return -1;
}

static void audio_out_s16(Player* p, Tempo* t, int16_t* buf, int frames)
{
    (void)p;
    if (fabs(g_speed - 1.0) < 0.005) {
        if (t->inited) tempo_free(t);
        audio_push(buf, frames);
        return;
    }
    if (!t->inited || fabs(t->speed - g_speed) > 0.001) {
        if (tempo_build(t, g_speed) != 0) { audio_push(buf, frames); return; }
    }
    AVFrame* in = av_frame_alloc();
    AVFrame* of = av_frame_alloc();
    if (!in || !of) { if (in) av_frame_free(&in); if (of) av_frame_free(&of); audio_push(buf, frames); return; }
    in->nb_samples = frames;
    in->format = AV_SAMPLE_FMT_S16;
    in->sample_rate = 48000;
    av_channel_layout_default(&in->ch_layout, 2);
    in->pts = t->pts;
    t->pts += frames;
    in->data[0] = (uint8_t*)buf;
    in->linesize[0] = frames * 4;
    in->extended_data[0] = in->data[0];
    int rc = av_buffersrc_add_frame_flags(t->src, in, AV_BUFFERSRC_FLAG_KEEP_REF);
    if (rc < 0) {
        mlog("tempo: add_frame rc=%d", rc);
        tempo_free(t);
        audio_push(buf, frames);
    } else {
        while (av_buffersink_get_frame(t->sink, of) == 0) {
            if (of->nb_samples > 0 && of->data[0])
                audio_push((const int16_t*)of->data[0], of->nb_samples);
            av_frame_unref(of);
        }
    }
    av_frame_free(&in);
    av_frame_free(&of);
}

/* ---------------- subtitle packet extraction ---------------- */
static int sub_supported_codec(int codec_id)
{
    switch (codec_id) {
        case AV_CODEC_ID_ASS:
        case AV_CODEC_ID_SSA:
        case AV_CODEC_ID_SUBRIP:
        case AV_CODEC_ID_TEXT:
        case AV_CODEC_ID_MOV_TEXT:
        case AV_CODEC_ID_WEBVTT:
            return 1;
        default: return 0;
    }
}

static void feed_sub_packet(Player* p, AVPacket* pkt, const SubTrackInfo* st)
{
    AVRational tb = p->fmt->streams[st->stream_idx]->time_base;
    double start = (pkt->pts != AV_NOPTS_VALUE) ? (double)pkt->pts * tb.num / tb.den : -1.0;
    double dur = (pkt->duration > 0) ? (double)pkt->duration * tb.num / tb.den : 3.0;
    if (start < 0) return;
    double end = start + (dur > 0.1 ? dur : 3.0);
    const uint8_t* data = pkt->data;
    int size = pkt->size;
    if (!data || size <= 0) return;
    if (st->codec_id == AV_CODEC_ID_ASS || st->codec_id == AV_CODEC_ID_SSA) {
        /* Matroska ASS block: ReadOrder,Layer,Style,Name,MarginL,MarginR,MarginV,Effect,Text
         * (or already a Dialogue line); take the text after the 8th comma */
        char text[2048];
        int n = size < (int)sizeof(text) - 1 ? size : (int)sizeof(text) - 1;
        memcpy(text, data, (size_t)n);
        text[n] = 0;
        if (strncasecmp(text, "Dialogue:", 9) == 0) {
            subs_add_dialogue(text);
            return;
        }
        const char* q = text;
        for (int i = 0; i < 8; i++) {
            const char* c = strchr(q, ',');
            if (!c) break;
            q = c + 1;
        }
        subs_add_plain(start, end, q);
    } else if (st->codec_id == AV_CODEC_ID_MOV_TEXT && size > 2) {
        int len = (data[0] << 8) | data[1];
        if (len > size - 2) len = size - 2;
        char text[2048];
        if (len > (int)sizeof(text) - 1) len = (int)sizeof(text) - 1;
        memcpy(text, data + 2, (size_t)len);
        text[len] = 0;
        subs_add_plain(start, end, text);
    } else {
        char text[2048];
        int n = size < (int)sizeof(text) - 1 ? size : (int)sizeof(text) - 1;
        memcpy(text, data, (size_t)n);
        text[n] = 0;
        subs_add_plain(start, end, text);
    }
}

/* ---------------- demux thread ---------------- */
static void* demux_thread(void* arg)
{
    Player* p = (Player*)arg;
    AVPacket* pkt = av_packet_alloc();
    int errs = 0;
    int sub_applied = -2;

    while (p->state) {
        if (p->sub_sel != sub_applied) {
            sub_applied = p->sub_sel;
            if (!g_sub_external) {
                if (sub_applied >= 0 && sub_applied < p->nsubs && p->subs[sub_applied].supported)
                    subs_begin_stream(p->subs[sub_applied].label);
                else
                    subs_reset();
            }
        }
        if (p->seek_req) {
            double t = p->seek_sec;
            int rc = av_seek_frame(p->fmt, -1, (int64_t)(t * (double)AV_TIME_BASE), AVSEEK_FLAG_BACKWARD);
            q_flush(p, &p->vq);
            q_flush(p, &p->aq);
            audio_flush();
            if (!g_sub_external) subs_reset();
            pthread_mutex_lock(&p->mtx);
            p->gen++;
            p->abase = p->astart;
            p->vbase = p->vstart;
            p->apts_ready = 0;
            p->video_pts = 0;
            p->seek_req = 0;
            pthread_mutex_unlock(&p->mtx);
            mlog("seek done rc=%d t=%.1f", rc, t);
            errs = 0;
            continue;
        }

        if (!pkt) pkt = av_packet_alloc();
        int ret = av_read_frame(p->fmt, pkt);
        if (ret < 0) {
            if (ret == AVERROR_EOF) q_mark_eof(p);
            else if (++errs > 30) { q_mark_eof(p); mlog("demux too many errors rc=%d", ret); }
            usleep(40000);
            continue;
        }
        errs = 0;
        int si = pkt->stream_index;
        if ((unsigned)si == (unsigned)p->vstream && p->have_video) {
            if (g_video_hidden) {
                /* audio-only mode: drop video packets so audio keeps flowing */
                av_packet_unref(pkt);
                continue;
            }
            q_push(p, &p->vq, pkt);
            pkt = NULL;
        } else if ((unsigned)si == (unsigned)p->astream && p->have_audio) {
            q_push(p, &p->aq, pkt);
            pkt = NULL;
        } else {
            /* subtitle streams: feed the selected text track */
            int is_sub = 0;
            for (int i = 0; i < p->nsubs; i++) {
                if (p->subs[i].stream_idx == si) {
                    is_sub = 1;
                    if (!g_sub_external && sub_applied == i && p->subs[i].supported)
                        feed_sub_packet(p, pkt, &p->subs[i]);
                    break;
                }
            }
            (void)is_sub;
            av_packet_unref(pkt);
        }
    }
    if (pkt) av_packet_free(&pkt);
    return NULL;
}

/* ---------------- audio thread ---------------- */
static void gate_audio(Player* p)
{
    int spins = 0;
    while (p->state && !p->paused && spins < 400) {
        double ap, vp; int ready;
        pthread_mutex_lock(&p->mtx);
        ready = p->apts_ready; ap = p->audio_pts; vp = p->video_pts;
        pthread_mutex_unlock(&p->mtx);
        if (!ready || ap - vp <= 0.70 * g_speed) break;
        usleep(10000);
        spins++;
    }
}

static void* audio_thread(void* arg)
{
    Player* p = (Player*)arg;
    Tempo tempo;
    memset(&tempo, 0, sizeof(tempo));
    while (p->state) {
        int g;
        pthread_mutex_lock(&p->mtx); g = p->gen; pthread_mutex_unlock(&p->mtx);
        if (g != p->agen) {
            p->agen = g;
            if (p->actx) avcodec_flush_buffers(p->actx);
            tempo_free(&tempo);
        }
        if (p->paused) { usleep(20000); continue; }

        AVPacket* pkt = q_pop(p, &p->aq);
        if (!pkt) { usleep(8000); continue; }

        if (avcodec_send_packet(p->actx, pkt) == 0) {
            while (avcodec_receive_frame(p->actx, p->aframe) == 0) {
                AVRational tb = p->fmt->streams[p->astream]->time_base;
                double ap = frame_sec(p->aframe, tb);
                if (p->abase < 0 && ap >= 0) {
                    pthread_mutex_lock(&p->mtx); p->abase = ap; pthread_mutex_unlock(&p->mtx);
                }
                int out = swr_convert(p->swr, (uint8_t*[]){ (uint8_t*)p->abuf, NULL },
                                      p->abuf_cap,
                                      (const uint8_t**)p->aframe->data, p->aframe->nb_samples);
                if (out > 0) audio_out_s16(p, &tempo, p->abuf, out);
                if (ap >= 0) {
                    pthread_mutex_lock(&p->mtx);
                    p->audio_pts = ap - (p->abase < 0 ? 0 : p->abase);
                    p->apts_ready = 1;
                    pthread_mutex_unlock(&p->mtx);
                }
                av_frame_unref(p->aframe);
            }
        }
        av_packet_free(&pkt);
        gate_audio(p);
    }
    tempo_free(&tempo);
    return NULL;
}

/* ---------------- video output ---------------- */
static void ensure_sws(Player* p, int srcw, int srch, int fmt, int sar_num, int sar_den,
                       int cw, int ch, int dw, int dh, int ox, int oy)
{
    if (p->sws && p->sw_w == cw && p->sw_h == ch && p->sw_fmt == fmt &&
        p->sw_dw == dw && p->sw_dh == dh && p->sw_ox == ox && p->sw_oy == oy &&
        p->sw_sar_num == sar_num && p->sw_sar_den == sar_den) return;
    if (p->sws) { sws_freeContext(p->sws); p->sws = NULL; }
    p->sws = sws_getContext(cw, ch, (enum AVPixelFormat)fmt, dw, dh, AV_PIX_FMT_RGBA,
                            SWS_FAST_BILINEAR, NULL, NULL, NULL);
    p->sw_w = cw; p->sw_h = ch; p->sw_fmt = fmt;
    p->sw_dw = dw; p->sw_dh = dh; p->sw_ox = ox; p->sw_oy = oy;
    p->sw_sar_num = sar_num; p->sw_sar_den = sar_den;
    p->rect_dirty = 1;
    mlog("sws: %dx%d fmt=%d -> %dx%d @(%d,%d) RGBA aspect=%d%s",
         cw, ch, fmt, dw, dh, ox, oy, g_aspect, g_pip_on ? " [pip]" : "");
}

static void draw_frame(Player* p, AVFrame* f, int fmt)
{
    int64_t t0 = av_gettime_relative();
    int VW = g_view_w, VH = g_view_h;
    int srcw = f->width, srch = f->height;
    int sar_num = 1, sar_den = 1;
    AVRational sar = p->fmt->streams[p->vstream]->sample_aspect_ratio;
    if (sar.num <= 0 || sar.den <= 0) sar = f->sample_aspect_ratio;
    if (sar.num > 0 && sar.den > 0) { sar_num = sar.num; sar_den = sar.den; }
    if (sar_num == sar_den) { sar_num = 1; sar_den = 1; }

    int cw = srcw, ch = srch, cx = 0, cy = 0;
    int dw = VW, dh = VH, ox = 0, oy = 0;
    double da = (double)srcw * sar_num / (double)sar_den / (double)srch;

    if (g_pip_on) {
        if (da > (double)VW / VH) { dw = VW; dh = (int)lround(VW / da); }
        else { dh = VH; dw = (int)lround(VH * da); }
        if (dw < 2) dw = 2;
        if (dh < 2) dh = 2;
        if (dw > VW) dw = VW;
        if (dh > VH) dh = VH;
        ox = (VW - dw) / 2; oy = (VH - dh) / 2;
    } else {
        switch (g_aspect) {
        case 1: { /* fill: crop source to the screen aspect */
            double ta = (double)VW / VH;
            if (da > ta) {
                cw = (int)((double)srch * ta / ((double)sar_num / sar_den)) & ~1;
                if (cw < 2) cw = 2;
                if (cw > srcw) cw = srcw;
                cx = ((srcw - cw) / 2) & ~1;
            } else if (da < ta) {
                ch = (int)((double)srcw * ((double)sar_num / sar_den) / ta) & ~1;
                if (ch < 2) ch = 2;
                if (ch > srch) ch = srch;
                cy = ((srch - ch) / 2) & ~1;
            }
            break;
        }
        case 4: /* 4:3 box centered (stretch source into it) */
            dh = VH;
            dw = (VH * 4 / 3) & ~1;
            ox = (VW - dw) / 2; oy = 0;
            break;
        case 2: /* stretch */
        case 3: /* 16:9 == full screen */
            break;
        default: { /* keep */
            if (da > (double)VW / VH) { dw = VW & ~1; dh = (int)lround(VW / da) & ~1; }
            else { dh = VH & ~1; dw = (int)lround(VH * da) & ~1; }
            if (dw < 2) dw = 2;
            if (dh < 2) dh = 2;
            if (dw > VW) dw = VW & ~1;
            if (dh > VH) dh = VH & ~1;
            ox = (VW - dw) / 2; oy = (VH - dh) / 2;
            break;
        }
        }
    }

    /* for SAR != 1 the display aspect used above already accounts for it, but
     * sws gets the raw cw x ch -> dw x dh mapping; keep it simple (SAR is 1 for
     * practically all local files). */
    ensure_sws(p, srcw, srch, fmt, sar_num, sar_den, cw, ch, dw, dh, ox, oy);

    const uint8_t* sdata[4] = { f->data[0], f->data[1], f->data[2], f->data[3] };
    int sls[4] = { f->linesize[0], f->linesize[1], f->linesize[2], f->linesize[3] };
    if (cx > 0 || cy > 0) {
        sdata[0] += (size_t)cy * sls[0] + (size_t)cx;
        if (fmt == AV_PIX_FMT_NV12 || fmt == AV_PIX_FMT_NV21) {
            sdata[1] += (size_t)(cy / 2) * sls[1] + (size_t)(cx & ~1);
        } else {
            if (sdata[1]) sdata[1] += (size_t)(cy / 2) * sls[1] + (size_t)(cx / 2);
            if (sdata[2]) sdata[2] += (size_t)(cy / 2) * sls[2] + (size_t)(cx / 2);
        }
    }

    int has_bars = (ox > 0 || oy > 0 || dw < VW || dh < VH);
    int64_t t1 = av_gettime_relative();
    int64_t t2 = t1, t3 = t1;

    if (g_pip_on) {
        if (!g_pip_buf || g_pip_w != VW || g_pip_h != VH) return;
        uint32_t* buf = (uint32_t*)g_pip_buf;
        uint32_t stride = (uint32_t)VW;
        if (p->rect_dirty || has_bars) {
            memset(g_pip_buf, 0, (size_t)VW * (size_t)VH * 4);
            p->rect_dirty = 0;
        }
        uint8_t* base = (uint8_t*)buf + (size_t)oy * stride * 4 + (size_t)ox * 4;
        uint8_t* dst[4] = { base, NULL, NULL, NULL };
        int dstp[4] = { (int)(stride * 4), 0, 0, 0 };
        sws_scale(p->sws, sdata, sls, 0, ch, dst, dstp);
        t2 = av_gettime_relative();
        g_pip_ready = 1;
        g_pip_seq++;
        t3 = t2;
    } else {
        gfx_begin();
        uint32_t stride = 0;
        uint32_t* buf = gfx_getbuf(&stride);
        if (p->rect_dirty) {
            gfx_clear(0x000000);
            p->rect_dirty = 0;
        } else if (has_bars) {
            gfx_clear(0x000000);   // keep black bars free of stale overlay pixels
        }
        uint8_t* base = (uint8_t*)buf + (size_t)oy * stride * 4 + (size_t)ox * 4;
        uint8_t* dst[4] = { base, NULL, NULL, NULL };
        int dstp[4] = { (int)(stride * 4), 0, 0, 0 };
        sws_scale(p->sws, sdata, sls, 0, ch, dst, dstp);
        t2 = av_gettime_relative();
        /* save the clean frame (without OSD) for paused repaint */
        if (!g_last_frame) g_last_frame = (uint32_t*)malloc((size_t)GFX_W * GFX_H * 4);
        if (g_last_frame) {
            for (int y = 0; y < GFX_H; y++)
                memcpy(g_last_frame + (size_t)y * GFX_W, buf + (size_t)y * stride, (size_t)GFX_W * 4);
        }
        if (g_overlay) g_overlay();
        t3 = av_gettime_relative();
        gfx_present();
        g_frame_shown = 1;
    }
    int64_t t4 = av_gettime_relative();
    p->sws_us += (unsigned long long)(t2 - t1);
    p->ovl_us += (unsigned long long)(t3 - t2);
    p->pres_us += (unsigned long long)(t4 - t3);
    p->beg_us += (unsigned long long)(t1 - t0);
    p->timing_n++;
}

void player_repaint(void)
{
    if (!g_last_frame || g_pip_on) return;
    gfx_begin();
    uint32_t stride = 0;
    uint32_t* buf = gfx_getbuf(&stride);
    for (int y = 0; y < GFX_H; y++)
        memcpy(buf + (size_t)y * stride, g_last_frame + (size_t)y * GFX_W, (size_t)GFX_W * 4);
    if (g_overlay) g_overlay();
    gfx_present();
}

/* ---------------- frame -> CPU ---------------- */
static AVFrame* cpu_frame(Player* p, AVFrame* src, int* fmt)
{
    *fmt = src->format;
    if (src->format != AV_PIX_FMT_NVTEGRA) return src;
    p->hw_ok = 1;
    if (p->xfer_mode == 0) {
        int rc = av_hwframe_transfer_data(p->xframe, src, 0);
        if (rc >= 0 && p->xframe->data[0]) {
            p->xfer_mode = 1;
            mlog("nvtegra: hwframe_transfer ok fmt=%s", av_get_pix_fmt_name(p->xframe->format));
        } else {
            p->xfer_mode = 2;
            mlog("nvtegra: hwframe_transfer rc=%d -> read NV12 map directly", rc);
        }
    }
    if (p->xfer_mode == 1) {
        if (av_hwframe_transfer_data(p->xframe, src, 0) < 0) return NULL;
        *fmt = p->xframe->format;
        return p->xframe;
    }
    *fmt = AV_PIX_FMT_NV12;
    return src;
}

static void log_stats(Player* p)
{
    double now = av_gettime_relative() / 1000000.0;
    if (p->stat_t <= 0) { p->stat_t = now; p->stat_shown = p->frames_shown; return; }
    double dt = now - p->stat_t;
    if (dt < 3.0) return;
    int vq, aq;
    pthread_mutex_lock(&p->mtx); vq = p->vq.count; aq = p->aq.count; pthread_mutex_unlock(&p->mtx);
    mlog("play fps=%.1f drop=%u vq=%d aq=%d abuf=%dms pos=%.1f hw=%d xfer=%d sp=%.2f | beg=%.1f sws=%.1f ovl=%.1f pres=%.1f ms/f",
         (double)(p->frames_shown - p->stat_shown) / dt, p->frames_dropped,
         vq, aq, audio_buffered_ms(), p->position_sec, p->hw_ok, p->xfer_mode, g_speed,
         p->timing_n ? (double)p->beg_us / p->timing_n / 1000.0 : 0.0,
         p->timing_n ? (double)p->sws_us / p->timing_n / 1000.0 : 0.0,
         p->timing_n ? (double)p->ovl_us / p->timing_n / 1000.0 : 0.0,
         p->timing_n ? (double)p->pres_us / p->timing_n / 1000.0 : 0.0);
    p->sws_us = p->beg_us = p->pres_us = p->ovl_us = 0; p->timing_n = 0;
    p->stat_t = now; p->stat_shown = p->frames_shown;
}

static void present_frame(Player* p, int dur_us)
{
    int fmt = 0;
    AVFrame* f = cpu_frame(p, p->vframe, &fmt);
    if (!f || !f->data[0] || f->width <= 0) { p->hw_err++; return; }
    p->vwidth = f->width;
    p->vheight = f->height;

    AVRational tb = p->fmt->streams[p->vstream]->time_base;
    double v = frame_sec(p->vframe, tb);
    if (v >= 0) {
        if (p->vbase < 0) { pthread_mutex_lock(&p->mtx); p->vbase = v; pthread_mutex_unlock(&p->mtx); }
        p->position_sec = v;
    }
    double vr = (v >= 0 && p->vbase >= 0) ? v - p->vbase : -1.0;

    long wait_us = dur_us;
    int drop = 0;
    if (!p->paused && p->have_audio && audio_running()) {
        int ready; double ap;
        pthread_mutex_lock(&p->mtx);
        ready = p->apts_ready; ap = p->audio_pts;
        pthread_mutex_unlock(&p->mtx);
        if (ready && vr >= 0) {
            double aclk = ap - (audio_latency_ms() / 1000.0) * g_speed;
            double d = vr - aclk;
            if (d < -0.12) drop = 1;
            else wait_us = (d > 0.005) ? (long)(d * 1000000.0 / g_speed) : 0;
        }
    }
    if (drop) { p->frames_dropped++; return; }

    pthread_mutex_lock(&p->mtx);
    p->video_pts = (vr >= 0) ? vr : (p->video_pts + dur_us / 1000000.0);
    p->vframe_ready = 1;
    pthread_mutex_unlock(&p->mtx);

    if (!p->paused) {
        if (wait_us > 100000) wait_us = 100000;
        while (wait_us > 0 && p->state && !p->paused) {
            long s = wait_us > 15000 ? 15000 : wait_us;
            usleep((unsigned)s);
            wait_us -= s;
        }
    }
    if (!p->state) return;

    draw_frame(p, f, fmt);
    p->frames_shown++;
    p->hw_err = 0;
    log_stats(p);
}

/* ---------------- open / close ---------------- */
static int open_decoder_stream(Player* p, int idx, int is_video)
{
    AVStream* st = p->fmt->streams[idx];
    const AVCodec* dec = avcodec_find_decoder(st->codecpar->codec_id);
    if (!dec) return -1;
    int try_hw = (is_video && g_hw_mode != 2 && hwdev_get()) ? 1 : 0;

    for (int attempt = 0; attempt < (try_hw ? 2 : 1); attempt++) {
        int use_hw = (attempt == 0 && try_hw);
        AVCodecContext* ctx = avcodec_alloc_context3(dec);
        if (!ctx) return -1;
        if (avcodec_parameters_to_context(ctx, st->codecpar) < 0) { avcodec_free_context(&ctx); return -1; }
        ctx->pkt_timebase = st->time_base;
        if (is_video) {
            ctx->thread_count = 4;
            ctx->thread_type = FF_THREAD_FRAME | FF_THREAD_SLICE;
            if (use_hw) {
                ctx->hw_device_ctx = av_buffer_ref(hwdev_get());
                p->hwdec = ctx->hw_device_ctx ? 1 : 0;
            }
        }
        int rc = avcodec_open2(ctx, dec, NULL);
        if (rc >= 0) {
            if (is_video) {
                p->vctx = ctx; p->vstream = idx;
                mlog("video opened codec=%s pixfmt=%d hw=%d", dec->name, (int)ctx->pix_fmt, p->hwdec);
            } else {
                p->actx = ctx; p->astream = idx;
            }
            return 0;
        }
        char e[128]; av_strerror(rc, e, sizeof(e));
        mlog("avcodec_open2 fail(%s): %s id=%d hw=%d", is_video ? "video" : "audio", e,
             (int)st->codecpar->codec_id, use_hw);
        avcodec_free_context(&ctx);
        if (is_video && use_hw) { p->hwdec = 0; mlog("hwdec open failed -> retry software"); continue; }
        return -1;
    }
    return -1;
}

int player_open(Player* p, const char* path, double start_sec, int paused, int hw_mode)
{
    memset(p, 0, sizeof(*p));
    p->vstream = p->astream = -1;
    p->sub_sel = -1;
    pthread_mutex_init(&p->mtx, NULL);
    g_hw_mode = hw_mode;
    g_cancel = 0;
    g_sub_external = 0;
    g_frame_shown = 0;
    subs_reset();
    long t_open = (long)(av_gettime_relative() / 1000);

    char target[PATH_LEN + 16];
    if (strncmp(path, "file:", 5) == 0) snprintf(target, sizeof(target), "%s", path);
    else snprintf(target, sizeof(target), "file:%s", path);

    p->fmt = avformat_alloc_context();
    if (!p->fmt) return -1;
    p->fmt->interrupt_callback.callback = interrupt_cb;
    int oret = avformat_open_input(&p->fmt, target, NULL, NULL);
    if (oret < 0) {
        char e[128]; av_strerror(oret, e, sizeof(e));
        mlog("avformat_open_input fail: %s (%s)", e, path);
        if (p->fmt) avformat_close_input(&p->fmt);
        return -1;
    }
    mlog("player_open: avformat_open took %ldms", (long)(av_gettime_relative() / 1000) - t_open);
    if (avformat_find_stream_info(p->fmt, NULL) < 0) {
        mlog("player_open: find_stream_info FAIL");
        avformat_close_input(&p->fmt);
        return -1;
    }

    p->vstart = -1; p->astart = -1;
    int aud_total = 0;
    p->natracks = 0;
    p->nsubs = 0;
    for (unsigned i = 0; i < p->fmt->nb_streams; i++) {
        AVStream* st = p->fmt->streams[i];
        enum AVMediaType t = st->codecpar->codec_type;
        if (t == AVMEDIA_TYPE_AUDIO) {
            if (p->natracks < PL_MAX_AUDIO) {
                AudioTrackInfo* at = &p->atracks[p->natracks];
                at->stream_idx = (int)i;
                stream_label(st, at->label, sizeof(at->label));
                const char* cn = "audio";
                const AVCodec* dc = avcodec_find_decoder(st->codecpar->codec_id);
                if (dc && dc->name) cn = dc->name;
                snprintf(at->codec, sizeof(at->codec), "%s", cn);
                p->natracks++;
            }
            aud_total++;
        } else if (t == AVMEDIA_TYPE_SUBTITLE) {
            if (p->nsubs < PL_MAX_SUB) {
                SubTrackInfo* s = &p->subs[p->nsubs];
                s->stream_idx = (int)i;
                s->codec_id = st->codecpar->codec_id;
                s->supported = sub_supported_codec(s->codec_id);
                stream_label(st, s->label, sizeof(s->label));
                const char* cn = "sub";
                const AVCodec* dc = avcodec_find_decoder(st->codecpar->codec_id);
                if (dc && dc->name) cn = dc->name;
                snprintf(s->codec, sizeof(s->codec), "%s", cn);
                p->nsubs++;
            }
        }
    }
    p->astream_n = aud_total;
    p->astream_sel = (g_audio_sel < aud_total) ? g_audio_sel : 0;

    {
        int aud_seen = 0;
        for (unsigned i = 0; i < p->fmt->nb_streams; i++) {
            AVStream* st = p->fmt->streams[i];
            enum AVMediaType t = st->codecpar->codec_type;
            if (t == AVMEDIA_TYPE_VIDEO && p->vstream < 0) {
                if (open_decoder_stream(p, (int)i, 1) == 0) {
                    p->have_video = true;
                    p->vstart = stream_start_sec(p->fmt, (int)i);
                }
            }
            if (t == AVMEDIA_TYPE_AUDIO) {
                int ord = aud_seen++;
                if (ord == p->astream_sel && p->astream < 0) {
                    if (open_decoder_stream(p, (int)i, 0) == 0) {
                        p->have_audio = true;
                        p->astart = stream_start_sec(p->fmt, (int)i);
                    }
                }
            }
        }
    }
    mlog("tracks: audio=%d sel=%d sub=%d video=%d", p->natracks, p->astream_sel, p->nsubs, p->have_video);
    if (!p->have_video && !p->have_audio) {
        mlog("player_open: no playable stream");
        avformat_close_input(&p->fmt);
        return -1;
    }
    p->vbase = p->vstart;
    p->abase = p->astart;
    p->xframe = av_frame_alloc();
    p->vframe = av_frame_alloc();
    p->aframe = av_frame_alloc();

    if (p->have_audio) {
        AVChannelLayout outl = AV_CHANNEL_LAYOUT_STEREO;
        int err = swr_alloc_set_opts2(&p->swr, &outl, AV_SAMPLE_FMT_S16, 48000,
                    &p->actx->ch_layout, p->actx->sample_fmt, p->actx->sample_rate, 0, NULL);
        if (err || swr_init(p->swr) < 0) {
            if (p->swr) swr_free(&p->swr);
            p->have_audio = false;
        } else {
            p->abuf_cap = 61440;
            p->abuf = (int16_t*)malloc((size_t)p->abuf_cap * 2 * sizeof(int16_t));
            if (!p->abuf) p->have_audio = false;
        }
    }

    if (p->fmt->duration > 0) p->duration_sec = (double)p->fmt->duration / (double)AV_TIME_BASE;
    else p->duration_sec = 0.0;
    p->is_live = (p->duration_sec <= 0.5);

    if (start_sec > 0.5) {
        int64_t ts = (int64_t)(start_sec * (double)AV_TIME_BASE);
        int sret = av_seek_frame(p->fmt, -1, ts, AVSEEK_FLAG_BACKWARD);
        mlog("player_open: resume seek %.1fs rc=%d", start_sec, sret);
        p->position_sec = start_sec;
    }
    p->paused = paused ? 1 : 0;
    audio_flush();
    player_set_volume(g_vol);
    if (paused) audio_pause(); else audio_resume();

    p->state = 1;
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 512 * 1024);
    pthread_t ta = 0, td = 0;
    if (p->have_audio && pthread_create(&ta, &at, audio_thread, p) == 0) p->ath = ta;
    if (p->have_audio && !p->ath) p->state = 0;
    if (p->state && pthread_create(&td, &at, demux_thread, p) == 0) p->dth = td;
    if (!p->dth) p->state = 0;
    pthread_attr_destroy(&at);

    mlog("open ok: video=%d audio=%d hwdec=%d live=%d dur=%.1f paused=%d threads=%d",
         p->have_video, p->have_audio, p->hwdec, p->is_live, p->duration_sec, paused, p->state);
    if (!p->state) return -1;
    return 0;
}

int player_step(Player* p)
{
    if (!p || !p->fmt) return 1;
    if (g_video_hidden && p->have_video) {
        /* audio-only mode (page != player): never block the UI thread; keep the
         * audio clock fed into the gate/UI position so gate_audio does not stall */
        if (p->paused) { usleep(20000); return 0; }
        int ready; double ap, lat;
        lat = (audio_latency_ms() / 1000.0) * g_speed;
        pthread_mutex_lock(&p->mtx);
        ready = p->apts_ready;
        ap = p->audio_pts;
        if (ready) {
            /* gate_audio throttles on (audio_pts - video_pts): feed it the
             * audible position so the ring stays ~0.7s; setting it to audio_pts
             * disabled the gate and made the ring free-run (audio fast-forward) */
            p->video_pts = ap - lat;
            p->vbase = p->vstart;
            p->vframe_ready = 1;
        }
        pthread_mutex_unlock(&p->mtx);
        if (ready) {
            double v = ap - lat;
            if (v > 0.0) p->position_sec = v;
        }
        if (p->have_audio) {
            if (q_ended(p, &p->aq)) {
                if (audio_running() && audio_buffered_ms() > 120) { usleep(10000); return 0; }
                return 1;
            }
        } else if (q_ended(p, &p->vq)) {
            return 1;
        }
        if (p->seek_req) { usleep(5000); return 0; }
        usleep(8000);
        return 0;
    }
    if (!p->have_video) {
        if (q_ended(p, &p->vq) && q_ended(p, &p->aq)) {
            if (p->have_audio && audio_running() && audio_buffered_ms() > 120 && !p->paused) { usleep(10000); return 0; }
            return 1;
        }
        usleep(30000);
        return 0;
    }
    int g;
    pthread_mutex_lock(&p->mtx); g = p->gen; pthread_mutex_unlock(&p->mtx);
    if (p->paused) {
        if (p->seek_req) { usleep(5000); return 0; }
        if (g == p->vgen && p->vframe_ready) { usleep(20000); return 0; }
    }
    if (g != p->vgen) {
        p->vgen = g;
        if (p->vctx) avcodec_flush_buffers(p->vctx);
        p->xfer_mode = 0;
        pthread_mutex_lock(&p->mtx);
        p->vbase = p->vstart;
        p->video_pts = 0;
        p->vframe_ready = 0;
        pthread_mutex_unlock(&p->mtx);
        p->hw_err = 0;
    }

    AVPacket* pkt = q_pop(p, &p->vq);
    if (!pkt) {
        if (q_ended(p, &p->vq)) {
            if (p->have_audio && audio_running() && audio_buffered_ms() > 120 && !p->paused) {
                usleep(10000);
                return 0;
            }
            mlog("video stream end shown=%u", p->frames_shown);
            return 1;
        }
        usleep(6000);
        return 0;
    }

    int dur_us = 33000;
    AVStream* vst = p->fmt->streams[p->vstream];
    if (pkt->duration > 0 && vst->time_base.den)
        dur_us = (int)av_rescale_q(pkt->duration, vst->time_base, (AVRational){1, 1000000});
    else {
        AVRational fr = av_guess_frame_rate(p->fmt, vst, NULL);
        if (fr.num > 0) dur_us = (int)(1000000LL * fr.den / fr.num);
    }

    p->v_sent++;
    int ret = avcodec_send_packet(p->vctx, pkt);
    av_packet_free(&pkt);

    if (ret == 0 || ret == AVERROR(EAGAIN)) {
        while (avcodec_receive_frame(p->vctx, p->vframe) == 0) {
            present_frame(p, dur_us);
            av_frame_unref(p->vframe);
            if (p->paused) break;
        }
    }
    if (ret < 0 && ret != AVERROR(EAGAIN) && ret != AVERROR_EOF) p->hw_err++;

    if (p->hwdec && (p->hw_err >= 6 || (!p->vframe_ready && p->v_sent > 40))) {
        mlog("hwdec fallback: err=%d sent=%u got=%d", p->hw_err, p->v_sent, p->vframe_ready);
        return 2;
    }
    return 0;
}

void player_set_paused(Player* p, int on)
{
    if (!p || !p->fmt) return;
    if (on) {
        if (!p->paused) {
            p->paused = 1;
            audio_pause();
            mlog("paused=1");
        }
    } else {
        if (p->paused) {
            p->paused = 0;
            audio_resume();
            mlog("paused=0");
        }
    }
}

int player_is_paused(Player* p) { return p ? p->paused : 1; }

void player_seek(Player* p, double sec)
{
    if (!p || !p->fmt || p->is_live || p->seek_req) return;
    double t = sec;
    if (t < 0) t = 0;
    if (p->duration_sec > 0 && t > p->duration_sec - 0.2) t = p->duration_sec - 0.2;
    if (t < 0) t = 0;
    p->seek_sec = t;
    p->seek_req = 1;
    p->position_sec = t;
    mlog("seek -> %.1f", t);
}

void player_seek_rel(Player* p, double delta)
{
    if (!p || !p->fmt) return;
    player_seek(p, p->position_sec + delta);
}

double player_pos(Player* p) { return p ? p->position_sec : 0.0; }
double player_dur(Player* p) { return p ? p->duration_sec : 0.0; }

double player_audio_pos(Player* p)
{
    if (!p || !p->fmt) return 0.0;
    int ready;
    double ap;
    pthread_mutex_lock(&p->mtx);
    ready = p->apts_ready;
    ap = p->audio_pts;
    pthread_mutex_unlock(&p->mtx);
    double v = ready ? ap - (audio_latency_ms() / 1000.0) * g_speed : p->position_sec;
    if (v < 0.0) v = p->position_sec;
    if (v < 0.0) v = 0.0;
    return v;
}

void player_close(Player* p)
{
    if (!p || !p->fmt) return;
    p->state = 0;
    p->seek_req = 0;
    g_cancel = 1;
    if (p->ath) pthread_join(p->ath, NULL);
    if (p->dth) pthread_join(p->dth, NULL);
    p->ath = p->dth = 0;
    g_cancel = 0;
    audio_pause();
    audio_flush();

    q_flush(p, &p->vq);
    q_flush(p, &p->aq);
    if (p->sws) { sws_freeContext(p->sws); p->sws = NULL; }
    if (p->swr) swr_free(&p->swr);
    if (p->vctx) avcodec_free_context(&p->vctx);
    if (p->actx) avcodec_free_context(&p->actx);
    if (p->fmt) avformat_close_input(&p->fmt);
    if (p->vframe) av_frame_free(&p->vframe);
    if (p->aframe) av_frame_free(&p->aframe);
    if (p->xframe) av_frame_free(&p->xframe);
    if (p->abuf) { free(p->abuf); p->abuf = NULL; }
    pthread_mutex_destroy(&p->mtx);
    mlog("player closed: shown=%u dropped=%u hwdec=%d", p->frames_shown, p->frames_dropped, p->hwdec);
    memset(p, 0, sizeof(*p));
    g_pip_ready = 0;
    g_frame_shown = 0;
}

/* ---------------- tracks ---------------- */
int player_audio_count(Player* p) { return p ? p->natracks : 0; }
const char* player_audio_label(Player* p, int idx)
{
    if (!p || idx < 0 || idx >= p->natracks) return "";
    return p->atracks[idx].label;
}
int player_audio_cur(Player* p) { return p ? p->astream_sel : 0; }
void player_set_audio_sel(int idx) { g_audio_sel = idx < 0 ? 0 : idx; }
int player_audio_sel(void) { return g_audio_sel; }

int player_sub_count(Player* p) { return p ? p->nsubs : 0; }
const char* player_sub_label(Player* p, int idx)
{
    if (!p || idx < 0 || idx >= p->nsubs) return "";
    return p->subs[idx].label;
}
int player_sub_supported(Player* p, int idx)
{
    if (!p || idx < 0 || idx >= p->nsubs) return 0;
    return p->subs[idx].supported;
}
int player_sub_cur(Player* p) { return p ? p->sub_sel : -1; }
void player_set_sub(Player* p, int sel)
{
    if (!p) return;
    if (sel >= p->nsubs) sel = -1;
    p->sub_sel = sel;
}
void player_set_ext_sub(int on) { g_sub_external = on ? 1 : 0; }
int player_sub_is_external(void) { return g_sub_external; }
