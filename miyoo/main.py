#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MuMu Video 唯一入口。

- 正常运行:  python3 main.py                 (SDL 全屏 + libmpv 取帧)
- 离屏验证:  MU_OFFSCREEN=1 python3 main.py <screen>
  screen ∈ splash | lib | lib_folder | player_empty | player |
           settings | set_group | set_sub | set_opts | guide | guide_end | about
  后缀 _en = 强制英文,_h = 强制显示按键提示

目录为二级结构:core(配置/视频库/播放/日志) ui(界面)。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import config          # noqa: E402
from core import deps            # noqa: E402
from core import logger          # noqa: E402


def main():
    screen = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("MU_SHOT", "lib")
    app_dir = os.path.dirname(os.path.abspath(__file__))
    logger.init({"argv": " ".join(sys.argv),
                 "mode": "offscreen" if config.OFFSCREEN else "live"})

    # 0) 最早写 boot log,确保即使后续初始化崩溃也有痕迹
    try:
        with open(config.BOOT_LOG, "w") as bf:
            bf.write("boot v%s pid=%s argv=%s\n" % (
                config.VERSION, os.getpid(), " ".join(sys.argv)))
            bf.flush()
    except Exception:
        pass

    # 1) 依赖自检与自举(缺 PySDL2/Pillow 时解压随包文件,无需联网)
    ok, tip = deps.ensure(app_dir, logger)
    if not ok:
        logger.error("依赖不齐,无法启动: %s" % tip)
        print(tip)
        sys.exit(6)
    if tip:
        logger.log(tip)

    # 1b) 首次自举后重启一次进程
    # MIYOO 实测:刚用 tarfile 把随包 libmpv 解压出来,同一进程里 dlopen
    # 会报“libcaca.so.0: cannot open shared object file”,而新开一个进程
    # 完全正常(LD_DEBUG 显示 loader 确实搜到了该文件;Python 自己 open()
    # 也读得到;FD 只用了 4/1024)。属于“新建目录/文件在同进程 loader
    # 视角里不可见”的内核可见性问题,不是包缺件也不是路径顺序。
    # 解法:自举后如果本进程仍加载不到,就 execv 重启一次(环境变量防死循环)。
    if not os.environ.get("MU_BOOTSTRAPPED"):
        ok_lib, why = deps._libmpv_state()
        if not ok_lib and os.path.isfile(config.LIBMPV_BUNDLE):
            logger.log("libmpv 自举后本进程仍不可用(%s)→ 重启一次进程" % why)
            os.environ["MU_BOOTSTRAPPED"] = "1"
            try:
                os.execv(sys.executable, [sys.executable] + sys.argv)
            except Exception as e:
                logger.error("自举后重启失败,降级为只浏览", e)

    # 2) 屏幕分辨率:首次自动按板型识别,也可在设置里手动改
    res, src = config.apply_resolution()
    logger.log("屏幕 %dx%d  来源=%s" % (config.SCREEN_W, config.SCREEN_H, src))
    try:
        with open(config.BOOT_LOG, "a") as bf:
            bf.write("screen=%s(%s) offscreen=%s\n" % (
                res, src, config.OFFSCREEN))
            bf.flush()
    except Exception:
        pass

    from ui import app as appmod
    try:
        with open(config.BOOT_LOG, "a") as bf:
            bf.write("import app OK, starting App()\n")
    except Exception:
        pass

    if config.OFFSCREEN:
        a = appmod.App(use_player=False)
        # 离屏要先真扫一遍,否则 shot 出来的永远是 _ensure_data 填的假数据
        a.library.scan()
        logger.log("SHOT %s  扫到视频=%d" % (screen, len(a.library.videos)))
        a.shot(screen)
        logger.log("SHOT_OK %s -> %s" % (screen, config.DUMP_FILE))
        return

    a = appmod.App(use_player=True)
    try:
        with open(config.BOOT_LOG, "a") as bf:
            bf.write("App() done sdl=%s player=%s\n" % (
                getattr(a.ui, 'sdl_failed', '?'),
                a.player.alive() if a.player else 'None'))
    except Exception:
        pass
    if getattr(a.ui, "sdl_failed", False):
        # 拿不到屏幕就立即退出,把显示交回启动器,避免屏幕定格像死机
        logger.error("SDL 不可用: %s" % a.ui.sdl_error)
        try:
            with open(config.BOOT_LOG, "w") as bf:
                bf.write("SDL FAILED: %s\n" % a.ui.sdl_error)
        except Exception:
            pass
        a._cleanup()
        sys.exit(3)
    logger.log("显示就绪 input=%s libmpv=%s" % (
        a.input.device_path if a.input else None,
        a.player.alive() if a.player else None))
    if a.player_err:
        logger.error("播放器不可用,仅可浏览: %s" % a.player_err)
    try:
        a.run()
    except KeyboardInterrupt:
        logger.log("KeyboardInterrupt 退出")
    except Exception as e:
        import traceback
        logger.error("主循环异常", e)
        logger.log(traceback.format_exc())
        # 不再 raise: 从启动器菜单启动时 stderr 无终端,
        # raise 只会让进程静默退出、用户看到的就是“闪退无痕迹”。
        # 把完整栈写进日志后正常退出,便于事后排查。
    finally:
        logger.log("结束 stats=%s" % logger.stats())


if __name__ == "__main__":
    main()
