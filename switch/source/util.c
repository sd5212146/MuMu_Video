// MuMuPlayer Switch - helper implementation
#include "util.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <dirent.h>

char* str_trim(char* s)
{
    while (*s && isspace((unsigned char)*s)) s++;
    size_t n = strlen(s);
    while (n > 0 && isspace((unsigned char)s[n - 1])) s[--n] = 0;
    return s;
}

int has_suffix_ic(const char* s, const char* suf)
{
    size_t ls = strlen(s), lf = strlen(suf);
    if (lf > ls) return 0;
    for (size_t i = 0; i < lf; i++)
        if (tolower((unsigned char)s[ls - lf + i]) != tolower((unsigned char)suf[i])) return 0;
    return 1;
}

int has_any_suffix_ic(const char* s, const char* const* list, int n)
{
    for (int i = 0; i < n && list[i]; i++)
        if (has_suffix_ic(s, list[i])) return 1;
    return 0;
}

void str_lower_ascii(const char* src, char* dst, int cap)
{
    int i = 0;
    for (; src[i] && i + 1 < cap; i++) dst[i] = (char)tolower((unsigned char)src[i]);
    dst[i] = 0;
}

void path_dir(const char* path, char* out, int cap)
{
    const char* slash = NULL;
    for (const char* p = path; *p; p++)
        if (*p == '/' || *p == '\\') slash = p;
    if (!slash) { out[0] = 0; return; }
    int n = (int)(slash - path);
    if (n >= cap) n = cap - 1;
    memcpy(out, path, (size_t)n);
    out[n] = 0;
}

void path_base(const char* path, char* out, int cap)
{
    const char* slash = NULL;
    for (const char* p = path; *p; p++)
        if (*p == '/' || *p == '\\') slash = p;
    snprintf(out, cap, "%s", slash ? slash + 1 : path);
}

void path_stem(const char* path, char* out, int cap)
{
    path_base(path, out, cap);
    char* dot = strrchr(out, '.');
    if (dot && dot != out) *dot = 0;
}

void path_join(char* dst, int cap, const char* a, const char* b)
{
    if (!a || !*a) { snprintf(dst, cap, "%s", b ? b : ""); return; }
    size_t la = strlen(a);
    if (la && a[la - 1] == '/') snprintf(dst, cap, "%s%s", a, b ? b : "");
    else snprintf(dst, cap, "%s/%s", a, b ? b : "");
}

int path_exists(const char* p)
{
    struct stat st;
    return p && stat(p, &st) == 0;
}

int is_dir(const char* p)
{
    struct stat st;
    return p && stat(p, &st) == 0 && S_ISDIR(st.st_mode);
}

int mkdir_p(const char* path)
{
    char buf[512];
    snprintf(buf, sizeof(buf), "%s", path);
    for (char* p = buf + 1; *p; p++) {
        if (*p == '/') {
            *p = 0;
            mkdir(buf, 0777);
            *p = '/';
        }
    }
    mkdir(buf, 0777);
    return is_dir(buf);
}

uint64_t fnv64(const char* s)
{
    uint64_t h = 1469598103934665603ULL;
    for (const unsigned char* p = (const unsigned char*)s; *p; p++) {
        h ^= (uint64_t)*p;
        h *= 1099511628211ULL;
    }
    return h;
}

char* read_file(const char* path, size_t* len)
{
    FILE* fp = fopen(path, "rb");
    if (!fp) return NULL;
    fseek(fp, 0, SEEK_END);
    long sz = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    if (sz < 0) { fclose(fp); return NULL; }
    char* buf = (char*)malloc((size_t)sz + 1);
    if (!buf) { fclose(fp); return NULL; }
    size_t rd = fread(buf, 1, (size_t)sz, fp);
    buf[rd] = 0;
    fclose(fp);
    if (len) *len = rd;
    return buf;
}

int write_file(const char* path, const char* data, size_t len)
{
    FILE* fp = fopen(path, "wb");
    if (!fp) return -1;
    size_t wr = fwrite(data, 1, len, fp);
    fclose(fp);
    return wr == len ? 0 : -2;
}

int str_icontains(const char* hay, const char* needle)
{
    if (!hay || !needle || !*needle) return 0;
    size_t nl = strlen(needle);
    for (const char* p = hay; *p; p++) {
        size_t i = 0;
        while (i < nl && p[i] &&
               tolower((unsigned char)p[i]) == tolower((unsigned char)needle[i])) i++;
        if (i == nl) return 1;
    }
    return 0;
}

int mu_utf16_to_utf8(const unsigned char* src, int src_len, int be, char* dst, int cap)
{
    int o = 0, i = 0;
    if (src_len >= 2) {
        unsigned char b0 = be ? src[1] : src[0], b1 = be ? src[0] : src[1];
        uint32_t bom = ((uint32_t)b1 << 8) | b0;
        if (bom == 0xFEFF) i = 2;                     // BOM matches declared order
        else if (bom == 0xFFFE) { be = !be; i = 2; }   // swapped, flip and skip
    }
    while (i + 1 < src_len) {
        uint32_t u = be ? ((uint32_t)src[i] << 8 | src[i + 1])
                        : ((uint32_t)src[i + 1] << 8 | src[i]);
        i += 2;
        if (u >= 0xD800 && u <= 0xDBFF && i + 1 < src_len) {
            uint32_t l = be ? ((uint32_t)src[i] << 8 | src[i + 1])
                            : ((uint32_t)src[i + 1] << 8 | src[i]);
            if (l >= 0xDC00 && l <= 0xDFFF) {
                u = 0x10000 + ((u - 0xD800) << 10) + (l - 0xDC00);
                i += 2;
            }
        }
        if (u < 0x80) {
            if (o + 1 >= cap) break;
            dst[o++] = (char)u;
        } else if (u < 0x800) {
            if (o + 2 >= cap) break;
            dst[o++] = (char)(0xC0 | (u >> 6));
            dst[o++] = (char)(0x80 | (u & 0x3F));
        } else if (u < 0x10000) {
            if (o + 3 >= cap) break;
            dst[o++] = (char)(0xE0 | (u >> 12));
            dst[o++] = (char)(0x80 | ((u >> 6) & 0x3F));
            dst[o++] = (char)(0x80 | (u & 0x3F));
        } else {
            if (o + 4 >= cap) break;
            dst[o++] = (char)(0xF0 | (u >> 18));
            dst[o++] = (char)(0x80 | ((u >> 12) & 0x3F));
            dst[o++] = (char)(0x80 | ((u >> 6) & 0x3F));
            dst[o++] = (char)(0x80 | (u & 0x3F));
        }
    }
    if (o < cap) dst[o] = 0;
    return o;
}

int latin1_to_utf8(const unsigned char* src, int src_len, char* dst, int cap)
{
    int o = 0;
    for (int i = 0; i < src_len && src[i]; i++) {
        unsigned c = src[i];
        if (c < 0x80) {
            if (o + 1 >= cap) break;
            dst[o++] = (char)c;
        } else {
            if (o + 2 >= cap) break;
            dst[o++] = (char)(0xC0 | (c >> 6));
            dst[o++] = (char)(0x80 | (c & 0x3F));
        }
    }
    if (o < cap) dst[o] = 0;
    return o;
}

// minimal JSON scraping: "key" : "value" (handles \" escapes)
int json_get_string(const char* json, const char* key, char* out, size_t outcap)
{
    if (!json || !key || !out) return 0;
    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char* p = strstr(json, pat);
    if (!p) return 0;
    p += strlen(pat);
    while (*p && *p != ':') p++;
    if (*p != ':') return 0;
    p++;
    while (*p && isspace((unsigned char)*p)) p++;
    if (*p != '"') return 0;
    p++;
    size_t i = 0;
    while (*p && *p != '"' && i + 1 < outcap) {
        if (*p == '\\' && p[1]) {
            p++;
            if (*p == 'n') { out[i++] = '\n'; p++; continue; }
            if (*p == 'r') { p++; continue; }
            if (*p == 'u') {
                // \uXXXX -> utf-8 (bmp only, enough for CJK lyrics/titles)
                unsigned v = 0;
                for (int k = 1; k <= 4 && p[k]; k++) {
                    char c = (char)p[k];
                    v <<= 4;
                    if (c >= '0' && c <= '9') v |= (unsigned)(c - '0');
                    else if (c >= 'a' && c <= 'f') v |= (unsigned)(c - 'a' + 10);
                    else if (c >= 'A' && c <= 'F') v |= (unsigned)(c - 'A' + 10);
                }
                p += 5;
                if (v < 0x80) { if (i + 1 < outcap) out[i++] = (char)v; }
                else if (v < 0x800) {
                    if (i + 2 < outcap) {
                        out[i++] = (char)(0xC0 | (v >> 6));
                        out[i++] = (char)(0x80 | (v & 0x3F));
                    }
                } else {
                    if (i + 3 < outcap) {
                        out[i++] = (char)(0xE0 | (v >> 12));
                        out[i++] = (char)(0x80 | ((v >> 6) & 0x3F));
                        out[i++] = (char)(0x80 | (v & 0x3F));
                    }
                }
                continue;
            }
        }
        out[i++] = *p++;
    }
    out[i] = 0;
    return 1;
}

int json_get_number(const char* json, const char* key, double* out)
{
    if (!json || !key || !out) return 0;
    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char* p = strstr(json, pat);
    if (!p) return 0;
    p += strlen(pat);
    while (*p && *p != ':') p++;
    if (*p != ':') return 0;
    p++;
    while (*p && isspace((unsigned char)*p)) p++;
    char* end = NULL;
    double v = strtod(p, &end);
    if (end == p) return 0;
    *out = v;
    return 1;
}
