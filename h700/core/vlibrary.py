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
from collections import OrderedDict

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


# save_db 的 tmp+replace 防并发写坏(缩略图 2 线程同时回填时长 / 主线程 remember)
_json_lock = threading.Lock()


class VideoLibrary:
    def __init__(self, logger=None):
        self.log = logger
        self.videos = []
        self.by_folder = {}
        self.roots = []
        self.scanning = False
        self.scan_done = 0
        self.scan_total = 0
        self._lock = threading.RLock()   # RLock:_reindex() 是持着这把锁被 scan() 调的
        # ---- 渲染缓存 ----
        # 大库卡顿的根源:_rows()/_groups() 每帧都要 videos_of()/folder_groups(),
        # 而这两个函数原本每次调用都重建全量集合(路径集、path→Video 索引、整表
        # 拷贝)。视频上千时在 H700 这种单核 ARM 上直接掉帧。
        # 统一按版本号失效:库/收藏/最近 任一变了就 +1,下面几个缓存自动作废。
        # ⚠ videos_of() 现在返回共享列表,调用处只能读不能改。
        self._ver = 0
        self._groups_ver = -1
        self._groups_cache = []
        self._list_ver = -1
        self._list_cache = {}
        self._path_idx = {}
        self._fav_set = set()
        self._favs = self._load_json(config.FAV_FILE, [])
        self._fav_set = set(self._favs)
        self.pos = {}          # path -> {"pos":秒,"dur":秒,"t":时间戳}
        self.durs = {}         # path -> 时长秒(后台 ffprobe 回填,列表要显示)
        self._recent = []      # 最近播放的 path 列表(新在前)
        self._load_db()

    # favs / recent 用属性包一层:整体赋值就失效缓存。
    # 自检脚本和 QA 桩会直接 a.library.recent = [...],不走 remember()/toggle_fav(),
    # 不包这一层就会读到旧的分组计数(真机自检报"最近播放计数与内容不一致")。
    @property
    def favs(self):
        return self._favs

    @favs.setter
    def favs(self, value):
        self._favs = list(value or [])
        self._fav_set = set(self._favs)
        self._invalidate()

    @property
    def recent(self):
        return self._recent

    @recent.setter
    def recent(self, value):
        self._recent = list(value or [])
        self._invalidate()

    def _invalidate(self):
        with self._lock:
            self._ver += 1
            self._groups_ver = -1
            self._list_ver = -1
            self._list_cache = {}

    # ---- 持久化 ----
    def _load_json(self, path, default):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _save_json(self, path, data):
        try:
            with _json_lock:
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
        idx = {}
        for v in self.videos:
            by.setdefault(v.folder, []).append(v)
            idx[v.path] = v
        self.by_folder = by
        # 路径索引一次建好:分组计数、__fav__/__recent__ 取条目、后台线程按路径
        # 找回条目,以前都是 O(n) 现搭现用
        self._path_idx = idx
        self._ver += 1
        self._groups_ver = -1
        self._list_ver = -1
        self._list_cache = {}

    def count(self):
        return len(self.videos)

    def find(self, path):
        """按路径拿条目(O(1))。以前各处都是 next(v for v in videos if ...)。"""
        return self._path_idx.get(path)

    def _ensure_idx(self):
        """自检脚本会直接改 library.videos 而不走 scan(),这里兜底重建索引。
        只比长度(O(1));正常路径都由 _reindex() 维护。"""
        if len(self._path_idx) != len(self.videos):
            self._reindex()

    # ---- 分组 ----
    def folder_groups(self):
        """返回音乐库同款的分组行:收藏 / 最近 / 全部 / 各目录。

        每帧都会调,所以带版本缓存(见 __init__ 注释);返回的列表也是共享的。
        """
        if self._groups_ver == self._ver:
            return self._groups_cache
        self._ensure_idx()
        groups = self._build_groups()
        self._groups_cache = groups
        self._groups_ver = self._ver
        return groups

    def _build_groups(self):
        groups = []
        # ⚠ 计数必须与 videos_of() 的过滤判据完全一致。之前一个用
        #   `os.path.exists(p)`、一个用 `p in idx`,导致“最近播放”
        #   显示的数量与进去看到的条数不符(文件存在但没被扫进当前范围)。
        lib = self._path_idx        # 键集就是"当前扫到的路径",不再现搭一份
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
        if self._list_ver != self._ver:
            self._list_ver = self._ver
            self._list_cache = {}
        cached = self._list_cache.get(key)
        if cached is not None:
            return cached
        self._ensure_idx()
        out = self._build_videos_of(key)
        self._list_cache[key] = out
        return out

    def _build_videos_of(self, key):
        idx = self._path_idx
        if key == "__all__":
            return list(self.videos)
        if key == "__fav__":
            return [idx[p] for p in dict.fromkeys(self.favs) if p in idx] or []
        if key == "__recent__":
            return [idx[p] for p in dict.fromkeys(self.recent) if p in idx]
        return list(self.by_folder.get(key, []))

    # ---- 收藏 ----
    def is_fav(self, path):
        return path in self._fav_set

    def toggle_fav(self, path):
        if path in self.favs:
            self.favs.remove(path)
        else:
            self.favs.insert(0, path)
            self.favs = self.favs[:500]
        self._fav_set = set(self.favs)
        self._save_json(config.FAV_FILE, self.favs)
        self._invalidate()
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
        self._invalidate()      # 最近播放的顺序变了,__recent__ 得重算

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
        # 缓存列表里存的是同一个 Video 对象,改字段就可见,不用失效缓存
        v = self._path_idx.get(path)
        if v is not None:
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
# 内存缓存当 LRU 用。原来是"满 60 就 clear 整表":一屏 + 预读牵进 60 条之后,
# 下一帧又把正在显示的全丢了 → 长列表滚动时逐帧重开 PNG,在慢存储上最明显。
_thumb_mem = OrderedDict()
THUMB_MEM_MAX = 48
_thumb_lock = threading.Lock()
_thumb_path_memo = {}
_ffmpeg_ok = None
_ffmpeg_err = ""
_ffmpeg_try_t = 0.0
_last_err = ""      # 最近一次 make_thumb 失败原因(诊断用,返回 None 时给出痕迹)


def _ffmpeg_env():
    """给 ffmpeg/ffprobe 子进程的干净环境。
    - fontconfig 靠 /tmp/mv_libfix 软链(系统 pango/fontconfig ABI 错配,ffmpeg 起不来)
    - ⚠ 不能继承 live 的 LD_LIBRARY_PATH: dmenu_ln 导出的是
      /usr/lib32:/usr/lib:/mnt/vendor/lib:…cedar/lib,其中 /mnt/vendor/lib 带旧
      libpng 等库,会让 ffmpeg 的 muxer 探测失效 —— 报
      "Unable to find a suitable output format '*.png'"(H700 实测:live 下整批
      缩略图失败,shell 里同样命令却能成)。只留自己补的 fontconfig 目录。
    - alsa_pass 的 LD_PRELOAD 对 ffmpeg 无用,也摘掉。
    """
    env = dict(os.environ)
    env.pop("LD_PRELOAD", None)
    env.pop("LD_LIBRARY_PATH", None)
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
        except Exception:
            pass
        env["LD_LIBRARY_PATH"] = FFMPEG_LIBDIR
    return env


def ffmpeg_available():
    global _ffmpeg_ok, _ffmpeg_err, _ffmpeg_try_t
    if _ffmpeg_ok is True:
        return True
    # 失败不永久缓存:隔 5s 再试——启动瞬间的瞬态失败(内存/IO 忙)
    # 不该把整个会话的抽帧判死(否则队列秒被跳过光、不留任何记录)
    now = time.time()
    if _ffmpeg_ok is False and now - _ffmpeg_try_t < 5.0:
        return False
    _ffmpeg_try_t = now
    try:
        subprocess.check_output(["ffmpeg", "-version"], stderr=subprocess.DEVNULL,
                                env=_ffmpeg_env(), timeout=8)
        _ffmpeg_ok = True
        _ffmpeg_err = ""
    except Exception as e:
        _ffmpeg_ok = False
        _ffmpeg_err = repr(e)
    return _ffmpeg_ok


def _cache_path(video, w, h):
    """缓存文件名。算 MD5 不便宜,而渲染路径每帧都可能走到这里,记一次。"""
    key = (video.path, video.size, w, h)
    hit = _thumb_path_memo.get(key)
    if hit is not None:
        return hit
    tag = hashlib.md5(("%s|%d|%d" % (video.path, video.size, w)).encode()).hexdigest()
    path = os.path.join(config.THUMB_DIR, "%s_%dx%d.png" % (tag[:16], w, h))
    if len(_thumb_path_memo) > 4096:
        _thumb_path_memo.clear()
    _thumb_path_memo[key] = path
    return path


def make_thumb(video, w=160, h=90, seek=None):
    """抽一帧存进缓存。返回缓存路径或 None。会阻塞,只可在后台线程调。
    失败原因记在模块级 `_last_err`(以前返回 None 毫无痕迹,现场无法归因)。"""
    global _last_err
    if not ffmpeg_available():
        _last_err = "ffmpeg_unavailable:%s" % _ffmpeg_err
        return None
    out = _cache_path(video, w, h)
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        with _thumb_lock:      # 文件已在:清掉之前可能缓的 None(负缓存)
            _thumb_mem.pop((video.path, w, h), None)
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
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, env=_ffmpeg_env(), timeout=20)
    except Exception as e:
        _last_err = "run:" + repr(e)
        return None
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        with _thumb_lock:      # 生成成功:清掉之前缓的 None(负缓存)
            _thumb_mem.pop((video.path, w, h), None)
        return out
    _last_err = "rc=%s %s" % (getattr(r, "returncode", "?"),
                              (r.stderr or b"")[:200].decode("utf-8", "replace"))
    try:
        os.remove(out)
    except OSError:
        pass
    return None


def has_thumb(video, w=160, h=90):
    """缓存文件是否已存在(轻量:只 stat,不读图解码)。排队路径用它判已生成。"""
    p = _cache_path(video, w, h)
    try:
        return os.path.isfile(p) and os.path.getsize(p) > 0
    except OSError:
        return False


def load_thumb(video, w=160, h=90):
    """从缓存读缩略图(不生成)。命中内存则直接返回。"""
    key = (video.path, w, h)
    with _thumb_lock:
        if key in _thumb_mem:
            img = _thumb_mem.pop(key)
            _thumb_mem[key] = img          # 命中就提到最新端(LRU 序)
            return img
    path = _cache_path(video, w, h)
    img = None
    if os.path.isfile(path):
        try:
            from PIL import Image
            img = Image.open(path).convert("RGB")
        except Exception:
            img = None
    if img is not None:
        # ⚠ 只缓存成功的图:None 不能缓存 —— 负缓存后缩略图生成出来了
        #   这里仍一直返回旧的 None(视频库 26/26 生成完、切播放页仍无缩略图)
        with _thumb_lock:
            _thumb_mem[key] = img
            while len(_thumb_mem) > THUMB_MEM_MAX:
                _thumb_mem.popitem(last=False)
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
    _thumb_path_memo.clear()
    return n
