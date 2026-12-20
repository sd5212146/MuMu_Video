# MIYOO Flip 355 机型 · 记忆体

> 本文件只讲 **MIYOO Flip 355 这台机器本身**:ADB 接入、系统环境、盒盖/背光
> /keymon、与 H700 的差异、MIYOO 侧工具。
> 程序侧笔记:`music-miyoo.md`(音乐移植)。视频播放器尚未移植到 MIYOO
> (`MuMuVideo-Miyoo/` 目前为空),开工前先复制一份 `video-h700.md` 的骨架。

---

## 8. MIYOO Flip 355 移植

### 设备信息

| 项 | 值 |
| --- | --- |
| 机型 | MIYOO Flip 355 (翻盖掌机) |
| SoC | Rockchip RK3566, 4x Cortex-A55, aarch64 |
| 系统 | Buildroot 2021.11, Kernel 5.10.160 |
| 屏幕 | 640×480 (4:3), /dev/fb0, KMSDRM 驱动 |
| 内存 | 1GB (780MB free) |
| 音频 | card0=rockchip-rk817 (pcm0p), card1=HDMI |
| 手柄 | event5 "MIYOO Player1" → SDL 识别为 Xbox 360 Controller (045e:028e) |
| 存储 | /mnt/sdcard = 116GB vfat (主存储)
| 根文件系统 | squashfs 只读 48.8MB |
| /userdata | ext4 16.5MB (bind-mount 到 SD 卡 Saves) |
| ADB | USB, 序列号 7ba545be793bd641 |
| device-tree | rockchip,rk3566-miyoo-355-v10-linux |

### 运行环境

```
/mnt/sdcard/pyui/bin/python3    Python 3.10.16 (主解释器)
/mnt/sdcard/pyui/lib/python3.10/site-packages/  PIL 11.2.1 + PySDL2 0.9.17 + pip
/usr/lib/libSDL2-2.0.so.0       SDL2 2.0.22 (系统自带)
/mnt/sdcard/Emu/MPV/mpv         mpv 0.34.0 (自带 lib/ 目录 22 个 .so)
/mnt/sdcard/miyoo355/app/wqy-microhei.ttc  系统中文字体
/mnt/sdcard/miyoo355/app/keymon  按键监控(检测 /tmp/stay_awake)
```

### 视频播放相关能力(2026-12-19 实测,为 MuMuVideo 移植探的路)

```
libc            glibc aarch64(/lib/ld-linux-aarch64.so.1、libc.so.6)
                → H700 那套 ctypes 调 libmpv 的 ABI 路线可行
系统 libmpv     无(/usr/lib /lib /opt /mnt/sdcard/pyui 全扫过)
MPV 包          /mnt/sdcard/Emu/MPV/mpv = 0.34.0,lib/ 有 ffmpeg5
                (libavcodec.so.58 等 23 个 .so),但不含 libmpv.so
唯一 libmpv     /mnt/sdcard/App/WiliWili_v1.6.0_Flip_RKMPP/lib/libmpv.so.2
                = mpv 0.35.0,mpv_client_api_version()=0x20000(API 2.0)
                整套依赖 112MB(libavcodec.so.60 单个 51MB),系统里没替代品
mpv 头文件      无 /usr/include/mpv → 枚举只能靠备用表(按 0.34.1 校准,0.35 未验)
硬解            无 /dev/video*(V4L2 M2M 不可用);/dev/dri 有 card0+renderD128/129
drm/egl         系统自带 libEGL/libdrm/libgbm(/lib)
视频素材        /mnt/sdcard/video/ 下 4 个中文目录、265 个 mp4(最大 1.19GB)
测试片          /mnt/sdcard/video/mvtest.mp4(96MB,852×480 H.264,从 PC 推入)
音乐版 launch.sh 已 export LD_LIBRARY_PATH=/usr/lib:/mnt/sdcard/Emu/MPV/lib
```

### 关键差异 vs ANBERNIC H700

| 项 | ANBERNIC | MIYOO |
|---|---|---|
| 防休眠 | `/tmp/.power_key` + pwr_new.sh + systemd-inhibit | `touch /tmp/stay_awake` (keymon 检测) |
| 盒盖 | hallkey sysfs 节点 | `hall-mh248/hallvalue` sysfs 节点 + keymon(event1 的 EV_SW 全空,evtest 同样抓不到) |
| 分辨率 | 720×480 (3:2) | 640×480 (4:3) |
| 视频驱动 | mali-fbdev EGL | KMSDRM |
| 手柄码 | A=304 B=305 X=307 Y=306 L1=308 R1=309 L2=314 R2=315 SEL=310 STA=311 MENU=312 | **内核按 Xbox 位置发码,外壳标 Nintendo 位置**(实测 event5 日志): A=305 B=304 **X=308 Y=307** (Linux BTN_Y=308,不是 306); L1=310 R1=311 SEL=314 STA=315 GUIDE=316。**L2/R2 为模拟扳机** EV_ABS ABS_Z(2)/ABS_RZ(5), 0-255 无数字按下 —— 需阈值判发。 |
| Python | 系统 python3 + 随包 sdl2.zip/pillow | pyui/bin/python3 (全套已装) |
| 应用目录 | /mnt/mmc/Roms/APPS/ | /mnt/sdcard/App/ + config.json |
| 包管理 | apt (Debian) | 无 (Buildroot 静态) |
| 电池 | axp2202-battery | battery (rk817 PMIC) |

### 盒盖 / 背光 / keymon(2026-12-18 实测)

```
/sys/devices/platform/hall-mh248/hallvalue   ★ 霍尔读数:开盖=1,合盖=0
/sys/firmware/devicetree/base/hall-mh248/hall-active = 0x00000001
/sys/class/backlight/backlight/brightness    ★ 背光 0~255,可写(root),scale=non-linear
/sys/class/backlight/backlight/{bl_power,max_brightness}
/sys/class/drm/card0-DSI-1                   connected;只有一个面板(无双屏)
/mnt/sdcard/miyoo355/app/keymon              厂商按键/盒盖守护进程
```

- 盒盖信号**不走 input 层**:event1 "hall wake key" 的 `sw=0`(EV_SW 全空),
  evtest 永远抓不到合盖;真正的读数在 `hallvalue`(和 ANBERNIC 的 hallkey 同套路,
  同为 0=合盖 / 1=开盖)。`strings keymon` 里能看到它读 hallvalue、判
  `/tmp/stay_awake`、`echo mem > /sys/power/state`,还会
  `echo 0 > /sys/module/gpio_keys_polled/parameters/button_enable`(合盖禁键)、
  开关 rkwifi 电源、写 backlight/period 做亮度键。
- **所以待机继续让 keymon 管,我们不自己写 /sys/power/state**
  (`ui/app.py: LID_STANDBY = False`),以免与它抢触发。
- **常亮(stay_awake 存在)时 keymon 对合盖什么都不做**,屏幕一直亮 ——
  这就是“合盖只熄背光”的空间:实测 `echo 0 > brightness` 能写、能读回、
  能还原(不 suspend,mpv/SDL 进程照活,声音不断)。
- 设备只有一个背光节点(上屏就是唯一屏),没有“下屏/外屏”可单独关。
- 遗留黑屏兜底:原亮度同时写 `/tmp/mu_bl_saved`,启动时 `_recover_backlight()`
  读到它且 brightness==0 就补回去(防止实例被 kill 在熄屏态)。

### MIYOO 侧工具(Windows)

```
_devtools/tools/adbsh.ps1      -Script x.sh  → push /tmp → tr -d '\r' → sh 执行
_devtools/tools/deploy_miyoo.ps1              推 miyoo/mu_music → /mnt/sdcard/App/MuMuPlayer
                                              (注意目标要写全子目录,见第 5 节第 25 条)
_devtools/tools/check_miyoo.sh                设备侧自检: 16 模块导入 + 离屏全页面 +
                                              逐屏英文审计 + 新功能断言(跑前后备份
                                              Saves/mu_music/*.json,跑完还原)
```
