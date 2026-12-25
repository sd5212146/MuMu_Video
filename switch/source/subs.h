// MuMuVideo Switch - subtitle events (external SRT/ASS/SSA + embedded text tracks)
// Rendering is done by main.c with the shared FreeType font, so this module only
// stores timed text events and answers "what is active at time t".
#ifndef MUMU_SUBS_H
#define MUMU_SUBS_H
#include <stdint.h>

// charset indices match CHARSETS[] in main.c:
// 0 auto, 1 gbk, 2 big5, 3 utf-8, 4 shift_jis, 5 iso-8859-1
#define SUB_CHARSET_AUTO 0
#define SUB_CHARSET_GBK 1
#define SUB_CHARSET_BIG5 2
#define SUB_CHARSET_UTF8 3
#define SUB_CHARSET_SJIS 4
#define SUB_CHARSET_LATIN1 5

void subs_init(void);
void subs_reset(void);            // free all events

// external file (srt/ass/ssa). Returns 0 ok, -1 fail. Fills *count with events.
int  subs_load_file(const char* path, int charset_idx, int* count);

// embedded stream: reset and remember a display name (for the track panel)
void subs_begin_stream(const char* label);

// event ingestion (called from the player demux thread; thread-safe)
void subs_add_dialogue(const char* line);   // ASS "Dialogue: ..." line
void subs_add_plain(double start, double end, const char* text);

int  subs_count(void);
// collect active event texts at media time t (delay seconds shifts them);
// returns number of texts copied into out (pointers valid until next reset)
int  subs_active(double t, double delay, const char** out, int max);
const char* subs_label(void);

#endif
