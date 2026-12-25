// MuMuVideo Switch - debug log implementation (ported from the MuMu TV build)
// One thread per client, ring buffer with wrap-aware cursor, separate file lock
// so a slow SD write cannot stall the log stream (see Remember pitfall 30/38).
#include "log.h"
#include "cmd.h"
#include <switch.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#include <errno.h>
#include <pthread.h>
#include <unistd.h>
#include <sys/stat.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <netinet/in.h>
#include <arpa/inet.h>

#define LOGBUF_CAP (128 * 1024)
static char     g_rb[LOGBUF_CAP];
static unsigned g_w = 0;
static unsigned long long g_total = 0;
static pthread_mutex_t g_lk = PTHREAD_MUTEX_INITIALIZER;    // ring buffer
static pthread_mutex_t g_flk = PTHREAD_MUTEX_INITIALIZER;   // sdmc file
static FILE*    g_fp = NULL;
static int      g_sockfd = -1;
static pthread_t g_thr;
static volatile int g_run = 0;
static volatile int g_clients = 0;
static int g_cfd[8] = { -1, -1, -1, -1, -1, -1, -1, -1 };
static pthread_mutex_t g_clk = PTHREAD_MUTEX_INITIALIZER;
static int g_ready = 0;      // file/ring only armed after log_init()

void log_init(void)
{
    pthread_mutex_lock(&g_flk);
    int r1 = mkdir("sdmc:/switch", 0777);
    int r2 = mkdir("sdmc:/switch/MuMuVideo", 0777);
    if (!g_fp) {
        g_fp = fopen("sdmc:/switch/MuMuVideo/log.txt", "a+");
        if (!g_fp) g_fp = fopen("/switch/MuMuVideo/log.txt", "a+");
    }
    int ok = (g_fp != 0);
    if (g_fp) { fprintf(g_fp, "\n===== boot =====\n"); fflush(g_fp); }
    pthread_mutex_unlock(&g_flk);
    g_ready = 1;
    mlog("log_init: mkdir(%d,%d) fp=%s errno=%d", r1, r2, ok ? "OK" : "FAIL", ok ? 0 : errno);
}

void mlog(const char* fmt, ...)
{
    char buf[512];
    va_list va;
    va_start(va, fmt);
    vsnprintf(buf, sizeof(buf), fmt, va);
    va_end(va);

    printf("[mumu] %s\n", buf);      // captured by nxlink
    if (!g_ready) return;

    char line[560];
    int n = snprintf(line, sizeof(line), "[%ld] %s\n", (long)time(NULL), buf);
    if (n < 0) n = 0;
    if (n >= (int)sizeof(line)) n = (int)sizeof(line) - 1;

    pthread_mutex_lock(&g_lk);
    for (int i = 0; i < n; i++) { g_rb[g_w] = line[i]; if (++g_w >= LOGBUF_CAP) g_w = 0; }
    g_total += (unsigned long long)n;
    pthread_mutex_unlock(&g_lk);

    pthread_mutex_lock(&g_flk);
    if (!g_fp) g_fp = fopen("sdmc:/switch/MuMuVideo/log.txt", "a+");
    if (g_fp) { fputs(line, g_fp); fflush(g_fp); }
    pthread_mutex_unlock(&g_flk);
}

static int send_all(int c, const char* p, size_t n)
{
    while (n > 0) {
        fd_set wf; FD_ZERO(&wf); FD_SET(c, &wf);
        struct timeval tv = { 1, 0 };
        if (select(c + 1, NULL, &wf, NULL, &tv) <= 0) return -1;
        ssize_t s = send(c, p, n, 0);
        if (s <= 0) return -1;
        p += s; n -= (size_t)s;
    }
    return 0;
}

static void* log_client(void* arg)
{
    int c = (int)(intptr_t)arg;
    unsigned long long cursor = 0;
    int started = 0;
    pthread_mutex_lock(&g_clk);
    for (int i = 0; i < 8; i++) if (g_cfd[i] < 0) { g_cfd[i] = c; break; }
    pthread_mutex_unlock(&g_clk);
    while (g_run) {
        for (;;) {
            char tmp[4096];
            size_t n = 0;
            if (pthread_mutex_trylock(&g_lk) != 0) break;
            unsigned long long total = g_total;
            unsigned long long avail = total < LOGBUF_CAP ? total : LOGBUF_CAP;
            unsigned long long begin = total - avail;
            if (!started) { cursor = begin; started = 1; }
            if (cursor < begin) cursor = begin;
            if (cursor < total) {
                unsigned long long pos = cursor % LOGBUF_CAP;
                unsigned long long remain = total - cursor;
                if (remain > sizeof(tmp)) remain = sizeof(tmp);
                size_t n1 = LOGBUF_CAP - (size_t)pos;
                if (n1 > (size_t)remain) n1 = (size_t)remain;
                memcpy(tmp, g_rb + pos, n1);
                if (remain > n1) memcpy(tmp + n1, g_rb, (size_t)remain - n1);
                n = (size_t)remain;
                cursor += remain;
            }
            pthread_mutex_unlock(&g_lk);
            if (!n) break;
            if (send_all(c, tmp, n) != 0) goto done;
        }
        fd_set rf; FD_ZERO(&rf); FD_SET(c, &rf);
        struct timeval tv = { 0, 100000 };
        if (select(c + 1, &rf, NULL, NULL, &tv) > 0) {
            char junk[128];
            ssize_t rn = recv(c, junk, sizeof(junk), 0);   // real read, never MSG_PEEK
            if (rn <= 0) break;
#if MUMU_DEBUG_CMD
            cmd_feed(junk, (int)rn);
#endif
        }
    }
done:
    pthread_mutex_lock(&g_clk);
    for (int i = 0; i < 8; i++) if (g_cfd[i] == c) { g_cfd[i] = -1; break; }
    pthread_mutex_unlock(&g_clk);
    close(c);
    g_clients--;
    return NULL;
}

static void* log_server(void* arg)
{
    (void)arg;
    while (g_run) {
        struct sockaddr_in cli; socklen_t cl = sizeof(cli);
        int c = accept(g_sockfd, (struct sockaddr*)&cli, &cl);
        if (c < 0) { if (!g_run) break; usleep(200000); continue; }
        if (g_clients >= 4) { close(c); continue; }
        g_clients++;
        pthread_attr_t at; pthread_attr_init(&at);
        pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
        pthread_attr_setstacksize(&at, 256 * 1024);
        pthread_t t;
        if (pthread_create(&t, &at, log_client, (void*)(intptr_t)c) != 0) { close(c); g_clients--; }
        pthread_attr_destroy(&at);
    }
    return NULL;
}

int log_net_start(int port)
{
    g_sockfd = socket(AF_INET, SOCK_STREAM, 0);
    if (g_sockfd < 0) return -1;
    int yes = 1;
    setsockopt(g_sockfd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
    struct sockaddr_in a; memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    a.sin_port = htons(port);
    if (bind(g_sockfd, (struct sockaddr*)&a, sizeof(a)) < 0) { close(g_sockfd); g_sockfd = -1; return -2; }
    if (listen(g_sockfd, 4) < 0) { close(g_sockfd); g_sockfd = -1; return -3; }
    g_run = 1;
    if (pthread_create(&g_thr, NULL, log_server, NULL) != 0) {
        g_run = 0; close(g_sockfd); g_sockfd = -1; return -4;
    }
    mlog("log TCP server on :%d", port);
    return 0;
}

void log_net_stop(void)
{
    if (!g_run) return;
    g_run = 0;
    if (g_sockfd >= 0) { shutdown(g_sockfd, SHUT_RDWR); close(g_sockfd); g_sockfd = -1; }
    pthread_join(g_thr, NULL);
    /* client handlers are detached: wake them and wait until all are gone,
     * otherwise they outlive the module when the new-ABI exit swaps NROs */
    pthread_mutex_lock(&g_clk);
    for (int i = 0; i < 8; i++) if (g_cfd[i] >= 0) shutdown(g_cfd[i], SHUT_RDWR);
    pthread_mutex_unlock(&g_clk);
    for (int i = 0; i < 400 && g_clients > 0; i++) usleep(5000);
    pthread_mutex_lock(&g_flk);
    if (g_fp) { fclose(g_fp); g_fp = NULL; }
    pthread_mutex_unlock(&g_flk);
}

FILE* log_get_fp(void) { return g_fp; }
void log_reopen(void)
{
    if (g_fp) fseek(g_fp, 0, SEEK_END);
}
