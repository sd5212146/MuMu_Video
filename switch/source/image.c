// MuMuVideo Switch - image cache implementation
#include "image.h"
#include "util.h"
#include "log.h"
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include <jpeglib.h>
#include <png.h>
#include <pthread.h>
#include <unistd.h>
#include <sys/stat.h>

/* ---------- JPEG ---------- */
struct JErr { struct jpeg_error_mgr pub; jmp_buf jb; };
static void jerr_exit(j_common_ptr c) { longjmp(((struct JErr*)c->err)->jb, 1); }

static int decode_jpeg(const unsigned char* d, size_t n, Img* out)
{
    struct jpeg_decompress_struct ci;
    struct JErr err;
    ci.err = jpeg_std_error(&err.pub);
    err.pub.error_exit = jerr_exit;
    if (setjmp(err.jb)) { jpeg_destroy_decompress(&ci); return -1; }

    jpeg_create_decompress(&ci);
    jpeg_mem_src(&ci, d, (unsigned long)n);
    if (jpeg_read_header(&ci, TRUE) != JPEG_HEADER_OK) { jpeg_destroy_decompress(&ci); return -1; }
    ci.out_color_space = JCS_EXT_RGBA;
    jpeg_start_decompress(&ci);
    int w = ci.output_width, h = ci.output_height;
    if (w <= 0 || h <= 0 || w > 2048 || h > 2048) { jpeg_destroy_decompress(&ci); return -1; }
    unsigned char* buf = (unsigned char*)malloc((size_t)w * h * 4);
    if (!buf) { jpeg_destroy_decompress(&ci); return -1; }
    while (ci.output_scanline < h) {
        unsigned char* row = buf + (size_t)ci.output_scanline * w * 4;
        jpeg_read_scanlines(&ci, &row, 1);
    }
    jpeg_finish_decompress(&ci);
    jpeg_destroy_decompress(&ci);
    out->rgba = buf; out->w = w; out->h = h;
    return 0;
}

/* ---------- PNG (simple API) ---------- */
static int decode_png(const unsigned char* d, size_t n, Img* out)
{
    png_image im;
    memset(&im, 0, sizeof(im));
    im.version = PNG_IMAGE_VERSION;
    if (!png_image_begin_read_from_memory(&im, d, n)) return -1;
    if (im.width == 0 || im.height == 0 || im.width > 2048 || im.height > 2048) {
        png_image_free(&im); return -1;
    }
    im.format = PNG_FORMAT_RGBA;
    size_t sz = PNG_IMAGE_SIZE(im);
    unsigned char* buf = (unsigned char*)malloc(sz);
    if (!buf) { png_image_free(&im); return -1; }
    if (!png_image_finish_read(&im, NULL, buf, 0, NULL)) { free(buf); return -1; }
    out->rgba = buf; out->w = (int)im.width; out->h = (int)im.height;
    return 0;
}

int img_decode_mem(const unsigned char* data, size_t len, Img* out)
{
    if (!data || len < 8) return -1;
    memset(out, 0, sizeof(*out));
    if (data[0] == 0xFF && data[1] == 0xD8) return decode_jpeg(data, len, out);
    if (data[0] == 0x89 && data[1] == 'P' && data[2] == 'N' && data[3] == 'G')
        return decode_png(data, len, out);
    return -1;
}

void img_free(Img* img)
{
    if (img && img->rgba) { free(img->rgba); img->rgba = NULL; img->w = img->h = 0; }
}

/* ---------- cache ---------- */
#define CACHE_N   36
#define KEY_LEN   384
typedef struct {
    char key[KEY_LEN];
    Img  img;
    char* text;             // for txt: keys
    int  state;             // 0 empty, 1 failed(no image), 2 ok
    unsigned stamp;
} Ent;

static Ent g_c[CACHE_N];
static unsigned g_tick = 0;
static pthread_mutex_t g_mtx = PTHREAD_MUTEX_INITIALIZER;

void img_frame_begin(void) { pthread_mutex_lock(&g_mtx); }
void img_frame_end(void)   { pthread_mutex_unlock(&g_mtx); }

static int cache_find(const char* key)
{
    for (int i = 0; i < CACHE_N; i++)
        if (g_c[i].state && strcmp(g_c[i].key, key) == 0) { g_c[i].stamp = ++g_tick; return i; }
    return -1;
}

static int cache_slot(void)
{
    for (int i = 0; i < CACHE_N; i++) if (!g_c[i].state) return i;
    int s = 0; unsigned old = 0xFFFFFFFFu;
    for (int i = 0; i < CACHE_N; i++) if (g_c[i].stamp < old) { old = g_c[i].stamp; s = i; }
    return s;
}

// caller holds g_mtx
static void cache_put(const char* key, Img* img, const char* text, int ok)
{
    int i = cache_slot();
    Ent* e = &g_c[i];
    if (e->state) { img_free(&e->img); free(e->text); e->text = NULL; }
    snprintf(e->key, sizeof(e->key), "%s", key);
    if (ok) {
        if (img) e->img = *img; else { e->img.rgba = NULL; e->img.w = e->img.h = 0; }
        e->text = (char*)text;         // takes ownership
        e->state = 2;
    } else {
        e->img.rgba = NULL; e->img.w = e->img.h = 0;
        e->text = NULL;
        e->state = 1;                  // remember the miss, do not retry every frame
    }
    e->stamp = ++g_tick;
}

void img_cache_clear(void)
{
    pthread_mutex_lock(&g_mtx);
    for (int i = 0; i < CACHE_N; i++) {
        if (g_c[i].state) { img_free(&g_c[i].img); free(g_c[i].text); }
        memset(&g_c[i], 0, sizeof(Ent));
    }
    pthread_mutex_unlock(&g_mtx);
    img_prefetch_clear();
}

const Img* img_peek(const char* key)
{
    if (!key || !key[0]) return NULL;
    int i = cache_find(key);
    return (i >= 0 && g_c[i].img.rgba) ? &g_c[i].img : NULL;
}

const char* img_get_text(const char* key)
{
    if (!key || !key[0]) return NULL;
    int i = cache_find(key);
    return (i >= 0) ? g_c[i].text : NULL;
}

int img_known(const char* key)
{
    if (!key || !key[0]) return 0;
    pthread_mutex_lock(&g_mtx);
    int found = cache_find(key) >= 0;
    pthread_mutex_unlock(&g_mtx);
    return found;
}

int img_put_bytes(const char* key, const unsigned char* data, size_t len)
{
    if (!key || !data || len < 8) return -1;
    Img im;
    if (img_decode_mem(data, len, &im) != 0) return -2;
    pthread_mutex_lock(&g_mtx);
    if (cache_find(key) < 0) cache_put(key, &im, NULL, 1);
    else { img_free(&im); cache_find(key); }
    pthread_mutex_unlock(&g_mtx);
    return 0;
}

/* ---------- resolve a key to raw bytes ---------- */
// returns malloc'ed buffer + length, or NULL
static unsigned char* resolve_bytes(const char* key, size_t* len_out, int* is_text)
{
    *is_text = 0;
    *len_out = 0;
    if (strncmp(key, "txt:", 4) == 0) {
        *is_text = 1;
        size_t n = 0;
        char* s = read_file(key + 4, &n);
        if (s) *len_out = n;
        return (unsigned char*)s;
    }
    if (strncmp(key, "img:", 4) == 0) {
        size_t n = 0;
        char* s = read_file(key + 4, &n);
        if (!s) return NULL;
        *len_out = n;
        return (unsigned char*)s;
    }
    return NULL;
}

// load + store into cache; caller must NOT hold g_mtx (decoding is slow)
static int load_into(const char* key)
{
    size_t len = 0;
    int is_text = 0;
    unsigned char* bytes = resolve_bytes(key, &len, &is_text);
    if (!bytes) {
        pthread_mutex_lock(&g_mtx);
        if (cache_find(key) < 0) cache_put(key, NULL, NULL, 0);
        pthread_mutex_unlock(&g_mtx);
        return -1;
    }
    if (is_text) {
        char* txt = (char*)bytes;                 // already NUL terminated by read_file
        pthread_mutex_lock(&g_mtx);
        if (cache_find(key) < 0) cache_put(key, NULL, txt, 1);
        else free(txt);
        pthread_mutex_unlock(&g_mtx);
        return 0;
    }
    if (len == 0) len = strlen((char*)bytes);
    Img im;
    int ok = img_decode_mem(bytes, len, &im);
    free(bytes);
    pthread_mutex_lock(&g_mtx);
    if (cache_find(key) < 0) cache_put(key, &im, NULL, ok == 0);
    else if (ok == 0) img_free(&im);
    pthread_mutex_unlock(&g_mtx);
    return ok;
}

const Img* img_get(const char* key)
{
    if (!key || !key[0]) return NULL;
    pthread_mutex_lock(&g_mtx);
    int i = cache_find(key);
    if (i >= 0) {
        const Img* r = g_c[i].img.rgba ? &g_c[i].img : NULL;
        pthread_mutex_unlock(&g_mtx);
        return r;
    }
    pthread_mutex_unlock(&g_mtx);
    load_into(key);
    pthread_mutex_lock(&g_mtx);
    i = cache_find(key);
    const Img* r = (i >= 0 && g_c[i].img.rgba) ? &g_c[i].img : NULL;
    pthread_mutex_unlock(&g_mtx);
    return r;
}

/* ---------- background workers ---------- */
#define PF_N     2
#define PFQ      96
static char g_q[PFQ][KEY_LEN];
static int  g_qh = 0, g_qn = 0;
static pthread_t g_th[PF_N];
static int  g_nth = 0, g_started = 0;
static volatile int g_run = 0, g_pause = 0;

void img_prefetch(const char* key)
{
    if (!key || !key[0]) return;
    pthread_mutex_lock(&g_mtx);
    int cached = cache_find(key) >= 0;
    pthread_mutex_unlock(&g_mtx);
    if (cached) return;
    pthread_mutex_lock(&g_mtx);
    for (int i = 0; i < g_qn; i++)
        if (strcmp(g_q[(g_qh + i) % PFQ], key) == 0) { pthread_mutex_unlock(&g_mtx); return; }
    if (g_qn >= PFQ) { pthread_mutex_unlock(&g_mtx); return; }
    snprintf(g_q[(g_qh + g_qn) % PFQ], KEY_LEN, "%s", key);
    g_qn++;
    pthread_mutex_unlock(&g_mtx);
}

void img_prefetch_clear(void)
{
    pthread_mutex_lock(&g_mtx);
    g_qh = g_qn = 0;
    pthread_mutex_unlock(&g_mtx);
}

void img_prefetch_pause(int on) { g_pause = on ? 1 : 0; }

static void* pf_thread(void* arg)
{
    (void)arg;
    while (g_run) {
        if (g_pause) { usleep(150000); continue; }
        char key[KEY_LEN];
        int have = 0;
        pthread_mutex_lock(&g_mtx);
        if (g_qn > 0) {
            snprintf(key, sizeof(key), "%s", g_q[g_qh]);
            g_qh = (g_qh + 1) % PFQ;
            g_qn--;
            have = 1;
        }
        if (have && cache_find(key) >= 0) have = 0;
        pthread_mutex_unlock(&g_mtx);
        if (!have) { usleep(40000); continue; }
        double t0 = gfx_now();
        int rc = load_into(key);
        if (rc != 0) mlog("img fail: %s", key);
        else mlog("img ok %.0fms %s", (gfx_now() - t0) * 1000.0, key);
        usleep(4000);
    }
    return NULL;
}

void img_workers_start(void)
{
    if (g_started) return;
    g_started = 1;
    g_run = 1;
    pthread_attr_t at; pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 512 * 1024);
    for (int i = 0; i < PF_N; i++) {
        if (pthread_create(&g_th[i], &at, pf_thread, NULL) == 0) g_nth++;
        else break;
    }
    pthread_attr_destroy(&at);
    mlog("img workers=%d", g_nth);
}

void img_workers_stop(void)
{
    if (!g_started) return;
    g_run = 0;
    for (int i = 0; i < g_nth; i++) pthread_join(g_th[i], NULL);
    g_nth = 0;
    g_started = 0;
}
