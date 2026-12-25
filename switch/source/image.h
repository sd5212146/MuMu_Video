// MuMuVideo Switch - image decoding (jpeg/png) + LRU cache + background workers
// Key forms understood by the worker:
//   img:<path>    decode an image file (thumbnails, logos, ...)
//   txt:<path>    stored as raw utf-8 bytes (rgba=NULL)
#ifndef MUMU_IMAGE_H
#define MUMU_IMAGE_H
#include "gfx.h"

int  img_decode_mem(const unsigned char* data, size_t len, Img* out);
void img_free(Img* im);

// main thread: lock the cache for the whole frame (workers may not evict)
void img_frame_begin(void);
void img_frame_end(void);

// synchronous fetch (main thread only, used for the current cover)
const Img* img_get(const char* key);
// asynchronous: queue + peek
void         img_prefetch(const char* key);
const Img*   img_peek(const char* key);
int          img_known(const char* key);       // queued or cached (no re-queue spam)
void         img_prefetch_clear(void);
void         img_prefetch_pause(int on);
// insert already-downloaded bytes (online cover fetch runs in its own worker)
int          img_put_bytes(const char* key, const unsigned char* data, size_t len);
// raw text variant (lyrics): store file content, no decode
const char*  img_get_text(const char* key);

void img_workers_start(void);
void img_workers_stop(void);
void img_cache_clear(void);

#endif
