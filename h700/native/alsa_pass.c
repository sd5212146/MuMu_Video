/*
 * alsa_pass —— ALSA 纯转发层(LD_PRELOAD 挂载;不改参数/不改返回值、不写日志)。
 *
 * 用途: 修 TPlayer 后端的 4 倍速(4x)问题 —— hw_params 后采样率被顶成 192000
 * (period/buffer 也 ×4)。实测挂上这层“多一次转发”后 hw_params 稳定落到 48000
 * (rate=1.00x), 拿掉就 4x; 机制未完全明(疑似时序/竞态), 见 Dev/notes/video-h700.md。
 *
 * 拦截 libtplayer 用到的 12 个 snd_pcm_* 调用, 经 dlopen("libasound.so.2")+dlsym
 * 取真函数原样转发。⚠ 不能链接 -lasound(否则 dlsym 可能拿到自己)。
 * 编译: gcc -O2 -shared -fPIC -o alsa_pass.so alsa_pass.c -ldl
 */
#define _GNU_SOURCE
#include <dlfcn.h>

static void *g_alsa;

static void *sym(const char *name)
{
    void *p = 0;
    if (!g_alsa)
        g_alsa = dlopen("libasound.so.2", RTLD_LAZY | RTLD_GLOBAL);
    if (g_alsa)
        p = dlsym(g_alsa, name);
    if (!p)
        p = dlsym(RTLD_NEXT, name);
    return p;
}

int snd_pcm_open(void **pcm, const char *name, int stream, int mode)
{
    static int (*real)(void **, const char *, int, int);
    if (!real) real = (int (*)(void **, const char *, int, int))sym("snd_pcm_open");
    if (!real) return -38;
    return real(pcm, name, stream, mode);
}

int snd_pcm_hw_params_set_access(void *pcm, void *p, int a)
{
    static int (*real)(void *, void *, int);
    if (!real) real = (int (*)(void *, void *, int))sym("snd_pcm_hw_params_set_access");
    if (!real) return -38;
    return real(pcm, p, a);
}

int snd_pcm_hw_params_set_format(void *pcm, void *p, int f)
{
    static int (*real)(void *, void *, int);
    if (!real) real = (int (*)(void *, void *, int))sym("snd_pcm_hw_params_set_format");
    if (!real) return -38;
    return real(pcm, p, f);
}

int snd_pcm_hw_params_set_channels_near(void *pcm, void *p, unsigned int *v)
{
    static int (*real)(void *, void *, unsigned int *);
    if (!real) real = (int (*)(void *, void *, unsigned int *))sym("snd_pcm_hw_params_set_channels_near");
    if (!real) return -38;
    return real(pcm, p, v);
}

int snd_pcm_hw_params_set_rate_near(void *pcm, void *p, unsigned int *v, int *d)
{
    static int (*real)(void *, void *, unsigned int *, int *);
    if (!real) real = (int (*)(void *, void *, unsigned int *, int *))sym("snd_pcm_hw_params_set_rate_near");
    if (!real) return -38;
    return real(pcm, p, v, d);
}

int snd_pcm_hw_params_set_period_size_near(void *pcm, void *p, unsigned long *v, int *d)
{
    static int (*real)(void *, void *, unsigned long *, int *);
    if (!real) real = (int (*)(void *, void *, unsigned long *, int *))sym("snd_pcm_hw_params_set_period_size_near");
    if (!real) return -38;
    return real(pcm, p, v, d);
}

int snd_pcm_hw_params_set_periods_near(void *pcm, void *p, unsigned int *v, int *d)
{
    static int (*real)(void *, void *, unsigned int *, int *);
    if (!real) real = (int (*)(void *, void *, unsigned int *, int *))sym("snd_pcm_hw_params_set_periods_near");
    if (!real) return -38;
    return real(pcm, p, v, d);
}

int snd_pcm_hw_params(void *pcm, void *p)
{
    static int (*real)(void *, void *);
    if (!real) real = (int (*)(void *, void *))sym("snd_pcm_hw_params");
    if (!real) return -38;
    return real(pcm, p);
}

int snd_pcm_prepare(void *pcm)
{
    static int (*real)(void *);
    if (!real) real = (int (*)(void *))sym("snd_pcm_prepare");
    if (!real) return -38;
    return real(pcm);
}

int snd_pcm_drop(void *pcm)
{
    static int (*real)(void *);
    if (!real) real = (int (*)(void *))sym("snd_pcm_drop");
    if (!real) return -38;
    return real(pcm);
}

int snd_pcm_pause(void *pcm, int en)
{
    static int (*real)(void *, int);
    if (!real) real = (int (*)(void *, int))sym("snd_pcm_pause");
    if (!real) return -38;
    return real(pcm, en);
}

long snd_pcm_writei(void *pcm, const void *buf, unsigned long size)
{
    static long (*real)(void *, const void *, unsigned long);
    if (!real) real = (long (*)(void *, const void *, unsigned long))sym("snd_pcm_writei");
    if (!real) return -38;
    return real(pcm, buf, size);
}
