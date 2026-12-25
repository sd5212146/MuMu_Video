// MuMuVideo Switch - settings + on-card paths
#ifndef MUMU_SETTINGS_H
#define MUMU_SETTINGS_H

// single source of truth for the version string (Makefile APP_VERSION must match)
#define MUMU_VERSION "0.3.3a"

#define DIR_APP       "sdmc:/switch/MuMuVideo"
#define F_SETTINGS    DIR_APP "/settings.txt"
#define F_STATE       DIR_APP "/state.txt"
#define F_FAV         DIR_APP "/favorites.txt"
#define F_RESUME      DIR_APP "/resume.txt"
#define F_RECENT      DIR_APP "/recent.txt"
#define F_DB          DIR_APP "/library.txt"
#define F_ROOTS       DIR_APP "/roots.txt"
#define DIR_CACHE     DIR_APP "/cache"
#define DIR_THUMB     DIR_CACHE "/thumbs"

#define PATH_LEN      384
#define QUEUE_MAX     1024

typedef struct {
    int theme_idx;        // 0..7 (h700/ui/theme.py order, default pink_white)
    int lang_idx;         // 0 = Chinese, 1 = English
    int res_idx;          // always 0 on Switch (fixed 1280x720)
    int hints;            // top strip shows key hints (else clock/battery)
    int show_fps;

    int volume;           // 0..100 (user scale)
    int speed_idx;        // index into SPEEDS (default 2 = 1x)
    int aspect_idx;       // 0 keep, 1 fill, 2 stretch, 3 16:9, 4 4:3
    int auto_next;
    int auto_resume;
    int trig_double;
    int hwdec_idx;        // 0 auto, 1 hw (NVDEC), 2 sw (CPU)

    int sub_visible;
    int sub_size;         // index into SUB_SIZES (default 2 = 100%)
    int sub_delay_idx;    // index into SUB_DELAYS (default 3 = 0.0s)
    int sub_charset_idx;  // index into CHARSETS (default 0 = auto)

    int keep_screen_on;
    int lid_blanking;
    int hide_progress;

    int scan_idx;         // 0 common video folders, 1 whole card
    int view_idx;         // 0 list, 1 grid
    int thumb;            // thumbnails on/off
} Settings;

void settings_default(Settings* s);
void settings_load(Settings* s);
void settings_save(const Settings* s);

#endif
