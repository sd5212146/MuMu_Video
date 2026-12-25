// MuMuVideo Switch - video library implementation (port of h700/core/vlibrary.py)
#include "vlibrary.h"
#include "gfx.h"
#include "util.h"
#include "log.h"
#include <switch.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <time.h>
#include <dirent.h>
#include <errno.h>
#include <unistd.h>
#include <sys/stat.h>
#include <pthread.h>

#define LIB_MAX      4000
#define MAX_FAV      500
#define MAX_RESUME   600
#define MAX_RECENT   60
#define GROUP_MAX    520

/* video extensions (h700/core/config.py VIDEO_EXTS) */
static const char* VIDEO_EXTS[] = {
    ".mp4", ".mkv", ".avi", ".mov", ".flv", ".f4v", ".wmv", ".asf",
    ".ts", ".mts", ".m2ts", ".vob", ".mpg", ".mpeg", ".m4v", ".mpe",
    ".webm", ".rm", ".rmvb", ".3gp", ".3g2", ".ogv", ".ogg", ".divx",
    ".xvid", ".mp2", ".mpv", ".qt", ".nsv", ".sty", ".mxf", NULL
};

static const char* SKIP_DIRS[] = {
    "roms", "save", "bezels", "bios", "saves", "states", "thumbnails",
    ".config", "system volume information", "anbernic", "emulators",
    "ports", "retroarch", "ruffle", "steam", "wine", "tmp", "cache",
    "android", "lost+found", "mnt", "proc", "sys", "dev",
    "mu_music", "mu_video", "imgs", "themes", "music",
    "r36s-menu", "screenshot", "screenshots", "download_tmp",
    "subs", "subtitles", "sub", "caption",
    "nintendo", "atmosphere", "bootloader", "switch", "emummc", "placehld",
    "contents", "registered", "album", "nand", "system", "save data",
    NULL
};

/* common video roots on the SD card (case-insensitive FS dedupes them) */
static const char* COMMON_ROOTS[] = {
    "sdmc:/video", "sdmc:/videos", "sdmc:/Video", "sdmc:/Videos",
    "sdmc:/movies", "sdmc:/Movies", "sdmc:/switch/MuMuVideo/videos",
    NULL
};

typedef struct {
    char key[PATH_LEN];
    char name[256];
    int  n;
    int  is_folder;
} Group;

static Video*  g_vid = NULL;
static int     g_n = 0, g_cap = 0;
static Group   g_grp[GROUP_MAX];
static int     g_ngrp = 0;
static pthread_mutex_t g_mtx = PTHREAD_MUTEX_INITIALIZER;

/* scan staging (worker fills, main thread applies) */
static Video*  g_stage = NULL;
static int     g_stage_n = 0, g_stage_cap = 0;
static volatile int g_scanning = 0;
static volatile int g_pending = 0;
static int     g_scan_whole = 0;
static pthread_t g_scan_th;
static int     g_scan_th_on = 0;

/* favorites */
static char g_fav[MAX_FAV][PATH_LEN];
static int  g_favn = 0;

/* resume positions */
typedef struct { char path[PATH_LEN]; double pos; double dur; long t; } ResumeRec;
static ResumeRec g_res[MAX_RESUME];
static int g_resn = 0;

/* recent (newest first) */
static char g_recent[MAX_RECENT][PATH_LEN];
static int  g_recentn = 0;

/* cached durations loaded from library.txt (used by scan) */
typedef struct { char path[PATH_LEN]; double dur; } DurRec;
static DurRec* g_durdb = NULL;
static int g_durn = 0, g_durcap = 0;

/* ------------------------------------------------------------------ */
static int icmp(const char* a, const char* b)
{
    while (*a && *b) {
        int ca = tolower((unsigned char)*a), cb = tolower((unsigned char)*b);
        if (ca != cb) return ca - cb;
        a++; b++;
    }
    return tolower((unsigned char)*a) - tolower((unsigned char)*b);
}

static void strip_nl(char* s)
{
    size_t n = strlen(s);
    while (n && (s[n - 1] == '\n' || s[n - 1] == '\r')) s[--n] = 0;
}

static void thumb_path_for(const char* path, unsigned long long size, char* out, int cap)
{
    char key[PATH_LEN + 32];
    snprintf(key, sizeof(key), "%s|%llu", path, size);
    snprintf(out, cap, DIR_THUMB "/%016llx.jpg", (unsigned long long)fnv64(key));
}

int lib_thumb_path(const Video* v, char* out, int cap)
{
    thumb_path_for(v->path, v->size, out, cap);
    return 0;
}

static int file_exists(const char* p)
{
    struct stat st;
    return stat(p, &st) == 0;
}

/* ---------------- favorites / resume / recent persistence ---------------- */
static void fav_save(void)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_FAV, "wb");
    if (!fp) return;
    for (int i = 0; i < g_favn; i++) fprintf(fp, "%s\n", g_fav[i]);
    fclose(fp);
}

static void fav_load(void)
{
    g_favn = 0;
    size_t len = 0;
    char* txt = read_file(F_FAV, &len);
    if (!txt) return;
    char* p = txt;
    while (p && *p && g_favn < MAX_FAV) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        strip_nl(p);
        if (*p) snprintf(g_fav[g_favn++], PATH_LEN, "%s", p);
        p = nl ? nl + 1 : NULL;
    }
    free(txt);
}

static void fav_insert_top(const char* path)
{
    if (g_favn >= MAX_FAV) {
        memmove(g_fav[1], g_fav[0], sizeof(g_fav[0]) * (MAX_FAV - 1));
        g_favn = MAX_FAV - 1;
    } else {
        memmove(g_fav[1], g_fav[0], sizeof(g_fav[0]) * g_favn);
        g_favn++;
    }
    snprintf(g_fav[0], PATH_LEN, "%s", path);
}

static void res_save(void)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_RESUME, "wb");
    if (!fp) return;
    for (int i = 0; i < g_resn; i++)
        fprintf(fp, "%.1f\t%.1f\t%ld\t%s\n", g_res[i].pos, g_res[i].dur, g_res[i].t, g_res[i].path);
    fclose(fp);
}

static void res_load(void)
{
    g_resn = 0;
    size_t len = 0;
    char* txt = read_file(F_RESUME, &len);
    if (!txt) return;
    char* p = txt;
    while (p && *p && g_resn < MAX_RESUME) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        strip_nl(p);
        char* t1 = strchr(p, '\t');
        char* t2 = t1 ? strchr(t1 + 1, '\t') : NULL;
        char* t3 = t2 ? strchr(t2 + 1, '\t') : NULL;
        if (t1 && t2 && t3) {
            *t1 = *t2 = *t3 = 0;
            ResumeRec* r = &g_res[g_resn];
            r->pos = atof(p);
            r->dur = atof(t1 + 1);
            r->t = atol(t2 + 1);
            snprintf(r->path, PATH_LEN, "%s", t3 + 1);
            if (r->path[0]) g_resn++;
        }
        p = nl ? nl + 1 : NULL;
    }
    free(txt);
}

static void recent_save(void)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_RECENT, "wb");
    if (!fp) return;
    for (int i = 0; i < g_recentn; i++) fprintf(fp, "%s\n", g_recent[i]);
    fclose(fp);
}

static void recent_load(void)
{
    g_recentn = 0;
    size_t len = 0;
    char* txt = read_file(F_RECENT, &len);
    if (!txt) return;
    char* p = txt;
    while (p && *p && g_recentn < MAX_RECENT) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        strip_nl(p);
        if (*p) snprintf(g_recent[g_recentn++], PATH_LEN, "%s", p);
        p = nl ? nl + 1 : NULL;
    }
    free(txt);
}

/* ---------------- duration db (library.txt) ---------------- */
static void durdb_load(void)
{
    g_durn = 0;
    size_t len = 0;
    char* txt = read_file(F_DB, &len);
    if (!txt) return;
    char* p = txt;
    while (p && *p) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        strip_nl(p);
        char* tab = strchr(p, '\t');
        if (tab) {
            *tab = 0;
            double d = atof(p);
            if (d > 0 && g_durn < g_durcap) {
                snprintf(g_durdb[g_durn].path, PATH_LEN, "%s", tab + 1);
                g_durdb[g_durn].dur = d;
                g_durn++;
            }
        }
        p = nl ? nl + 1 : NULL;
    }
    free(txt);
}

static double durdb_get(const char* path)
{
    for (int i = 0; i < g_durn; i++)
        if (strcmp(g_durdb[i].path, path) == 0) return g_durdb[i].dur;
    return 0.0;
}

static void durdb_set(const char* path, double d)
{
    for (int i = 0; i < g_durn; i++)
        if (strcmp(g_durdb[i].path, path) == 0) { g_durdb[i].dur = d; return; }
    if (g_durn >= g_durcap) {
        int ncap = g_durcap ? g_durcap * 2 : 256;
        if (ncap > LIB_MAX) ncap = LIB_MAX;
        if (g_durn >= ncap) return;
        DurRec* nr = (DurRec*)realloc(g_durdb, sizeof(DurRec) * ncap);
        if (!nr) return;
        g_durdb = nr; g_durcap = ncap;
    }
    snprintf(g_durdb[g_durn].path, PATH_LEN, "%s", path);
    g_durdb[g_durn].dur = d;
    g_durn++;
}

void lib_save_db(void)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_DB, "wb");
    if (!fp) return;
    for (int i = 0; i < g_durn; i++)
        fprintf(fp, "%.1f\t%s\n", g_durdb[i].dur, g_durdb[i].path);
    fclose(fp);
}

/* ---------------- groups ---------------- */
static void groups_rebuild_locked(void)
{
    g_ngrp = 0;
    /* 0: favorites */
    {
        int n = 0;
        for (int i = 0; i < g_favn; i++) {
            for (int k = 0; k < g_n; k++)
                if (strcmp(g_vid[k].path, g_fav[i]) == 0) { n++; break; }
        }
        snprintf(g_grp[g_ngrp].key, PATH_LEN, GKEY_FAV);
        snprintf(g_grp[g_ngrp].name, 256, "\xe6\x88\x91\xe7\x9a\x84\xe6\x94\xb6\xe8\x97\x8f");
        g_grp[g_ngrp].n = n;
        g_grp[g_ngrp].is_folder = 0;
        g_ngrp++;
    }
    /* 1: recent */
    {
        int n = 0;
        for (int i = 0; i < g_recentn; i++) {
            for (int k = 0; k < g_n; k++)
                if (strcmp(g_vid[k].path, g_recent[i]) == 0) { n++; break; }
        }
        snprintf(g_grp[g_ngrp].key, PATH_LEN, GKEY_RECENT);
        snprintf(g_grp[g_ngrp].name, 256, "\xe6\x9c\x80\xe8\xbf\x91\xe6\x92\xad\xe6\x94\xbe");
        g_grp[g_ngrp].n = n;
        g_grp[g_ngrp].is_folder = 0;
        g_ngrp++;
    }
    /* 2: all */
    snprintf(g_grp[g_ngrp].key, PATH_LEN, GKEY_ALL);
    snprintf(g_grp[g_ngrp].name, 256, "\xe5\x85\xa8\xe9\x83\xa8\xe8\xa7\x86\xe9\xa2\x91");
    g_grp[g_ngrp].n = g_n;
    g_grp[g_ngrp].is_folder = 0;
    g_ngrp++;
    /* folders (videos are sorted by folder, so they come in runs) */
    for (int i = 0; i < g_n && g_ngrp < GROUP_MAX; ) {
        const char* folder = g_vid[i].folder;
        int j = i;
        while (j < g_n && strcmp(g_vid[j].folder, folder) == 0) j++;
        Group* gr = &g_grp[g_ngrp];
        snprintf(gr->key, PATH_LEN, "%s", folder);
        path_base(folder, gr->name, 256);
        if (!gr->name[0]) snprintf(gr->name, 256, "%s", folder);
        gr->n = j - i;
        gr->is_folder = 1;
        g_ngrp++;
        i = j;
    }
}

int lib_group_count(void) { return g_ngrp; }
const char* lib_group_key(int gi) { return (gi >= 0 && gi < g_ngrp) ? g_grp[gi].key : ""; }
const char* lib_group_name(int gi) { return (gi >= 0 && gi < g_ngrp) ? g_grp[gi].name : ""; }
int lib_group_n(int gi) { return (gi >= 0 && gi < g_ngrp) ? g_grp[gi].n : 0; }

const char* lib_group_sub(int gi)
{
    if (gi < 0 || gi >= g_ngrp || !g_grp[gi].is_folder) return "";
    return "\x53\x44\xe5\x8d\xa1";     /* SD card label (translated in UI) */
}

/* ---------------- scanning ---------------- */
static void stage_add(const char* full, const char* name, const char* folder, const char* ext,
                      unsigned long long size, long mtime)
{
    if (g_stage_n >= LIB_MAX) return;
    if (g_stage_n >= g_stage_cap) {
        int ncap = g_stage_cap ? g_stage_cap * 2 : 128;
        if (ncap > LIB_MAX) ncap = LIB_MAX;
        Video* nv = (Video*)realloc(g_stage, sizeof(Video) * ncap);
        if (!nv) return;
        g_stage = nv; g_stage_cap = ncap;
    }
    Video* v = &g_stage[g_stage_n++];
    memset(v, 0, sizeof(*v));
    snprintf(v->path, PATH_LEN, "%s", full);
    snprintf(v->name, 256, "%s", name);
    snprintf(v->folder, PATH_LEN, "%s", folder);
    snprintf(v->ext, 12, "%s", ext);
    v->size = size;
    v->mtime = mtime;
    v->dur = durdb_get(full);
    char tp[PATH_LEN + 64];
    thumb_path_for(full, size, tp, sizeof(tp));
    v->thumb_ok = file_exists(tp);
}

static int dir_skip(const char* d)
{
    if (d[0] == '.') return 1;
    for (int i = 0; SKIP_DIRS[i]; i++)
        if (icmp(d, SKIP_DIRS[i]) == 0) return 1;
    return 0;
}

static void walk_dir(const char* dir, int depth)
{
    if (depth > 8) return;
    DIR* d = opendir(dir);
    if (!d) return;
    struct dirent* de;
    char path[PATH_LEN];
    while ((de = readdir(d)) != NULL) {
        if (!strcmp(de->d_name, ".") || !strcmp(de->d_name, "..")) continue;
        path_join(path, sizeof(path), dir, de->d_name);
        struct stat st;
        if (stat(path, &st) != 0) continue;
        if (S_ISDIR(st.st_mode)) {
            if (!dir_skip(de->d_name)) walk_dir(path, depth + 1);
            continue;
        }
        const char* dot = strrchr(de->d_name, '.');
        if (!dot) continue;
        int ok = 0;
        for (int i = 0; VIDEO_EXTS[i]; i++)
            if (icmp(dot, VIDEO_EXTS[i]) == 0) { ok = 1; break; }
        if (!ok) continue;
        if ((unsigned long long)st.st_size < 64 * 1024) continue;
        char stem[256];
        size_t sn = (size_t)(dot - de->d_name);
        if (sn >= sizeof(stem)) sn = sizeof(stem) - 1;
        memcpy(stem, de->d_name, sn);
        stem[sn] = 0;
        stage_add(path, stem, dir, dot, (unsigned long long)st.st_size, (long)st.st_mtime);
        if (g_stage_n >= LIB_MAX) break;
    }
    closedir(d);
}

static int vid_cmp(const void* a, const void* b)
{
    const Video* va = (const Video*)a;
    const Video* vb = (const Video*)b;
    int c = icmp(va->folder, vb->folder);
    if (c) return c;
    return icmp(va->name, vb->name);
}

static int root_seen(const char* roots[], int n, const char* p)
{
    for (int i = 0; i < n; i++) if (strcasecmp(roots[i], p) == 0) return 1;
    return 0;
}

static void* scan_thread(void* arg)
{
    (void)arg;
    int whole = g_scan_whole;
    const char* roots[32];
    int nr = 0;
    static char rootbuf[24][PATH_LEN];

    if (whole) {
        snprintf(rootbuf[0], PATH_LEN, "sdmc:/");
        roots[nr++] = rootbuf[0];
    } else {
        for (int i = 0; COMMON_ROOTS[i] && nr < 16; i++) {
            if (is_dir(COMMON_ROOTS[i]) && !root_seen(roots, nr, COMMON_ROOTS[i])) {
                snprintf(rootbuf[nr], PATH_LEN, "%s", COMMON_ROOTS[i]);
                roots[nr] = rootbuf[nr];
                nr++;
            }
        }
        /* user roots: one path per line, # comment */
        size_t rl = 0;
        char* rt = read_file(F_ROOTS, &rl);
        if (rt) {
            char* p = rt;
            while (p && *p && nr < 24) {
                char* nl = strchr(p, '\n');
                if (nl) *nl = 0;
                char* ln = str_trim(p);
                if (*ln && *ln != '#' && is_dir(ln) && !root_seen(roots, nr, ln)) {
                    snprintf(rootbuf[nr], PATH_LEN, "%s", ln);
                    roots[nr] = rootbuf[nr];
                    nr++;
                }
                p = nl ? nl + 1 : NULL;
            }
            free(rt);
        }
        if (nr == 0) {
            /* no known video folder exists: scan the whole card (like H700) */
            snprintf(rootbuf[0], PATH_LEN, "sdmc:/");
            roots[nr++] = rootbuf[0];
        }
    }

    g_stage_n = 0;
    double t0 = gfx_now();
    for (int i = 0; i < nr && g_stage_n < LIB_MAX; i++) walk_dir(roots[i], 0);
    if (g_stage_n > 1) qsort(g_stage, g_stage_n, sizeof(Video), vid_cmp);
    mlog("scan done: %d videos %.1fs roots=%d whole=%d", g_stage_n, gfx_now() - t0, nr, whole);
    __sync_synchronize();
    g_pending = 1;
    g_scanning = 0;
    return NULL;
}

void lib_scan_start(int whole_card)
{
    if (g_scanning) return;
    if (g_scan_th_on) { pthread_join(g_scan_th, NULL); g_scan_th_on = 0; }
    g_scan_whole = whole_card ? 1 : 0;
    g_pending = 0;
    g_scanning = 1;
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 256 * 1024);
    if (pthread_create(&g_scan_th, &at, scan_thread, NULL) == 0) {
        g_scan_th_on = 1;
    } else {
        g_scanning = 0;
        mlog("scan thread create FAIL");
    }
    pthread_attr_destroy(&at);
}

int lib_scanning(void) { return g_scanning; }
int lib_scan_pending(void) { return g_pending; }

void lib_scan_apply(void)
{
    if (!g_pending) return;
    g_pending = 0;
    pthread_mutex_lock(&g_mtx);
    free(g_vid);
    g_vid = g_stage;
    g_n = g_stage_n;
    g_cap = g_stage_cap;
    g_stage = NULL;
    g_stage_n = 0;
    g_stage_cap = 0;
    groups_rebuild_locked();
    pthread_mutex_unlock(&g_mtx);
    mlog("scan applied: %d videos groups=%d", g_n, g_ngrp);
}

void lib_clear_for_rescan(void)
{
    pthread_mutex_lock(&g_mtx);
    free(g_vid);
    g_vid = NULL;
    g_n = 0; g_cap = 0;
    g_ngrp = 0;
    pthread_mutex_unlock(&g_mtx);
}

int lib_count(void) { return g_n; }

Video* lib_at(int i) { return (i >= 0 && i < g_n) ? &g_vid[i] : NULL; }

Video* lib_find(const char* path)
{
    if (!path || !*path) return NULL;
    for (int i = 0; i < g_n; i++)
        if (strcmp(g_vid[i].path, path) == 0) return &g_vid[i];
    return NULL;
}

int lib_videos_of(const char* key, Video** out, int max)
{
    int n = 0;
    if (!key) return 0;
    if (strcmp(key, GKEY_ALL) == 0) {
        for (int i = 0; i < g_n && n < max; i++) out[n++] = &g_vid[i];
        return n;
    }
    if (strcmp(key, GKEY_FAV) == 0) {
        for (int i = 0; i < g_favn && n < max; i++) {
            Video* v = lib_find(g_fav[i]);
            if (v) out[n++] = v;
        }
        return n;
    }
    if (strcmp(key, GKEY_RECENT) == 0) {
        for (int i = 0; i < g_recentn && n < max; i++) {
            Video* v = lib_find(g_recent[i]);
            if (v) out[n++] = v;
        }
        return n;
    }
    for (int i = 0; i < g_n && n < max; i++)
        if (strcmp(g_vid[i].folder, key) == 0) out[n++] = &g_vid[i];
    return n;
}

/* ---------------- favorites / resume / recent API ---------------- */
int lib_is_fav(const char* path)
{
    for (int i = 0; i < g_favn; i++) if (strcmp(g_fav[i], path) == 0) return 1;
    return 0;
}

int lib_toggle_fav(const char* path)
{
    int found = -1;
    for (int i = 0; i < g_favn; i++) if (strcmp(g_fav[i], path) == 0) { found = i; break; }
    int now;
    pthread_mutex_lock(&g_mtx);
    if (found >= 0) {
        memmove(g_fav[found], g_fav[found + 1], sizeof(g_fav[0]) * (g_favn - found - 1));
        g_favn--;
        now = 0;
    } else {
        fav_insert_top(path);
        now = 1;
    }
    fav_save();
    groups_rebuild_locked();
    pthread_mutex_unlock(&g_mtx);
    return now;
}

double lib_resume_of(const char* path)
{
    for (int i = 0; i < g_resn; i++) {
        if (strcmp(g_res[i].path, path) == 0) {
            double p = g_res[i].pos, d = g_res[i].dur;
            return (d > 0 && p >= d - 5.0) ? 0.0 : p;
        }
    }
    return 0.0;
}

void lib_remember(const char* path, double pos, double dur)
{
    int found = -1;
    for (int i = 0; i < g_resn; i++) if (strcmp(g_res[i].path, path) == 0) { found = i; break; }
    if (dur > 0 && pos > 0 && pos >= dur - 5.0) {
        /* watched to the end: forget the position (H700 rule) */
        if (found >= 0) {
            memmove(&g_res[found], &g_res[found + 1], sizeof(ResumeRec) * (g_resn - found - 1));
            g_resn--;
        }
    } else if (pos > 5.0) {
        ResumeRec* r;
        if (found >= 0) r = &g_res[found];
        else {
            if (g_resn >= MAX_RESUME) {
                memmove(&g_res[0], &g_res[1], sizeof(ResumeRec) * (MAX_RESUME - 1));
                g_resn = MAX_RESUME - 1;
            }
            r = &g_res[g_resn++];
        }
        snprintf(r->path, PATH_LEN, "%s", path);
        r->pos = pos;
        r->dur = dur;
        r->t = (long)time(NULL);
    }
    /* move to front of recent */
    int ri = -1;
    for (int i = 0; i < g_recentn; i++) if (strcmp(g_recent[i], path) == 0) { ri = i; break; }
    if (ri >= 0) {
        memmove(g_recent[ri], g_recent[ri + 1], sizeof(g_recent[0]) * (g_recentn - ri - 1));
        g_recentn--;
    }
    if (g_recentn >= MAX_RECENT) g_recentn = MAX_RECENT - 1;
    memmove(g_recent[1], g_recent[0], sizeof(g_recent[0]) * g_recentn);
    snprintf(g_recent[0], PATH_LEN, "%s", path);
    g_recentn++;
    res_save();
    recent_save();
    pthread_mutex_lock(&g_mtx);
    groups_rebuild_locked();
    pthread_mutex_unlock(&g_mtx);
}

void lib_forget(const char* path)
{
    for (int i = 0; i < g_resn; i++) {
        if (strcmp(g_res[i].path, path) == 0) {
            memmove(&g_res[i], &g_res[i + 1], sizeof(ResumeRec) * (g_resn - i - 1));
            g_resn--;
            res_save();
            return;
        }
    }
}

int lib_in_recent(const char* path)
{
    for (int i = 0; i < g_recentn; i++) if (strcmp(g_recent[i], path) == 0) return 1;
    return 0;
}

int lib_set_dur(const char* path, double dur)
{
    if (dur <= 0.05) return 0;
    int changed = 0;
    pthread_mutex_lock(&g_mtx);
    for (int i = 0; i < g_n; i++) {
        if (strcmp(g_vid[i].path, path) == 0) {
            if (g_vid[i].dur <= 0.05 || (g_vid[i].dur - dur > 0.6 || dur - g_vid[i].dur > 0.6)) {
                g_vid[i].dur = dur;
                changed = 1;
            }
            break;
        }
    }
    if (changed) durdb_set(path, dur);
    pthread_mutex_unlock(&g_mtx);
    return changed;
}

int lib_mark_thumb(const char* path)
{
    int changed = 0;
    pthread_mutex_lock(&g_mtx);
    for (int i = 0; i < g_n; i++) {
        if (strcmp(g_vid[i].path, path) == 0) {
            if (!g_vid[i].thumb_ok) { g_vid[i].thumb_ok = 1; changed = 1; }
            break;
        }
    }
    pthread_mutex_unlock(&g_mtx);
    return changed;
}

/* ---------------- state.txt ---------------- */
void state_save(const char* cur_path, double pos, double dur, const VQueue* q)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_STATE, "wb");
    if (!fp) return;
    fprintf(fp, "path=%s\n", cur_path ? cur_path : "");
    fprintf(fp, "pos=%.1f\n", pos);
    fprintf(fp, "dur=%.1f\n", dur);
    fprintf(fp, "qidx=%d\n", q ? q->index : 0);
    if (q) for (int i = 0; i < q->n; i++) fprintf(fp, "q=%s\n", q->paths[i]);
    fclose(fp);
}

int state_load(char* cur_path, double* pos, double* dur, VQueue* q)
{
    if (cur_path) cur_path[0] = 0;
    if (pos) *pos = 0;
    if (dur) *dur = 0;
    if (q) { q->n = 0; q->index = 0; }
    size_t len = 0;
    char* txt = read_file(F_STATE, &len);
    if (!txt) return 0;
    int any = 0;
    char* p = txt;
    while (p && *p) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        strip_nl(p);
        if (strncmp(p, "path=", 5) == 0) { if (cur_path) snprintf(cur_path, PATH_LEN, "%s", p + 5); any = 1; }
        else if (strncmp(p, "pos=", 4) == 0) { if (pos) *pos = atof(p + 4); }
        else if (strncmp(p, "dur=", 4) == 0) { if (dur) *dur = atof(p + 4); }
        else if (strncmp(p, "qidx=", 5) == 0) { if (q) q->index = atoi(p + 5); }
        else if (strncmp(p, "q=", 2) == 0 && q && q->n < QUEUE_MAX) {
            snprintf(q->paths[q->n++], PATH_LEN, "%s", p + 2);
        }
        p = nl ? nl + 1 : NULL;
    }
    free(txt);
    if (q) {
        if (q->index < 0) q->index = 0;
        if (q->index >= q->n) q->index = q->n > 0 ? q->n - 1 : 0;
    }
    return any;
}

void lib_init(void)
{
    mkdir_p(DIR_APP);
    mkdir_p(DIR_CACHE);
    mkdir_p(DIR_THUMB);
    fav_load();
    res_load();
    recent_load();
    durdb_load();
    g_ngrp = 0;
    mlog("lib_init: fav=%d resume=%d recent=%d durdb=%d",
         g_favn, g_resn, g_recentn, g_durn);
}
