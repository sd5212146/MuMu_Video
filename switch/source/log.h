// MuMuPlayer Switch - debug log: stdout (nxlink) + ring buffer + TCP 28500 + sdmc log.txt
#ifndef MUMU_LOG_H
#define MUMU_LOG_H
#include <stdio.h>

void log_init(void);
void mlog(const char* fmt, ...);
// TCP log/debug-cmd server, must be started after net_init()
int  log_net_start(int port);
void log_net_stop(void);
FILE* log_get_fp(void);
void  log_reopen(void);

#endif
