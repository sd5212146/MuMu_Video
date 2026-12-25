// MuMuVideo Switch - settings persistence (plain key=value, easy to read on PC)
#include "settings.h"
#include "util.h"
#include "log.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct KV { const char* key; int* p; };

void settings_default(Settings* s)
{
    memset(s, 0, sizeof(*s));
    s->theme_idx = 0;        // pink white (H700 default)
    s->lang_idx = 0;
    s->res_idx = 0;
    s->hints = 0;
    s->show_fps = 0;
    s->volume = 100;         // fixed 100: loudness is controlled by the system
    s->speed_idx = 2;        // 1x
    s->aspect_idx = 0;       // keep
    s->auto_next = 1;
    s->auto_resume = 1;
    s->trig_double = 1;
    s->hwdec_idx = 0;        // auto (NVDEC preferred)
    s->sub_visible = 1;
    s->sub_size = 2;         // 100%
    s->sub_delay_idx = 3;    // 0.0s
    s->sub_charset_idx = 0;  // auto
    s->keep_screen_on = 1;
    s->lid_blanking = 1;
    s->hide_progress = 0;
    s->scan_idx = 0;
    s->view_idx = 1;         // grid
    s->thumb = 1;
}

static struct KV* table(Settings* s, int* n)
{
    static struct KV t[] = {
        { "theme_idx", 0 }, { "lang_idx", 0 }, { "res_idx", 0 },
        { "hints", 0 }, { "show_fps", 0 },
        { "speed_idx", 0 }, { "aspect_idx", 0 },
        { "auto_next", 0 }, { "auto_resume", 0 }, { "trig_double", 0 },
        { "hwdec_idx", 0 },
        { "sub_visible", 0 }, { "sub_size", 0 }, { "sub_delay_idx", 0 },
        { "sub_charset_idx", 0 },
        { "keep_screen_on", 0 }, { "lid_blanking", 0 }, { "hide_progress", 0 },
        { "scan_idx", 0 }, { "view_idx", 0 }, { "thumb", 0 },
    };
    int i = 0;
#define SETK(name) t[i].p = &s->name; i++;
    SETK(theme_idx) SETK(lang_idx) SETK(res_idx) SETK(hints) SETK(show_fps)
    SETK(speed_idx) SETK(aspect_idx)
    SETK(auto_next) SETK(auto_resume) SETK(trig_double) SETK(hwdec_idx)
    SETK(sub_visible) SETK(sub_size) SETK(sub_delay_idx) SETK(sub_charset_idx)
    SETK(keep_screen_on) SETK(lid_blanking) SETK(hide_progress)
    SETK(scan_idx) SETK(view_idx) SETK(thumb)
#undef SETK
    *n = i;
    return t;
}

static int clamp_int(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

void settings_load(Settings* s)
{
    settings_default(s);
    size_t len = 0;
    char* txt = read_file(F_SETTINGS, &len);
    if (!txt) { mlog("settings: none, using defaults"); return; }
    int nkv = 0;
    struct KV* kv = table(s, &nkv);
    char* line = txt;
    while (line && *line) {
        char* nl = strchr(line, '\n');
        if (nl) *nl = 0;
        char* eq = strchr(line, '=');
        if (eq) {
            *eq = 0;
            const char* key = str_trim(line);
            const char* val = str_trim(eq + 1);
            for (int i = 0; i < nkv; i++)
                if (strcmp(kv[i].key, key) == 0) { *kv[i].p = atoi(val); break; }
        }
        line = nl ? nl + 1 : NULL;
    }
    free(txt);
    // dirty data guards (out-of-range indexes would break rendering)
    s->theme_idx = clamp_int(s->theme_idx, 0, 7);
    s->lang_idx = clamp_int(s->lang_idx, 0, 1);
    s->res_idx = 0;
    s->volume = 100;         // legacy volume key is ignored (system volume only)
    s->speed_idx = clamp_int(s->speed_idx, 0, 5);
    s->aspect_idx = clamp_int(s->aspect_idx, 0, 4);
    s->hwdec_idx = clamp_int(s->hwdec_idx, 0, 2);
    s->sub_size = clamp_int(s->sub_size, 0, 4);
    s->sub_delay_idx = clamp_int(s->sub_delay_idx, 0, 6);
    s->sub_charset_idx = clamp_int(s->sub_charset_idx, 0, 5);
    s->scan_idx = clamp_int(s->scan_idx, 0, 1);
    s->view_idx = clamp_int(s->view_idx, 0, 1);
}

void settings_save(const Settings* s)
{
    mkdir_p(DIR_APP);
    FILE* fp = fopen(F_SETTINGS, "wb");
    if (!fp) { mlog("settings_save: fopen FAIL"); return; }
    int nkv = 0;
    struct KV* kv = table((Settings*)s, &nkv);
    for (int i = 0; i < nkv; i++) fprintf(fp, "%s=%d\n", kv[i].key, *kv[i].p);
    fclose(fp);
}
