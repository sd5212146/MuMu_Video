// MuMuPlayer Switch - debug command queue implementation
#include "cmd.h"

#if MUMU_DEBUG_CMD
#include "log.h"
#include <stdio.h>
#include <string.h>
#include <pthread.h>

#define CMDQ_N 8
static char g_q[CMDQ_N][CMD_LINE_MAX];
static int  g_qh = 0, g_qt = 0, g_qn = 0;
static pthread_mutex_t g_qm = PTHREAD_MUTEX_INITIALIZER;
static char g_line[CMD_LINE_MAX];
static int  g_llen = 0;

void cmd_feed(const char* data, int len)
{
    for (int i = 0; i < len; i++) {
        char ch = data[i];
        if (ch == '\r') continue;
        if (ch == '\n' || ch == 0) {
            g_line[g_llen] = 0;
            if (g_llen > 0) {
                int ok = 0;
                pthread_mutex_lock(&g_qm);
                if (g_qn < CMDQ_N) {
                    snprintf(g_q[g_qt], CMD_LINE_MAX, "%s", g_line);
                    g_qt = (g_qt + 1) % CMDQ_N;
                    g_qn++;
                    ok = 1;
                }
                pthread_mutex_unlock(&g_qm);
                if (ok) mlog("cmd recv: %s", g_line);
                else    mlog("cmd queue full, drop: %s", g_line);
            }
            g_llen = 0;
        } else if (g_llen < CMD_LINE_MAX - 1) {
            g_line[g_llen++] = ch;
        }
    }
}

int cmd_poll(char* out, int cap)
{
    int r = 0;
    pthread_mutex_lock(&g_qm);
    if (g_qn > 0) {
        snprintf(out, (size_t)cap, "%s", g_q[g_qh]);
        g_qh = (g_qh + 1) % CMDQ_N;
        g_qn--;
        r = 1;
    }
    pthread_mutex_unlock(&g_qm);
    return r;
}
#else
typedef int cmd_dummy_t;
#endif
