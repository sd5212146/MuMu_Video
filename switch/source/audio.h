// MuMuPlayer Switch - streaming audio output (libaudren, 48kHz stereo s16)
#ifndef MUMU_AUDIO_H
#define MUMU_AUDIO_H
#include <stdint.h>

int  audio_start(void);
void audio_exit(void);
// interleaved s16 stereo; never blocks long (overwrites oldest on overflow)
void audio_push(const int16_t* interleaved, int frames);
void audio_flush(void);
// stop/start the audren voice WITHOUT discarding the software ring, so pause is
// near-instant and resume continues seamlessly from the buffered position.
void audio_pause(void);
void audio_resume(void);
void audio_set_volume(float v01);
float audio_get_volume(void);
int  audio_running(void);
int  audio_buffered_ms(void);
int  audio_latency_ms(void);
void audio_diag(void);

#endif
