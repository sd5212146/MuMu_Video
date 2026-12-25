// MuMuVideo Switch - subtitle event store / parsers (port of the txt-sub part of mpv)
#include "subs.h"
#include "util.h"
#include "log.h"
#include "charset_tab.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <pthread.h>

#define SUB_MAX_EVENTS 6000
#define SUB_TEXT_MAX   900

typedef struct {
    double start, end;
    char* text;
} SubEvent;

static SubEvent* g_ev = NULL;
static int g_n = 0, g_cap = 0;
static pthread_mutex_t g_m = PTHREAD_MUTEX_INITIALIZER;
static char g_label[120] = { 0 };

/* ---------------- charset decoding ---------------- */
static const CsPair* table_for(int cs, int* n)
{
    switch (cs) {
        case SUB_CHARSET_GBK:  *n = CS_GBK_N; return CS_GBK;
        case SUB_CHARSET_BIG5: *n = CS_BIG5_N; return CS_BIG5;
        case SUB_CHARSET_SJIS: *n = CS_SJIS_N; return CS_SJIS;
        default: *n = 0; return NULL;
    }
}

static int cs_lookup(const CsPair* t, int n, unsigned code, uint16_t* uni)
{
    int lo = 0, hi = n - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (t[mid].code == code) { *uni = t[mid].uni; return 1; }
        if (t[mid].code < code) lo = mid + 1; else hi = mid - 1;
    }
    return 0;
}

static int utf8_append(char* out, int o, int cap, uint32_t u)
{
    if (u < 0x80) {
        if (o + 1 >= cap) return o;
        out[o++] = (char)u;
    } else if (u < 0x800) {
        if (o + 2 >= cap) return o;
        out[o++] = (char)(0xC0 | (u >> 6));
        out[o++] = (char)(0x80 | (u & 0x3F));
    } else if (u < 0x10000) {
        if (o + 3 >= cap) return o;
        out[o++] = (char)(0xE0 | (u >> 12));
        out[o++] = (char)(0x80 | ((u >> 6) & 0x3F));
        out[o++] = (char)(0x80 | (u & 0x3F));
    } else {
        if (o + 4 >= cap) return o;
        out[o++] = (char)(0xF0 | (u >> 18));
        out[o++] = (char)(0x80 | ((u >> 12) & 0x3F));
        out[o++] = (char)(0x80 | ((u >> 6) & 0x3F));
        out[o++] = (char)(0x80 | (u & 0x3F));
    }
    return o;
}

static int valid_utf8(const unsigned char* s, int n)
{
    int i = 0, bad = 0, tot = 0;
    while (i < n) {
        unsigned c = s[i];
        if (c < 0x80) { i++; continue; }
        int len = 0;
        if ((c & 0xE0) == 0xC0) len = 2;
        else if ((c & 0xF0) == 0xE0) len = 3;
        else if ((c & 0xF8) == 0xF0) len = 4;
        else { bad++; i++; tot++; continue; }
        if (i + len > n) { bad++; break; }
        for (int k = 1; k < len; k++) if ((s[i + k] & 0xC0) != 0x80) bad++;
        i += len; tot++;
    }
    return (tot == 0) || (bad * 8 < tot);
}

// decode raw bytes to a fresh utf-8 string
static char* decode_bytes(const unsigned char* in, int n, int charset)
{
    if (n < 0) n = 0;
    /* BOM checks */
    if (n >= 3 && in[0] == 0xEF && in[1] == 0xBB && in[2] == 0xBF) { in += 3; n -= 3; }
    if (n >= 2 && in[0] == 0xFF && in[1] == 0xFE) {
        char* o = (char*)malloc((size_t)n * 2 + 4);
        if (!o) return NULL;
        mu_utf16_to_utf8(in + 2, n - 2, 0, o, n * 2 + 2);
        return o;
    }
    if (n >= 2 && in[0] == 0xFE && in[1] == 0xFF) {
        char* o = (char*)malloc((size_t)n * 2 + 4);
        if (!o) return NULL;
        mu_utf16_to_utf8(in + 2, n - 2, 1, o, n * 2 + 2);
        return o;
    }
    int cs = charset;
    if (cs == SUB_CHARSET_AUTO) cs = valid_utf8(in, n) ? SUB_CHARSET_UTF8 : SUB_CHARSET_GBK;
    if (cs == SUB_CHARSET_UTF8) {
        char* o = (char*)malloc((size_t)n + 1);
        if (!o) return NULL;
        memcpy(o, in, (size_t)n);
        o[n] = 0;
        return o;
    }
    if (cs == SUB_CHARSET_LATIN1) {
        char* o = (char*)malloc((size_t)n * 2 + 2);
        if (!o) return NULL;
        latin1_to_utf8(in, n, o, n * 2);
        return o;
    }
    int tn = 0;
    const CsPair* tb = table_for(cs, &tn);
    if (!tb) return decode_bytes(in, n, SUB_CHARSET_UTF8);
    char* o = (char*)malloc((size_t)n * 3 + 4);
    if (!o) return NULL;
    int off = 0, i = 0;
    while (i < n) {
        unsigned c = in[i];
        if (c < 0x80) { off = utf8_append(o, off, n * 3 + 2, c); i++; continue; }
        if (i + 1 < n) {
            unsigned code = (c << 8) | in[i + 1];
            uint16_t u;
            if (cs_lookup(tb, tn, code, &u)) {
                off = utf8_append(o, off, n * 3 + 2, u);
                i += 2;
                continue;
            }
        }
        off = utf8_append(o, off, n * 3 + 2, '?');
        i++;
    }
    o[off] = 0;
    return o;
}

/* ---------------- event store ---------------- */
static void event_add_locked(double start, double end, const char* text)
{
    if (!text || !*text) return;
    if (end < start) { double t = start; start = end; end = t; }
    if (!g_ev) {
        g_cap = 256;
        g_ev = (SubEvent*)malloc(sizeof(SubEvent) * g_cap);
        if (!g_ev) { g_cap = 0; return; }
    }
    if (g_n >= SUB_MAX_EVENTS) return;
    if (g_n >= g_cap) {
        int ncap = g_cap * 2;
        if (ncap > SUB_MAX_EVENTS) ncap = SUB_MAX_EVENTS;
        SubEvent* ne = (SubEvent*)realloc(g_ev, sizeof(SubEvent) * ncap);
        if (!ne) return;
        g_ev = ne; g_cap = ncap;
    }
    g_ev[g_n].start = start;
    g_ev[g_n].end = end;
    g_ev[g_n].text = strdup(text);
    if (!g_ev[g_n].text) return;
    g_n++;
}

static void strip_braces(char* s)
{
    /* remove ASS override blocks {...} and simple html tags <...> */
    char* r = s;
    char* w = s;
    while (*r) {
        if (*r == '{') {
            char* e = strchr(r, '}');
            if (e) { r = e + 1; continue; }
        }
        if (*r == '<') {
            char* e = strchr(r, '>');
            if (e && e - r < 16) { r = e + 1; continue; }
        }
        *w++ = *r++;
    }
    *w = 0;
}

static void normalize_text(const char* in, char* out, int cap)
{
    int o = 0;
    size_t n = strlen(in);
    for (size_t i = 0; i < n && o + 2 < cap; ) {
        if (in[i] == '\\' && (in[i + 1] == 'N' || in[i + 1] == 'n')) { out[o++] = '\n'; i += 2; continue; }
        if (in[i] == '\\' && in[i + 1] == 'h') { out[o++] = ' '; i += 2; continue; }
        if (in[i] == '\r') { i++; continue; }
        out[o++] = in[i++];
    }
    out[o] = 0;
    strip_braces(out);
    /* trim */
    char* p = out;
    while (*p == ' ' || *p == '\t' || *p == '\n') p++;
    if (p != out) memmove(out, p, strlen(p) + 1);
    size_t l = strlen(out);
    while (l && (out[l - 1] == ' ' || out[l - 1] == '\t' || out[l - 1] == '\n')) out[--l] = 0;
    /* collapse --- inside blank lines */
    o = 0;
    for (size_t i = 0; out[i]; i++) {
        if (out[i] == '\n' && o > 0 && out[o - 1] == '\n') continue;
        out[o++] = out[i];
    }
    out[o] = 0;
}

static double parse_ass_time(const char* s)
{
    int h = 0, m = 0, sec = 0, cs = 0;
    while (*s == ' ') s++;
    char sep = 0;
    if (sscanf(s, "%d:%d:%d%c%d", &h, &m, &sec, &sep, &cs) >= 4) {
        if (sep == '.' || sep == ',' || sep == ':') return h * 3600.0 + m * 60.0 + sec + cs / 100.0;
        return h * 3600.0 + m * 60.0 + sec;
    }
    return -1;
}

static void add_dialogue_text(double start, double end, const char* text)
{
    char norm[SUB_TEXT_MAX];
    normalize_text(text, norm, sizeof(norm));
    if (!norm[0]) return;
    pthread_mutex_lock(&g_m);
    event_add_locked(start, end, norm);
    pthread_mutex_unlock(&g_m);
}

static void parse_dialogue_line(const char* line)
{
    while (*line == ' ') line++;
    if (strncasecmp(line, "Dialogue:", 9) != 0) return;
    line += 9;
    while (*line == ' ') line++;
    /* layer,start,end,style,name,marginl,marginr,marginv,effect,text */
    const char* fields[10];
    const char* p = line;
    for (int i = 0; i < 9; i++) {
        fields[i] = p;
        const char* c = strchr(p, ',');
        if (!c) return;
        p = c + 1;
    }
    fields[9] = p;   /* text (rest of line) */
    char ts[32], te[32];
    {
        const char* s0 = fields[1];
        const char* s1 = fields[2];
        size_t n0 = (size_t)(s1 - 1 - s0);
        if (n0 >= sizeof(ts)) n0 = sizeof(ts) - 1;
        memcpy(ts, s0, n0); ts[n0] = 0;
        const char* s2 = fields[3];
        size_t n1 = (size_t)(s2 - 1 - s1);
        if (n1 >= sizeof(te)) n1 = sizeof(te) - 1;
        memcpy(te, s1, n1); te[n1] = 0;
    }
    double start = parse_ass_time(ts), end = parse_ass_time(te);
    if (start < 0 || end < 0) return;
    add_dialogue_text(start, end, fields[9]);
}

void subs_add_dialogue(const char* line)
{
    if (!line || !*line) return;
    /* a rect may contain several lines separated by \r\n */
    const char* p = line;
    while (p && *p) {
        const char* nl = strpbrk(p, "\r\n");
        char buf[SUB_TEXT_MAX * 2];
        size_t n = nl ? (size_t)(nl - p) : strlen(p);
        if (n >= sizeof(buf)) n = sizeof(buf) - 1;
        memcpy(buf, p, n);
        buf[n] = 0;
        if (strncasecmp(buf, "Dialogue:", 9) == 0) {
            parse_dialogue_line(buf);
        }
        if (!nl) break;
        p = nl + 1;
        while (*p == '\r' || *p == '\n') p++;
    }
}

void subs_add_plain(double start, double end, const char* text)
{
    if (!text || !*text) return;
    if (strncasecmp(text, "Dialogue:", 9) == 0) { subs_add_dialogue(text); return; }
    add_dialogue_text(start, end, text);
}

void subs_reset(void)
{
    pthread_mutex_lock(&g_m);
    for (int i = 0; i < g_n; i++) free(g_ev[i].text);
    g_n = 0;
    g_label[0] = 0;
    pthread_mutex_unlock(&g_m);
}

void subs_init(void)
{
    g_ev = NULL; g_n = 0; g_cap = 0;
    g_label[0] = 0;
}

void subs_begin_stream(const char* label)
{
    subs_reset();
    snprintf(g_label, sizeof(g_label), "%s", label ? label : "");
}

const char* subs_label(void) { return g_label; }

int subs_count(void)
{
    pthread_mutex_lock(&g_m);
    int n = g_n;
    pthread_mutex_unlock(&g_m);
    return n;
}

int subs_active(double t, double delay, const char** out, int max)
{
    int n = 0;
    pthread_mutex_lock(&g_m);
    double tt = t - delay;
    for (int i = 0; i < g_n && n < max; i++) {
        if (tt >= g_ev[i].start && tt < g_ev[i].end) out[n++] = g_ev[i].text;
    }
    pthread_mutex_unlock(&g_m);
    return n;
}

/* ---------------- external file parsers ---------------- */
static double parse_srt_time(const char* s)
{
    int h = 0, m = 0, sec = 0, ms = 0;
    char sep = 0;
    while (*s == ' ') s++;
    int got = sscanf(s, "%d:%d:%d%c%d", &h, &m, &sec, &sep, &ms);
    if (got < 4) return -1;
    if (got == 4) return h * 3600.0 + m * 60.0 + sec;
    if (sep == ',') return h * 3600.0 + m * 60.0 + sec + ms / 1000.0;
    return h * 3600.0 + m * 60.0 + sec + ms / 100.0;
}

static int parse_srt(char* text)
{
    int count = 0;
    char* p = text;
    while (p && *p) {
        /* find the "-->" timing line */
        char* arrow = strstr(p, "-->");
        if (!arrow) break;
        char* ls = arrow;
        while (ls > p && ls[-1] != '\n') ls--;
        char t0[32] = { 0 }, t1[32] = { 0 };
        if (sscanf(ls, "%31s --> %31s", t0, t1) < 2) {
            p = arrow + 3;
            continue;
        }
        double start = parse_srt_time(t0), end = parse_srt_time(t1);
        /* text lines until blank line */
        char* nl = strchr(arrow, '\n');
        p = nl ? nl + 1 : NULL;
        char body[SUB_TEXT_MAX] = { 0 };
        int off = 0;
        while (p && *p) {
            char* e = strchr(p, '\n');
            size_t len = e ? (size_t)(e - p) : strlen(p);
            if (len == 0 || (len == 1 && p[0] == '\r')) {
                p = e ? e + 1 : NULL;
                break;
            }
            if (off + len + 2 < sizeof(body)) {
                if (off) body[off++] = '\n';
                memcpy(body + off, p, len);
                off += (int)len;
                body[off] = 0;
            }
            p = e ? e + 1 : NULL;
        }
        if (start >= 0 && end > start && body[0]) {
            char norm[SUB_TEXT_MAX];
            normalize_text(body, norm, sizeof(norm));
            if (norm[0]) {
                pthread_mutex_lock(&g_m);
                event_add_locked(start, end, norm);
                pthread_mutex_unlock(&g_m);
                count++;
            }
        }
    }
    return count;
}

static int parse_ass(char* text)
{
    int count = 0;
    char* p = text;
    while (p && *p) {
        char* nl = strchr(p, '\n');
        if (nl) *nl = 0;
        char* line = p;
        while (*line == ' ' || *line == '\t') line++;
        if (strncasecmp(line, "Dialogue:", 9) == 0) {
            char buf[SUB_TEXT_MAX * 2];
            snprintf(buf, sizeof(buf), "%s", line);
            int before = g_n;
            parse_dialogue_line(buf);
            if (g_n > before) count++;
        }
        p = nl ? nl + 1 : NULL;
    }
    return count;
}

int subs_load_file(const char* path, int charset_idx, int* count)
{
    if (count) *count = 0;
    subs_reset();
    size_t len = 0;
    char* raw = read_file(path, &len);
    if (!raw) return -1;
    char* txt = decode_bytes((const unsigned char*)raw, (int)len, charset_idx);
    free(raw);
    if (!txt) return -1;
    /* strip possible leading BOM char */
    char* start = txt;
    if ((unsigned char)start[0] == 0xEF && (unsigned char)start[1] == 0xBB && (unsigned char)start[2] == 0xBF) start += 3;
    int n = 0;
    if (strstr(start, "[Script Info]") || strstr(start, "[Events]")) n = parse_ass(start);
    else n = parse_srt(start);
    free(txt);
    if (n <= 0) {
        /* try the other parser as a fallback */
        /* (re-read not needed: most files are unambiguous) */
    }
    if (count) *count = n;
    return n > 0 ? 0 : -1;
}
