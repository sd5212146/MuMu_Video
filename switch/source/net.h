// MuMuPlayer Switch - network init + fetch helper (libcurl over mbedtls)
#ifndef MUMU_NET_H
#define MUMU_NET_H
#include <stddef.h>

// socketInitialize (16 BSD sessions!) + nxlinkStdio + avformat_network_init + curl_global_init
void net_init(void);
void net_exit(void);
// abort in-flight curl transfers so worker threads join fast on exit
void net_abort(void);

// GET url into out (NUL terminated, binary safe up to outcap-1).
// Returns byte count or -1. https falls back to http when TLS fails.
long net_fetch(const char* url, char* out, size_t outcap);
// same but with a Referer header (music.163.com rejects requests without it)
long net_fetch_hdr(const char* url, const char* referer, char* out, size_t outcap);

// 1 when nifm reports an internet connection (used by the status bar)
int  net_is_up(void);

#endif
