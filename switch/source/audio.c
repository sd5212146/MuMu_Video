// MuMuPlayer Switch - audren streaming output.
// Structure follows averne/mpv's ao_hos.c (verified on device by the MuMu TV port):
//   one page-aligned mempool, 8 wavebufs sliced by sample offsets, only Free/Done
//   slots may be re-queued (re-queueing a Queued buffer kills the audren service).
#include "audio.h"
#include "log.h"
#include <switch.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#include <malloc.h>

#define ARATE       48000
#define ACH         2
#define NBUF        8
#define NBUF_SAMP   1024                       // ~21ms per slot
#define SLOT_BYTES  (NBUF_SAMP * ACH * 2)
#define RING_FRAMES (ARATE * 2)                // 2s ring
#define RING_BYTES  (RING_FRAMES * ACH * 2)
#define POOL_BYTES  (((NBUF * SLOT_BYTES) + 0xFFF) & ~0xFFF)

static int      g_run = 0, g_ok = 0;
static volatile float g_vol = 1.0f;
static volatile int   g_paused = 0;
static pthread_t g_th;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;

static unsigned char g_ring[RING_BYTES];
static unsigned g_wr = 0, g_rd = 0, g_cnt = 0;
static volatile unsigned g_underrun = 0, g_overrun = 0, g_pushed = 0, g_resync = 0;

static void* g_pool = NULL;
static AudioDriver g_drv;
static AudioDriverWaveBuf g_wb[NBUF];
static volatile int g_inflight_ms = 0;

static void ring_write(const unsigned char* src, unsigned len)
{
    pthread_mutex_lock(&g_lock);
    if (len > RING_BYTES) len = RING_BYTES;
    if (g_cnt + len > RING_BYTES) g_overrun++;
    while (len--) {
        g_ring[g_wr] = *src++;
        if (++g_wr >= RING_BYTES) g_wr = 0;
        if (g_cnt < RING_BYTES) g_cnt++;
        else { if (++g_rd >= RING_BYTES) g_rd = 0; }
    }
    pthread_mutex_unlock(&g_lock);
}

static unsigned ring_read(unsigned char* dst, unsigned want)
{
    pthread_mutex_lock(&g_lock);
    unsigned n = want < g_cnt ? want : g_cnt;
    if (n < want) g_underrun++;
    for (unsigned i = 0; i < n; i++) {
        dst[i] = g_ring[g_rd];
        if (++g_rd >= RING_BYTES) g_rd = 0;
    }
    g_cnt -= n;
    pthread_mutex_unlock(&g_lock);
    return n;
}

void audio_push(const int16_t* interleaved, int frames)
{
    if (!g_ok || frames <= 0) return;
    g_pushed += (unsigned)frames;
    ring_write((const unsigned char*)interleaved, (unsigned)(frames * ACH * 2));
}

void audio_set_volume(float v)
{
    if (v < 0) v = 0;
    if (v > 1) v = 1;
    g_vol = v;
}

float audio_get_volume(void) { return g_vol; }

void audio_flush(void)
{
    pthread_mutex_lock(&g_lock);
    g_wr = g_rd = g_cnt = 0;
    pthread_mutex_unlock(&g_lock);
}

void audio_pause(void)  { g_paused = 1; }
void audio_resume(void) { if (!g_paused) return; g_paused = 0; }

int audio_buffered_ms(void)
{
    if (!g_ok) return 0;
    pthread_mutex_lock(&g_lock);
    unsigned cnt = g_cnt;
    pthread_mutex_unlock(&g_lock);
    return (int)((unsigned long long)cnt * 1000ULL / (ACH * 2ULL * ARATE));
}

int audio_latency_ms(void) { return audio_buffered_ms() + g_inflight_ms; }

int audio_running(void) { return g_ok; }

void audio_diag(void)
{
    mlog("audio: pushed=%ums ring=%dms inflight=%dms underrun=%u overrun=%u resync=%u playing=%d",
         (unsigned)((unsigned long long)g_pushed * 1000ULL / ARATE),
         audio_buffered_ms(), g_inflight_ms, g_underrun, g_overrun, g_resync,
         g_ok ? (int)audrvVoiceIsPlaying(&g_drv, 0) : -1);
}

static void* audio_thread(void* arg)
{
    (void)arg;
    int cur = 0, iter = 0, stuck = 0;
    while (g_run) {
        if (g_paused) {
            // Freeze playback now: stop the voice (drops only the small in-flight
            // wavebufs, ~170ms) but keep the software ring so resume is seamless.
            if (audrvVoiceIsPlaying(&g_drv, 0)) {
                audrvVoiceStop(&g_drv, 0);
                audrvUpdate(&g_drv);
            }
            g_inflight_ms = 0;
            usleep(8000);
            continue;
        }
        int idx = -1;
        for (int t = 0; t < NBUF; t++) {
            int j = (cur + t) % NBUF;
            if (g_wb[j].state == AudioDriverWaveBufState_Done ||
                g_wb[j].state == AudioDriverWaveBufState_Free) { idx = j; break; }
        }
        if (idx < 0) {
            Result ur = audrvUpdate(&g_drv);
            if (R_FAILED(ur) && iter < 8) mlog("audrvUpdate rc=0x%x (no-free)", (unsigned)ur);
            if (++stuck > 300) {              // ~1s without progress: give up quietly
                mlog("audio: no free buffer ~1s -> stop thread");
                g_ok = 0;
                break;
            }
            usleep(3000);
            iter++;
            continue;
        }
        stuck = 0;
        cur = (idx + 1) % NBUF;

        unsigned char* dst = (unsigned char*)g_pool + (size_t)idx * SLOT_BYTES;
        unsigned got = ring_read(dst, SLOT_BYTES);
        if (got & 3) got -= (got & 3);
        memset(dst + got, 0, SLOT_BYTES - got);
        armDCacheFlush(dst, SLOT_BYTES);

        audrvVoiceSetMixFactor(&g_drv, 0, g_vol, 0, 0);
        audrvVoiceSetMixFactor(&g_drv, 0, g_vol, 0, 1);
        if (!audrvVoiceAddWaveBuf(&g_drv, 0, &g_wb[idx]) && iter < 8)
            mlog("AddWaveBuf FAILED idx=%d state=%d", idx, (int)g_wb[idx].state);
        if (!audrvVoiceIsPlaying(&g_drv, 0)) {
            audrvVoiceStart(&g_drv, 0);
            g_resync++;
        }
        audrvUpdate(&g_drv);

        int fly = 0;
        for (int i = 0; i < NBUF; i++) {
            AudioDriverWaveBufState st = g_wb[i].state;
            if (st == AudioDriverWaveBufState_Queued ||
                st == AudioDriverWaveBufState_Playing ||
                st == AudioDriverWaveBufState_Waiting) fly += NBUF_SAMP * 1000 / ARATE;
        }
        g_inflight_ms = fly;
        iter++;
    }
    audrvVoiceStop(&g_drv, 0);
    return NULL;
}

int audio_start(void)
{
    static const AudioRendererConfig cfg = {
        .output_rate     = AudioRendererOutputRate_48kHz,
        .num_voices      = 24,
        .num_effects     = 0,
        .num_sinks       = 1,
        .num_mix_objs    = 1,
        .num_mix_buffers = 2,
    };
    Result rc = audrenInitialize(&cfg);
    if (R_FAILED(rc)) { mlog("audrenInitialize rc=0x%x", (unsigned)rc); return (int)rc; }
    rc = audrvCreate(&g_drv, &cfg, 2);
    if (R_FAILED(rc)) { mlog("audrvCreate rc=0x%x", (unsigned)rc); audrenExit(); return (int)rc; }

    g_pool = memalign(0x1000, POOL_BYTES);
    if (!g_pool) { audrvClose(&g_drv); audrenExit(); return -1; }
    memset(g_pool, 0, POOL_BYTES);

    for (int i = 0; i < NBUF; i++) {
        memset(&g_wb[i], 0, sizeof(g_wb[i]));
        g_wb[i].data_raw            = g_pool;
        g_wb[i].size                = POOL_BYTES;
        g_wb[i].start_sample_offset = NBUF_SAMP * i;
        g_wb[i].end_sample_offset   = NBUF_SAMP * (i + 1);
        g_wb[i].is_looping          = false;
    }
    int mpid = audrvMemPoolAdd(&g_drv, g_pool, POOL_BYTES);
    int att  = audrvMemPoolAttach(&g_drv, mpid);

    static const u8 sink_map[] = { 0, 1 };
    audrvDeviceSinkAdd(&g_drv, AUDREN_DEFAULT_DEVICE_NAME, 2, sink_map);

    rc = audrenStartAudioRenderer();
    if (R_FAILED(rc)) {
        mlog("audrenStart rc=0x%x", (unsigned)rc);
        free(g_pool); g_pool = NULL;
        audrvClose(&g_drv); audrenExit();
        return (int)rc;
    }
    int vi = audrvVoiceInit(&g_drv, 0, ACH, PcmFormat_Int16, ARATE);
    audrvVoiceSetDestinationMix(&g_drv, 0, AUDREN_FINAL_MIX_ID);
    audrvVoiceSetMixFactor(&g_drv, 0, 1.0f, 0, 0);
    audrvVoiceSetMixFactor(&g_drv, 0, 1.0f, 0, 1);
    audrvVoiceStart(&g_drv, 0);
    audrvUpdate(&g_drv);
    mlog("audio_start: pool=%dB mpid=%d attach=%d voice=%d", POOL_BYTES, mpid, att, vi);
    if (!vi) {
        free(g_pool); g_pool = NULL;
        audrvClose(&g_drv); audrenExit();
        return -2;
    }

    audio_flush();
    g_pushed = g_underrun = g_overrun = g_resync = 0;
    g_run = 1;
    if (pthread_create(&g_th, NULL, audio_thread, NULL) != 0) {
        g_run = 0;
        free(g_pool); g_pool = NULL;
        audrvClose(&g_drv); audrenExit();
        return -3;
    }
    g_ok = 1;
    return 0;
}

void audio_exit(void)
{
    if (!g_ok && !g_run) return;
    g_run = 0;
    g_ok = 0;
    pthread_join(g_th, NULL);
    audrvClose(&g_drv);
    audrenExit();
    if (g_pool) { free(g_pool); g_pool = NULL; }
}
