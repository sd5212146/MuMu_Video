// MuMuPlayer Switch - debug command channel (dev builds only, reuses TCP 28500)
// Protocol: one command per line. Supported:
//   KEY A|B|X|Y|L|R|ZL|ZR|UP|DOWN|LEFT|RIGHT|PLUS|MINUS   inject one press
//   HOLD A|...                                            inject a held release
//   DUMP                                                  print UI/player state
//   LOG [N] / LOGFILE [N]                                 tail sdmc log.txt
//   SCAN                                                  rescan the library now
//   PLAY <index>                                          jump the queue
// The build switch is Makefile DEBUG_CMD (set 0 for release, zero cost).
#ifndef MUMU_CMD_H
#define MUMU_CMD_H

#ifndef MUMU_DEBUG_CMD
#define MUMU_DEBUG_CMD 0
#endif

#define CMD_LINE_MAX 192

#if MUMU_DEBUG_CMD
void cmd_feed(const char* data, int len);   // called from the log thread
int  cmd_poll(char* out, int cap);          // called once per frame from main
#endif

#endif
