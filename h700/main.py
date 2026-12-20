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

    # 1) 依赖自检与自举(缺 PySDL2/Pillow 时解压随包文件,无需联网)
    ok, tip = deps.ensure(app_dir, logger)
    if not ok:
        logger.error("依赖不齐,无法启动: %s" % tip)
        print(tip)
        sys.exit(6)
    if tip:
        logger.log(tip)

    # 2) 屏幕分辨率:首次自动按板型识别,也可在设置里手动改
    res, src = config.apply_resolution()
    logger.log("屏幕 %dx%d  来源=%s" % (config.SCREEN_W, config.SCREEN_H, src))
    try:
        with open(config.BOOT_LOG, "w") as bf:
            bf.write("boot v%s offscreen=%s screen=%s(%s)\n" % (
                config.VERSION, config.OFFSCREEN, res, src))
            bf.flush()
    except Exception:
        pass

    from ui import app as appmod

    if config.OFFSCREEN:
        a = appmod.App(use_player=False)
        # 离屏要先真扫一遍,否则 shot 出来的永远是 _ensure_data 填的假数据
        a.library.scan()
        logger.log("SHOT %s  扫到视频=%d" % (screen, len(a.library.videos)))
        a.shot(screen)
        logger.log("SHOT_OK %s -> %s" % (screen, config.DUMP_FILE))
        return

    a = appmod.App(use_player=True)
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
        try:
            a._cleanup()          # 异常退出也要释放 SDL/播放器,否则屏幕残留(白屏/黑屏)
        except Exception:
            pass
        raise
    finally:
        logger.log("结束 stats=%s" % logger.stats())


if __name__ == "__main__":
    main()
