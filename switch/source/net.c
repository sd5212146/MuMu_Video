// MuMuPlayer Switch - network helper implementation (ported from MuMu TV)
#include "net.h"
#include "log.h"
#include <switch.h>
#include <curl/curl.h>
#include <libavformat/avformat.h>
#include <string.h>
#include <stdlib.h>

#define FETCH_UA "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " \
                 "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

typedef struct { char* buf; size_t cap; size_t len; } Sink;

static size_t write_cb(void* ptr, size_t size, size_t nmemb, void* userp)
{
    Sink* s = (Sink*)userp;
    size_t add = size * nmemb;
    if (s->len + add >= s->cap) add = (s->cap > s->len + 1) ? (s->cap - s->len - 1) : 0;
    if (add) { memcpy(s->buf + s->len, ptr, add); s->len += add; }
    return size * nmemb;
}

static volatile int g_abort = 0;

void net_abort(void) { g_abort = 1; }

static int xfer_cb(void* p, curl_off_t dt, curl_off_t dn, curl_off_t ut, curl_off_t un)
{
    (void)p; (void)dt; (void)dn; (void)ut; (void)un;
    return g_abort ? 1 : 0;      // non-zero aborts an in-flight transfer (fast exit)
}

void net_init(void)
{
    g_abort = 0;
    // libnx defaults to only 3 BSD sessions; every blocking socket call holds one.
    // A player + log server + fetch workers needs the maximum (see MuMu TV pitfall 37).
    SocketInitConfig scfg = *socketGetDefaultInitConfig();
    scfg.num_bsd_sessions = 16;
    socketInitialize(&scfg);
    nxlinkStdio();
    avformat_network_init();
    curl_global_init(CURL_GLOBAL_ALL);
}

void net_exit(void)
{
    curl_global_cleanup();
    avformat_network_deinit();
    socketExit();
}

// per-thread persistent handle: curl_easy_reset keeps the connection/DNS cache,
// so repeated lookups to the same host skip the TLS handshake
static __thread CURL* t_curl = NULL;

static long fetch_once(const char* url, const char* referer, char* out, size_t outcap)
{
    if (!t_curl) {
        t_curl = curl_easy_init();
        if (!t_curl) return -1;
    } else {
        curl_easy_reset(t_curl);
    }
    CURL* curl = t_curl;
    Sink sink = { out, outcap, 0 };
    out[0] = 0;

    curl_easy_setopt(curl, CURLOPT_URL, url);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_cb);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &sink);
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(curl, CURLOPT_MAXREDIRS, 5L);
    curl_easy_setopt(curl, CURLOPT_USERAGENT, FETCH_UA);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 15L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 8L);
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
    curl_easy_setopt(curl, CURLOPT_DNS_CACHE_TIMEOUT, 300L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPALIVE, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);   // no system CA store on nro
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
    curl_easy_setopt(curl, CURLOPT_ACCEPT_ENCODING, "");
    curl_easy_setopt(curl, CURLOPT_NOPROGRESS, 0L);
    curl_easy_setopt(curl, CURLOPT_XFERINFOFUNCTION, xfer_cb);
    if (referer && *referer) curl_easy_setopt(curl, CURLOPT_REFERER, referer);

    CURLcode res = curl_easy_perform(curl);
    long code = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &code);
    double tt = 0; curl_easy_getinfo(curl, CURLINFO_TOTAL_TIME, &tt);
    if (res != CURLE_OK) {
        mlog("net FAIL curl=%d(%s) t=%ldms url=%s", res, curl_easy_strerror(res),
             (long)(tt * 1000.0), url);
        return -1;
    }
    if (code >= 400) {
        mlog("net FAIL http=%ld url=%s", code, url);
        return -1;
    }
    out[sink.len] = 0;
    return (long)sink.len;
}

long net_fetch(const char* url, char* out, size_t outcap)
{
    if (!url || !out || outcap < 2) return -1;
    long n = fetch_once(url, NULL, out, outcap);
    if (n < 0 && strncmp(url, "https://", 8) == 0) {
        char alt[1200];
        snprintf(alt, sizeof(alt), "http://%s", url + 8);
        n = fetch_once(alt, NULL, out, outcap);
    }
    return n;
}

long net_fetch_hdr(const char* url, const char* referer, char* out, size_t outcap)
{
    if (!url || !out || outcap < 2) return -1;
    return fetch_once(url, referer, out, outcap);
}

int net_is_up(void)
{
    static int inited = -1;
    if (inited < 0) inited = R_SUCCEEDED(nifmInitialize(NifmServiceType_User)) ? 1 : 0;
    if (!inited) return 0;
    NifmInternetConnectionType type;
    NifmInternetConnectionStatus status;
    u32 strength = 0;
    Result rc = nifmGetInternetConnectionStatus(&type, &strength, &status);
    return R_SUCCEEDED(rc) && status == NifmInternetConnectionStatus_Connected;
}
