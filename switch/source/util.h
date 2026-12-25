// MuMuPlayer Switch - small helpers (strings, files, utf, hash)
#ifndef MUMU_UTIL_H
#define MUMU_UTIL_H
#include <stddef.h>
#include <stdint.h>

char*   str_trim(char* s);
int     has_suffix_ic(const char* s, const char* suf);
int     has_any_suffix_ic(const char* s, const char* const* list, int n);
void    str_lower_ascii(const char* src, char* dst, int cap);
void    path_dir(const char* path, char* out, int cap);
void    path_base(const char* path, char* out, int cap);
void    path_stem(const char* path, char* out, int cap);
void    path_join(char* dst, int cap, const char* a, const char* b);
int     path_exists(const char* p);
int     is_dir(const char* p);
int     mkdir_p(const char* path);
uint64_t fnv64(const char* s);

// read whole file; returns malloc'ed NUL-terminated buffer or NULL
char*   read_file(const char* path, size_t* len);
int     write_file(const char* path, const char* data, size_t len);

// utf-16 (LE or BE, with/without BOM) -> utf-8. returns bytes written
// (prefixed to avoid clashing with libnx's utf16_to_utf8 in switch/runtime/util/utf.h)
int     mu_utf16_to_utf8(const unsigned char* src, int src_len, int be, char* dst, int cap);
// latin1 / cp1252-ish byte string -> utf-8
int     latin1_to_utf8(const unsigned char* src, int src_len, char* dst, int cap);

// minimal JSON scraping (flat "key":"value" / "key":number lookups)
int     json_get_string(const char* json, const char* key, char* out, size_t outcap);
int     json_get_number(const char* json, const char* key, double* out);

// case-insensitive substring search (newlib has no strcasestr)
int     str_icontains(const char* hay, const char* needle);

// percent-encoding for query strings
void    url_encode(const char* s, char* out, int cap);

#endif
