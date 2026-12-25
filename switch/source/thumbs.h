// MuMuVideo Switch - background thumbnail extraction (ffmpeg decode -> JPEG cache)
#ifndef MUMU_THUMBS_H
#define MUMU_THUMBS_H
#include "vlibrary.h"

#define THUMB_GEN_W 320
#define THUMB_GEN_H 180

void thumbs_init(void);            // mkdir cache, start worker threads
void thumbs_stop(void);
// pause while a video is playing (saves CPU / avoids SD contention)
void thumbs_set_pause(int on);
// rebuild the queue from the library (entries without a cached thumb first come first)
void thumbs_kick(void);
// push one path to the front of the queue (e.g. the current video in the PiP box)
void thumbs_push_front(const Video* v);
// queued + in-flight jobs remaining
int  thumbs_pending(void);
// delete every cached thumbnail file; returns the number of files removed
int  thumbs_clear_cache(void);
// extract one thumbnail synchronously (used by workers; returns 0 ok)
int  thumbs_extract(const char* path, unsigned long long size, double* dur_out);

#endif
