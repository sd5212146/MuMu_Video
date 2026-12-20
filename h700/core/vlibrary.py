#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视频库:扫描、分组、收藏、续播位置、缩略图。

缩略图用 ffmpeg 抽一帧(实测 ~200ms/张,所以必须后台线程 + 磁盘缓存)。
⚠ 本机 ffmpeg 与 libmpv 撞同一个 fontconfig 坑,子进程不会继承我们
   进程内的 RTLD_GLOBAL 预加载,所以调 ffmpeg 时必须显式给它
   LD_LIBRARY_PATH 指向一个临时软链目录(见 _ffmpeg_env)。
"""
import hashlib
import json
import os
import subprocess
import threading
import time

from . import config

FFMPEG_LIBDIR = "/tmp/mv_libfix"


def _fmt_time(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return ("%d:%02d:%02d" % (h, m, s)) if h else ("%d:%02d" % (m, s))


def _parse_dur(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


class Video(object):
    __slots__ = ("path", "name", "folder", "ext", "size", "mtime", "dur")

    def __init__(self, path, name, folder, ext, size, mtime, dur=0.0):
        self.path = path
        self.name = name
        self.folder = folder
        self.ext = ext
        self.size = size
        self.mtime = mtime
        self.dur = dur

    @property
    def key(self):
        return self.path

    def label(self):
        return self.name

    def size_text(self):
        mb = self.size / 1048576.0
        return "%.1f GB" % (mb / 1024.0) if mb >= 1024 else "%.0f MB" % mb

    def dur_text(self):
        return _fmt_time(self.dur) if self.dur else "--:--"


class VideoLibrary:
    def __init__(self, logger=None):
        self.log = logger
        self.videos = []
        self.by_folder = {}
        self.roots = []
        self.scanning = False
        self.scan_done = 0
        self.scan_total = 0
        self._lock = threading.Lock()
        self.favs = self._load_json(config.FAV_FILE, [])
        self.pos = {}          # path -> {"pos":秒,"dur":秒,"t":时间戳}
        self.durs = {}         # path -> 时长秒(后台 ffprobe 回填,列表要显示)
        self.recent = []       # 最近播放的 path 列表(新在前)
        self._load_db()

    # ---- 持久化 ----
    def _load_json(self, path, default):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _save_json(self, path, data):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            return True
        except Exception as e:
            if self.log:
                self.log.error("写 %s 失败" % os.path.basename(path), e)
            return False

    def _load_db(self):
        db = self._load_json(config.DB_FILE, {})
        self.pos = db.get("pos", {}) or {}
        self.durs = db.get("durs", {}) or {}
        self.recent = db.get("recent", []) or []

    def save_db(self):
        self._save_json(config.DB_FILE, {"pos": self.pos, "durs": self.durs,
                                        "recent": self.recent[:60]})

    # ---- 扫描 ----
    def _walk_roots(self):
        """决定扫描根:常见视频目录优先,没有则整卡(排除系统目录)。"""
        found = [p for p in config.VIDEO_ROOTS if os.path.isdir(p)]
        if found:
            return found
        return [p for p in config.STORAGE_ROOTS if os.path.isdir(p)]

    def scan(self, roots=None):
        self.scanning = True
        self.roots = roots if roots is not None else self._walk_roots()
        out = []
        seen = set()
        t0 = time.time()
        for root in self.roots:
            for dirpath, dirnames, filenames in os.walk(root):
                # 原地裁剪:跳系统目录与隐藏目录,省下整卡扫描的绝大部分时间
                dirnames[:] = [d for d in dirnames
                               if d.lower() not in config.SKIP_DIR_NAMES
                               and not d.startswith(".")
                               and d.lower() not in [s.lower() for s in config.SUB_DIR_NAMES]]
                for fn in filenames:
                    ext = os.path.splitext(fn)[1].lower()
                    if ext not in config.VIDEO_EXTS:
                        continue
                    full = os.path.join(dirpath, fn)
                    if full in seen:
                        continue
                    seen.add(full)
                    try:
                        st = os.stat(full)
                        if st.st_size < 64 * 1024:      # 小于 64KB 的多半是残file
                            continue
                    except OSError:
                        continue
                    out.append(Video(full, os.path.splitext(fn)[0], dirpath,
                                     ext, st.st_size, st.st_mtime,
                                     self.durs.get(full, 0.0)))
        out.sort(key=lambda v: (v.folder.lower(), v.name.lower()))
        with self._lock:
            self.videos = out
            self._reindex()
        self.scanning = False
        if self.log:
            self.log.log("扫描完成 %d 个视频,用时 %.1fs  根=%s" % (
                len(out), time.time() - t0, ",".join(self.roots)))
        return out

    def _reindex(self):
        by = {}
        for v in self.videos:
            by.setdefault(v.folder, []).append(v)
        self.by_folder = by

    def count(self):
        return len(self.videos)

    # ---- 分组 ----
    def folder_groups(self):
        """返回音乐库同款的分组行:收藏 / 最近 / 全部 / 各目录。"""
        groups = []
        # ⚠ 计数必须与 videos_of() 的过滤判据完全一致。之前一个用
        #   `os.path.exists(p)`、一个用 `p in idx`,导致“最近播放”
        #   显示的数量与进去看到的条数不符(文件存在但没被扫进当前范围)。
        lib = {v.path for v in self.videos}
        n_fav = len([p for p in dict.fromkeys(self.favs) if p in lib])
        n_rec = len([p for p in dict.fromkeys(self.recent) if p in lib])
        groups.append({"key": "__fav__", "name": "我的收藏", "n": n_fav})
        groups.append({"key": "__recent__", "name": "最近播放", "n": n_rec})
        groups.append({"key": "__all__", "name": "全部视频", "n": len(self.videos)})
        for folder in sorted(self.by_folder.keys(), key=str.lower):
            vids = self.by_folder[folder]
            name = os.path.basename(folder.rstrip(os.sep)) or folder
            groups.append({"key": folder, "name": name, "n": len(vids),
                           "sub": self._parent_label(folder)})
        return groups

    def _parent_label(self, folder):
        for root, label in config.STORAGE_LABELS:
            if folder.startswith(root):
                return label
        return ""

    def videos_of(self, key):
        if key == "__all__":
            return list(self.videos)
        if key == "__fav__":
            idx = {v.path: v for v in self.videos}
            out = [idx[p] for p in dict.fromkeys(self.favs) if p in idx]
            return out or []
        if key == "__recent__":
            idx = {v.path: v for v in self.videos}
            return [idx[p] for p in dict.fromkeys(self.recent) if p in idx]
        return list(self.by_folder.get(key, []))

    # ---- 收藏 ----
    def is_fav(self, path):
        return path in self.favs

    def toggle_fav(self, path):
        if path in self.favs:
            self.favs.remove(path)
        else:
            self.favs.insert(0, path)
            self.favs = self.favs[:500]
        self._save_json(config.FAV_FILE, self.favs)
        return path in self.favs

    # ---- 续播位置 / 最近 ----
    def remember(self, path, pos, dur):
        if dur and pos and pos >= dur - 5.0:
            # 快播完了就忘掉位置,下次从头放
            self.pos.pop(path, None)
        elif pos and pos > 5.0:
            self.pos[path] = {"pos": round(float(pos), 1),
                              "dur": round(float(dur), 1), "t": int(time.time())}
        if path in self.recent:
            self.recent.remove(path)
        self.recent.insert(0, path)
        self.recent = self.recent[:60]
        self.save_db()

    def resume_of(self, path):
        rec = self.pos.get(path)
        if not rec:
            return 0.0
        try:
            p = float(rec.get("pos") or 0)
            d = float(rec.get("dur") or 0)
        except (TypeError, ValueError):
            return 0.0
        return p if (not d or p < d - 5.0) else 0.0

    def forget(self, path):
        self.pos.pop(path, None)
        self.save_db()

    def set_dur(self, path, dur):
        """后台探测到的时长回填到内存与缓存。返回是否是新值。"""
        try:
            dur = float(dur)
        except (TypeError, ValueError):
            return False
        if dur <= 0 or abs(self.durs.get(path, 0.0) - dur) < 0.5:
            return False
        self.durs[path] = round(dur, 1)
        for v in self.videos:
            if v.path == path:
                v.dur = self.durs[path]
        return True

    # ---- 时长探测(列表里显示,可选) ----
    def probe_duration(self, path, timeout=6.0):
        env = _ffmpeg_env()
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", path]
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL,
                                          env=env, timeout=timeout)
            return _parse_dur(out.decode("utf-8", "ignore").strip())
        except Exception:
            return 0.0


# ---- 缩略图 ----
_thumb_mem = {}
_thumb_lock = threading.Lock()
_ffmpeg_ok = None


def _ffmpeg_env():
    """给 ffmpeg/ffprobe 子进程补上能用的 fontconfig。"""
    env = dict(os.environ)
    real = None
    for p in config.FONTCONFIG_CANDIDATES:
        if os.path.exists(p):
            real = p
            break
    if real:
        try:
            os.makedirs(FFMPEG_LIBDIR, exist_ok=True)
            link = os.path.join(FFMPEG_LIBDIR, "libfontconfig.so.1")
            if not os.path.islink(link) or os.readlink(link) != real:
                if os.path.lexists(link):
                    os.remove(link)
                os.symlink(real, link)
            cur = env.get("LD_LIBRARY_PATH", "")
            if FFMPEG_LIBDIR not in cur:
                env["LD_LIBRARY_PATH"] = (FFMPEG_LIBDIR + os.pathsep + cur
                                          if cur else FFMPEG_LIBDIR)
        except Exception:
            pass
    return env


def ffmpeg_available():
    global _ffmpeg_ok
    if _ffmpeg_ok is None:
        try:
            subprocess.check_output(["ffmpeg", "-version"], stderr=subprocess.DEVNULL,
                                    env=_ffmpeg_env(), timeout=8)
            _ffmpeg_ok = True
        except Exception:
            _ffmpeg_ok = False
    return _ffmpeg_ok


def _cache_path(video, w, h):
    tag = hashlib.md5(("%s|%d|%d" % (video.path, video.size, w)).encode()).hexdigest()
    return os.path.join(config.THUMB_DIR, "%s_%dx%d.png" % (tag[:16], w, h))


def make_thumb(video, w=160, h=90, seek=None):
    """抽一帧存进缓存。返回缓存路径或 None。会阻塞,只可在后台线程调。"""
    if not ffmpeg_available():
        return None
    out = _cache_path(video, w, h)
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    dur = video.dur or 0.0
    if seek is None:
        seek = max(1.0, (dur * 0.15) if dur > 2 else 1.0)
    # -ss 放 -i 前是关键帧定位,比精确 seek 快一个数量级
    cmd = ["ffmpeg", "-v", "error", "-ss", "%.2f" % seek, "-i", video.path,
           "-frames:v", "1", "-vf", "scale=%d:%d:force_original_aspect_ratio=decrease,"
                            "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (w, h, w, h),
           "-y", out]
    try:
        subprocess.run(cmd, stderr=subprocess.DEVNULL, env=_ffmpeg_env(), timeout=20)
    except Exception:
        return None
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    try:
        os.remove(out)
    except OSError:
        pass
    return None


def load_thumb(video, w=160, h=90):
    """从缓存读缩略图(不生成)。命中内存则直接返回。"""
    key = (video.path, w, h)
    with _thumb_lock:
        img = _thumb_mem.get(key)
        if img is not None:
            return img or None
    path = _cache_path(video, w, h)
    img = None
    if os.path.isfile(path):
        try:
            from PIL import Image
            img = Image.open(path).convert("RGB")
        except Exception:
            img = None
    with _thumb_lock:
        if len(_thumb_mem) > 60:
            _thumb_mem.clear()
        _thumb_mem[key] = img
    return img


def clear_thumb_cache():
    n = 0
    try:
        for fn in os.listdir(config.THUMB_DIR):
            p = os.path.join(config.THUMB_DIR, fn)
            if os.path.isfile(p):
                os.remove(p)
                n += 1
    except Exception:
        pass
    with _thumb_lock:
        _thumb_mem.clear()
    return n
