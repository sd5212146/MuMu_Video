// MuMuVideo Switch - video library: scan, groups, favorites, recent, resume, state
// Mirrors h700/core/vlibrary.py on the SD card layout.
#ifndef MUMU_VLIBRARY_H
#define MUMU_VLIBRARY_H
#include "settings.h"

typedef struct {
    char path[PATH_LEN];
    char name[256];        // display name (file stem)
    char folder[PATH_LEN];
    char ext[12];          // ".mp4"
    unsigned long long size;
    long mtime;
    double dur;            // seconds, 0 = unknown
    int thumb_ok;          // cached thumbnail file exists
} Video;

// queue of video paths (survives rescans: pointers are resolved by lib_find)
typedef struct {
    char paths[QUEUE_MAX][PATH_LEN];
    int n;
    int index;
} VQueue;

#define GKEY_ALL    "__all__"
#define GKEY_FAV    "__fav__"
#define GKEY_RECENT "__recent__"

void   lib_init(void);
// async scan: builds a staged list on a worker thread, applied on the main thread
void   lib_scan_start(int whole_card);
int    lib_scanning(void);
// returns 1 (once) when a finished scan is waiting to be applied
int    lib_scan_pending(void);
void   lib_scan_apply(void);
int    lib_count(void);
Video* lib_at(int i);
Video* lib_find(const char* path);        // NULL when missing

// groups: 0=favorites, 1=recent, 2=all, 3+=folders (sorted)
int         lib_group_count(void);
const char* lib_group_key(int gi);
const char* lib_group_name(int gi);       // folder basename or localized id handled by UI
const char* lib_group_sub(int gi);        // storage label (SD card)
int         lib_group_n(int gi);
// fills out[] with matching videos; returns count
int         lib_videos_of(const char* key, Video** out, int max);

// favorites / recent / resume
int    lib_is_fav(const char* path);
int    lib_toggle_fav(const char* path);
double lib_resume_of(const char* path);
void   lib_remember(const char* path, double pos, double dur);
void   lib_forget(const char* path);
int    lib_in_recent(const char* path);
int    lib_set_dur(const char* path, double dur);
int    lib_mark_thumb(const char* path);     // sets thumb_ok, returns 1 if changed
void   lib_save_db(void);
int    lib_thumb_path(const Video* v, char* out, int cap);

// state.txt (queue + last played + position)
void   state_save(const char* cur_path, double pos, double dur, const VQueue* q);
int    state_load(char* cur_path, double* pos, double* dur, VQueue* q);

// clear helper for the "rescan" action (drops the current list immediately)
void   lib_clear_for_rescan(void);

#endif
