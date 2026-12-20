#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行依赖自检与自动补齐。

需要三样:sdl2(显示)、Pillow(绘制)、libmpv(解码+取帧)。
前两项与 mu_music 同机制随包自举,不联网;libmpv 是系统库,缺了只给指引。

⚠ libmpv 在本机不是「装没装」的问题,而是**加载即失败**:
   libmpv → libass → libpangoft2 → libfontconfig.so.1(旧版缺
   FcWeightFromOpenTypeDouble)。所以检测必须真的 dlopen 一次,
   并且要先做 fontconfig 预加载 —— 光查文件存在会误报"已安装"。
"""
import os
import sys
import zipfile

from . import config

APP_DIR_DEFAULT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYLIBS = os.path.join(config.RUNTIME_DIR, "pylibs")   # SD 卡上可写(Saves/)


def _has(mod):
    try:
        __import__(mod)
        return True
    except Exception:
        return False


def _libmpv_state():
    """返回 (可用?, 说明)。真的 dlopen 一次才算数。"""
    try:
        from . import vplayer
    except Exception as e:
        return False, "vplayer 导入失败: %r" % e
    lib, info = vplayer._load_libmpv(None)
    if lib is None:
        return False, str(info)
    if not hasattr(lib, "mpv_render_context_create"):
        return False, "libmpv 不含 render API(需 0.29+): %s" % info
    return True, info


def missing():
    out = []
    if not _has("sdl2"):
        out.append("sdl2")
    if not _has("PIL"):
        out.append("Pillow")
    ok, _why = _libmpv_state()
    if not ok:
        out.append("libmpv")
    return out


def install_sdl2(app_dir=None):
    app_dir = app_dir or APP_DIR_DEFAULT
    zip_path = os.path.join(app_dir, "sdl2.zip")
    if not os.path.isfile(zip_path):
        return False, "未找到随包 sdl2.zip:%s" % zip_path
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall("/")
    except PermissionError:
        return False, "无权限写入系统目录,请用 root 运行"
    except Exception as e:
        return False, "解压 sdl2.zip 失败:%r" % e
    if _has("sdl2"):
        return True, "已自动安装 PySDL2"
    for m in list(sys.modules):
        if m.startswith("sdl2"):
            del sys.modules[m]
    return _has("sdl2"), ("已自动安装 PySDL2" if _has("sdl2") else "安装后仍无法导入 sdl2")


def install_pillow(app_dir=None):
    app_dir = app_dir or APP_DIR_DEFAULT
    tgz = os.path.join(app_dir, "pillow.tar.gz")
    if not os.path.isfile(tgz):
        return False, "未找到随包 pillow.tar.gz:%s" % tgz
    try:
        import tarfile
        os.makedirs(PYLIBS, exist_ok=True)
        with tarfile.open(tgz, "r:gz") as tf:
            try:
                tf.extractall(PYLIBS, filter="data")
            except TypeError:
                tf.extractall(PYLIBS)
    except Exception as e:
        return False, "解压 pillow.tar.gz 失败:%r" % e
    if PYLIBS not in sys.path:
        sys.path.insert(0, PYLIBS)
    for m in list(sys.modules):
        if m == "PIL" or m.startswith("PIL."):
            del sys.modules[m]
    ok = _has("PIL")
    return ok, ("已自动安装 Pillow 到 %s" % PYLIBS) if ok else "解压后仍无法导入 PIL"


def install_libmpv(app_dir=None):
    """解压随包 libmpv 依赖包到 config.LIBDIR(MIYOO 版:
    `libmpv-miyoo.tar.gz`,209 个解引用去重后的库,包体 82MB)。

    只在系统 libmpv 不可用时才调 —— 候选顺序上随包排最后,
    所以已装好的机器永远用系统版本,行为不变。
    包里带了一份 libfontconfig 1.12.0(两个名字),专门救 ABI 错配(H700 坑 27)。
    ⚠ 必须用 Python tarfile:MIYOO 的 busybox tar 没编 gzip
    (`tar xzf` 报 invalid option -- 'z')。
    返回 (成功, 消息)。
    """
    app_dir = app_dir or APP_DIR_DEFAULT
    bundle = config.LIBMPV_BUNDLE
    if not os.path.isfile(bundle):
        # 兼容老包名
        alt = os.path.join(app_dir, "libmpv.tar.gz")
        bundle = alt if os.path.isfile(alt) else bundle
    if not os.path.isfile(bundle):
        return False, "未找到随包 libmpv 依赖包:%s" % config.LIBMPV_BUNDLE
    try:
        import tarfile
        os.makedirs(config.LIBDIR, exist_ok=True)
        with tarfile.open(bundle, "r:gz") as tf:
            # Python 3.12+ 才有 data 过滤器,旧版直接 extractall
            try:
                tf.extractall(config.LIBDIR, filter="data")
            except TypeError:
                tf.extractall(config.LIBDIR)
        # vfat/异常权限下 chmod 可能失败,不影响 dlopen
        for fn in os.listdir(config.LIBDIR):
            try:
                os.chmod(os.path.join(config.LIBDIR, fn), 0o755)
            except OSError:
                pass
        # 落盘后再让 loader 去找依赖(vfat + noatime 下新文件在同进程
        # dlopen 可能暂时不可见,见 main.py 里的自举后重启说明)
        try:
            os.sync()
        except Exception:
            pass
    except Exception as e:
        return False, "解压 libmpv 依赖包失败:%r" % e
    ok, info = _libmpv_state()
    if ok:
        return True, "已自动安装媒体库到 %s(%s)" % (config.LIBDIR, info)
    return False, "解压后仍无法加载 libmpv:%s" % info


def ensure(app_dir=None, logger=None):
    """返回 (ok, 提示文字)。ok=False 表示无法继续运行。"""
    def say(msg):
        if logger:
            logger.log(msg)
        else:
            print(msg)

    miss = missing()
    if not miss:
        ok, info = _libmpv_state()
        say("libmpv: %s" % info)
        return True, ""
    say("缺少依赖: %s" % ",".join(miss))

    if "sdl2" in miss:
        ok, msg = install_sdl2(app_dir)
        say("sdl2 自举: %s" % msg)
    if "Pillow" in miss:
        ok, msg = install_pillow(app_dir)
        say("Pillow 自举: %s" % msg)

    # 媒体库:先试随包自举(不联网),失败才降级为“只能浏览”
    if "libmpv" in miss:
        ok, msg = install_libmpv(app_dir)
        say("libmpv 自举: %s" % msg)

    miss = missing()

    hard_miss = [m for m in missing() if m != "libmpv"]
    if "libmpv" not in missing():
        say("libmpv 自举后可用: %s" % _libmpv_state()[1])
    if not hard_miss:
        # libmpv 仍缺也不阻断:文件浏览、设置、说明页都还能用
        ok, info = _libmpv_state()
        if ok:
            return True, "已自动补齐随包依赖,无需手动安装"
        tip = ("缺少媒体解码库 libmpv,可以看文件列表但无法播放。"
               "本机靠随包的 libmpv-miyoo.tar.gz 自举;若反复失败,"
               "请把发布包完整重新拷到 SD 卡后再打开一次。")
        say("libmpv 不可用: %s" % info)
        try:
            with open("/tmp/mv_deps.txt", "w", encoding="utf-8") as f:
                f.write(tip + "\n")
        except Exception:
            pass
        return True, tip

    if "Pillow" in hard_miss:
        tip = ("缺少 Pillow(图像库)且自动安装失败。可让掌机连 WiFi 后执行:"
               "  pip3 install pillow   或重新下载完整发布包。")
    else:
        tip = "缺少运行库: %s,请联网安装后重试。" % ",".join(hard_miss)
    say(tip)
    try:
        with open("/tmp/mv_deps.txt", "w", encoding="utf-8") as f:
            f.write(tip + "\n")
    except Exception:
        pass
    return False, tip


def env_summary():
    """给关于页/日志用的一行环境描述。"""
    parts = []
    try:
        import PIL
        parts.append("Pillow %s" % getattr(PIL, "__version__", "?"))
    except Exception:
        parts.append("Pillow 缺")
    ok, info = _libmpv_state()
    parts.append("libmpv %s" % (info if ok else "不可用"))
    try:
        import sdl2
        parts.append("PySDL2 %s" % getattr(sdl2, "__version__", "?"))
    except Exception:
        parts.append("PySDL2 缺")
    return " / ".join(parts)
