#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设备日志:写入 /userdata/mu_video/log/mu_video.log(带轮转),便于事后调试。

记录内容:启动环境与配置、SDL/mpv/输入设备状态、按键事件、页面切换、
在线获取结果、异常栈、退出原因。写失败时自动降级为仅打印到 stdout,
绝不影响播放。
"""
import os
import sys
import time
import traceback

from . import config

MAX_BYTES = 512 * 1000          # 单文件上限 500KB
KEEP = 2                        # 保留 mu_video.log.1 / .2
_enabled = True
_path = None
_t0 = 0.0
_counts = {"key": 0, "err": 0}


def _rotate():
    try:
        if not _path or not os.path.isfile(_path):
            return
        if os.path.getsize(_path) < MAX_BYTES:
            return
        oldest = "%s.%d" % (_path, KEEP)
        if os.path.exists(oldest):
            os.remove(oldest)
        for i in range(KEEP - 1, 0, -1):
            src = "%s.%d" % (_path, i)
            if os.path.exists(src):
                os.rename(src, "%s.%d" % (_path, i + 1))
        os.rename(_path, "%s.1" % _path)
    except Exception:
        pass


def init(extra=None):
    """初始化日志并写一条启动摘要。"""
    global _path, _enabled, _t0
    _t0 = time.time()
    _path = config.LOG_FILE
    try:
        d = os.path.dirname(_path)
        if d:
            os.makedirs(d, exist_ok=True)
        _rotate()
        with open(_path, "a", encoding="utf-8") as f:
            f.write("")
    except Exception as e:
        _enabled = False
        print("[logger] 不可用,降级为 stdout:", e)
    log("==== %s v%s 启动 (pid=%s) ====" % (config.APP_NAME, config.VERSION, os.getpid()))
    log("env OFFSCREEN=%s PYSDL2_DLL_PATH=%s python=%s" % (
        config.OFFSCREEN, os.environ.get("PYSDL2_DLL_PATH"),
        sys.version.split()[0]))
    log("paths RUNTIME=%s VIDEO=%s" % (config.RUNTIME_DIR, ",".join(config.VIDEO_ROOTS)))
    if extra:
        for k, v in extra.items():
            log("  %s = %s" % (k, v))
    return _enabled


def log(msg, level="I"):
    line = "[%s] %s %s" % (level, "%.1fs" % (time.time() - _t0) if _t0 else
                           time.strftime("%H:%M:%S"), msg)
    print(line)
    if not _enabled or not _path:
        return
    try:
        with open(_path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%m-%d %H:%M:%S"), line))
    except Exception:
        pass


def key(name):
    """按键事件(合并计数,避免刷屏)。"""
    _counts["key"] += 1
    if _counts["key"] <= 40 or _counts["key"] % 20 == 0:
        log("key #%d %s" % (_counts["key"], name), "K")


def heartbeat(fields):
    """周期状态快照,一行写尽现场排障要的信息。
    字段顺序固定,方便 grep/对比。"""
    order = ("page", "mode", "pos", "dur", "play", "load",
             "fps", "idx", "err")
    parts = []
    for k in order:
        if k in fields:
            parts.append("%s=%s" % (k, fields[k]))
    for k, v in fields.items():
        if k not in order:
            parts.append("%s=%s" % (k, v))
    log("heartbeat " + " ".join(parts), "H")
    return True


def error(where, exc=None):
    _counts["err"] += 1
    if exc is not None:
        log("ERROR %s: %r" % (where, exc), "E")
        try:
            detail = "".join(traceback.format_exception_only(
                type(exc), exc)).strip()
            if detail:
                log("  %s" % detail, "E")
        except Exception:
            pass
    else:
        log("ERROR %s" % where, "E")


def stats():
    return dict(_counts)


def tail(n=60):
    """取最近 n 行,便于界面或远程查看。"""
    try:
        with open(_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.readlines()[-n:]
    except Exception:
        return []
