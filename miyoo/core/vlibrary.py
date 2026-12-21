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
import queue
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
        # 拷贝)。视频上千时在 RK3566 上也会掉帧。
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
        if ffmpeg_available():
            env = _ffmpeg_env()
            cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=noprint_wrappers=1:nokey=1", path]
            try:
                out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL,
                                              env=env, timeout=timeout)
                return _parse_dur(out.decode("utf-8", "ignore").strip())
            except Exception:
                return _probe_duration_libmpv(path, timeout)
        # MIYOO 上没有 ffmpeg/ffprobe(实测 `mpv --vo=image` 也不出图),
        # 改用随包 libmpv 探时长:实测单文件 0.15s,比 ffprobe 冷启动还快。
        return _probe_duration_libmpv(path, timeout)


# ---- 缩略图 ----
# 内存缓存当 LRU 用。原来是"满 60 就 clear 整表":一屏 + 预读牵进 60 条之后,
# 下一帧又把正在显示的全丢了 → 长列表滚动时逐帧重开 PNG,在慢存储上最明显。
_thumb_mem = OrderedDict()
THUMB_MEM_MAX = 48
_thumb_lock = threading.Lock()
_thumb_path_memo = {}
_ffmpeg_ok = None
# 无 ffmpeg 时用 libmpv 探时长。libmpv 实例不能跨线程用
# (见 vplayer 注释),所以记下创建它的线程 id,换到别的线程就现建一个。
_probe_player = None
_probe_player_tid = None


def _probe_duration_libmpv(path, timeout=6.0):
    """用随包 libmpv 读 duration。失败返回 0.0(调用方视为“未知”)。"""
    global _probe_player, _probe_player_tid
    try:
        tid = threading.get_ident()
        if _probe_player is not None and _probe_player_tid != tid:
            _probe_player = None
            _probe_player_tid = None
        if _probe_player is None:
            from .vplayer import LibmpvPlayer
            p = LibmpvPlayer(volume=0, logger=None, hwdec="no")
            ok, _info = p.start(audio=False)
            if not ok:
                return 0.0
            _probe_player, _probe_player_tid = p, tid
        p = _probe_player
        p.load(path, play=False)
        t0 = time.time()
        while time.time() - t0 < timeout:
            p.pump_events()
            # ⚠ 必须等 file-loaded 再读 duration:复用同一实例时,没收到
            #   FILE_LOADED 前 probe() 读到的还是**上一个文件**的时长
            #   (实测连测两个不同片子都回 523.0s)。
            if not getattr(p, "_file_loaded", False):
                time.sleep(0.05)
                continue
            st = p.probe() or {}
            dur = st.get("dur") or 0.0
            if dur > 1.0:
                return float(dur)
            time.sleep(0.05)
    except Exception:
        return 0.0
    return 0.0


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
    优先 ffmpeg(H700);MIYOO 无 ffmpeg 时回退到进程内 libmpv 抽帧
    (常驻 worker 线程 + 自持 LibmpvPlayer,避开与主播放器抢线程)。"""
    out = _cache_path(video, w, h)
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        with _thumb_lock:      # 文件已在:清掉之前可能缓的 None(负缓存)
            _thumb_mem.pop((video.path, w, h), None)
        return out
    if ffmpeg_available():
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
    # MIYOO 后备:走常驻 libmpv 抽帧线程
    return _make_thumb_libmpv(video, w, h, seek)


# ---------- 进程内 libmpv 抽帧(MIYOO 无 ffmpeg 时的后备) ----------
# ⚠ 一个 LibmpvPlayer 实例从 start() 到 kill() 只能在同一线程用
#   (见 vplayer 注释)。所以把抽帧集中到一个常驻 worker 线程,主线程
#   只往队列丢任务 + 等 Event。与 _probe_player(时长探测)不共享,
#   因为 probe 是临时创建、抽帧线程需长命。
_thumb_q = None
_thumb_worker = None
_thumb_lock = threading.Lock()
_last_err = ""      # 最近一次抽帧失败原因(诊断用)


def _thumb_worker_loop(q):
    from .vplayer import LibmpvPlayer
    player = None
    while True:
        job = q.get()
        if job is None:
            break
        v, w, h, out, done, deadline = job
        if time.time() > deadline:
            # 提交方已经等超时走了,别再为它白烧解码器
            continue
        path = None
        try:
            if player is None:
                # 抽帧也走硬解(自动=rkmpp-copy,与播放默认一致):软解一帧是抽帧
                # 的大头;单帧硬解失败 mpv 会自动退回软解。
                player = LibmpvPlayer(volume=0, logger=None, hwdec="auto")
                ok, _info = player.start(audio=False)
                if not ok:
                    done[0] = None
                    done[1].set()
                    continue
            dur = v.dur or 0.0
            # ⚠ 不抓开头:视频普遍有黑场淡入/台标动画,前几秒几乎必黑。
            #   取三个候选点采样,挑最亮的一张。
            #   先装载(起播点给个安全的 30s),再从播放器读权威
            #   时长重算候选点 —— v.dur 经常是 0(时长探测与抽帧同线程
            #   排队),而 mpv 的 duration 在 file-loaded 后还要短暂
            #   才填上,所以轮询等。彻底读不到时用固定秒数兑底,
            #   绝不落到 1.0s 的黑场淡入。
            # 不传 start_at:那会走精确 seek(exact);起播点改由下面候选点的
            # keyframes seek 来做(缩略图不需要精确到帧,快一截)
            player.load(v.path, start_at=None, play=True)
            # 等 file-loaded
            t0 = time.time()
            while time.time() - t0 < 6.0:
                player.pump_events()
                if getattr(player, "_file_loaded", False):
                    break
                time.sleep(0.05)
            # 轮询等 duration 真出现(最多 2s)
            if dur <= 2:
                t0 = time.time()
                while time.time() - t0 < 2.0:
                    player.pump_events()
                    st0 = player.probe() or {}
                    dur = float(st0.get("dur") or 0.0)
                    if dur > 2:
                        break
                    time.sleep(0.05)
            if dur > 2:
                cands = [dur * 0.20, dur * 0.45, dur * 0.70]
            else:
                # 时长彻底读不到:固定往后跳,不抓开头
                cands = [30.0, 60.0, 120.0]
            best_img = None
            best_luma = -1.0
            for target in cands:
                # 关键帧定位(快):缩略图不用 exact——原来 load 的 start_at 和
                # 这里的 seek_to 各来一次 exact,是抽帧慢的主要冤枉路
                try:
                    player._cmd("seek", "%.3f" % max(0.0, float(target)),
                                "absolute", "keyframes")
                except Exception:
                    pass
                # 等 pos 落到目标附近后 render(keyframes 落点可能离目标几秒)
                t0 = time.time()
                img = None
                while time.time() - t0 < 4.0:
                    player.pump_events()
                    st = player.probe() or {}
                    pos = float(st.get("pos") or 0.0)
                    if pos > 0.5 and abs(pos - target) <= 15.0:
                        img = player.render_frame(w, h, out_mode="RGB")
                        if img is not None:   # 首帧还没出(update 标志未到):继续等
                            break
                    time.sleep(0.05)
                if img is None:
                    continue
                small = img.resize((8, 8))
                vals = list(small.getdata())
                luma = sum(sum(px[:3]) for px in vals) / (len(vals) * 3)
                if luma > best_luma:
                    best_luma = luma
                    best_img = img
                if luma > 40.0:      # 够亮就不浪费后面两次采样
                    break
            if best_img is not None:
                try:
                    best_img.save(out, "PNG", optimize=True)
                    path = out
                    with _thumb_lock:   # 清掉之前缓的 None(负缓存)
                        _thumb_mem.pop((v.path, w, h), None)
                except Exception:
                    path = None
            # 下一张之前先 stop 释放上一片的解码器缓存
            try:
                player.stop()
            except Exception:
                pass
        except Exception:
            path = None
        finally:
            done[0] = path
            done[1].set()
    if player is not None:
        try:
            player.kill()
        except Exception:
            pass


def _ensure_thumb_worker():
    global _thumb_q, _thumb_worker
    with _thumb_lock:
        if _thumb_worker is not None and _thumb_worker.is_alive():
            return _thumb_q
        _thumb_q = queue.Queue()
        _thumb_worker = threading.Thread(target=_thumb_worker_loop,
                                         args=(_thumb_q,), daemon=True,
                                         name="mv-thumb")
        _thumb_worker.start()
        return _thumb_q


def _make_thumb_libmpv(video, w, h, seek=None, timeout=12.0):
    """阻塞投递 + 等回结果。失败或超时返回 None。
    正常一张 1~2s;12s 足够覆盖慢盘/长 seek,又不至于让卡住的片子
    把整队拖死(提交方超时后 worker 也会跳过过期任务)。"""
    global _last_err
    out = _cache_path(video, w, h)
    q = _ensure_thumb_worker()
    done = [None, threading.Event()]
    q.put((video, w, h, out, done, time.time() + timeout))
    if not done[1].wait(timeout):
        _last_err = "worker-timeout %.0fs" % timeout
        return None
    path = done[0]
    if path and os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    _last_err = "no-frame" if path is None else "bad-out"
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
