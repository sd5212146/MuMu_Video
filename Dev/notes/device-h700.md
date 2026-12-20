# H700 机型(ANBERNIC RG34XX-SP)· 记忆体

> 本文件只讲 **H700 这台机器本身**:接入方式、系统节点、盒盖/待机、背光、
> 通用远程工具。与跑哪个程序无关。
> 程序侧笔记:`video-h700.md`(视频)、`music-h700.md`(音乐)。

---

## 1. 设备与接入

| 项 | 值 |
| --- | --- |
| 机型 | ANBERNIC RG34XX-SP(非触摸屏),hostname `ANBERNIC` |
| 系统 | Linux 4.9.170 SMP PREEMPT, aarch64(Allwinner,`/dev/mmcblk0p5..p8`) |
| 屏幕 | 720×480(3:2),`/dev/fb0` |
| 输入 | 手柄走 `/dev/input/event1` |
| SSH | `root@192.168.0.119`,密码认证 + 公钥认证均可 |
| 免密别名 | `~/.ssh/config` 中 `Host h700` → root@192.168.0.119,`IdentityFile ~/.ssh/h700_key` |

**IP 会变**(路由器 DHCP)。连不上时先扫段确认:
`Dev/_scratch/probe/scan22.ps1`(对 192.168.0.1-254 并发试 22 端口),扫到后改本文件 + 四个 ps1 的默认值。

历史上用过的地址:192.168.0.102 → 192.168.0.109 → 192.168.0.116 → 192.168.0.119(当前)。

## 2. 设备端路径

```
/mnt/mmc                      内置 eMMC 第 8 分区(vfat),应用与音乐都在这
/mnt/mmc/Roms/APPS/           启动器「应用」菜单目录(.sh = 入口,同名文件夹 = 程序)
/mnt/mmc/Roms/APPS/mu_music/  部署目标:main.py + core/ meta/ ui/ + logo.png
/mnt/mmc/Music/               测试音乐(Creation/ 23 首日文原创,Light Music/ 120+ 首纯音乐)
/userdata/mu_music/           运行数据:settings.json state.json library.json favorites.json cache/ log/
/userdata/mu_music/log/mu_music.log   唯一排障入口,超 500KB 轮转留 2 份
/proc/asound/card0/pcm0p/sub0/hw_params  看实际送给声卡的采样率/period/buffer
/proc/asound/card0/pcm0p/sub0/status     看 state(RUNNING/XRUN)、owner_pid、delay
/mnt/sdcard /mnt/udisk        当前均未挂载(TF1 与 USB 盘都没插)
/mnt/mmc/Roms/APPS/mu_video/  视频播放器部署目标(与 mu_music 平级)
/userdata/mu_video/           视频播放器运行数据与日志
```

※ 上面带 `mu_music` / `mu_video` 的路径属于具体程序,程序侧的完整路径表
分别看 `music-h700.md` 与 `video-h700.md`;本文件只记机器本身的东西。

### 盒盖 / 待机机制(重要,别再误判)

```
/mnt/vendor/ctrl/pwr_new.sh    转发层(先判断 MOD_PWR_SH 存在则委派)
/mnt/mod/ctrl/pwr_new.sh       ★ 真正的实现
/mnt/mod/ctrl/configs/system.cfg  厂商设置(power.hdmi / power.key / power.lock)
/tmp/.power_key                ★ “别休眠”闩锁文件
/sys/power/state               内容 freeze mem;写 mem 即待机
/sys/class/power_supply/axp2202-battery/hallkey   ★ 盒盖霍尔:0=合盖 1=开盖
```

- 调用参数 `auto` = 屏幕超时 & 合盖;无参 = 电源键按下。
- `power.lock=0`(本机当前)→ 合盖走 `sleep_down()` = **待机**;=1 则是快关机。
- `sleep_down()` 第一步就是 `if [ ! -f /tmp/.power_key ]`,所以**只要长期持有该文件,
  合盖就不会待机** —— 这就是 MuMu “播放时不休眠”的实现基础。
- **盒盖 = 霍尔传感器**(有!v0.2.7 那句“无盒盖传感器”是错的,只是它不走 input 层):
  内核 `[allen] hall` 驱动会打 `hall_switch_isr` / `hall_press_work_func: state=0|1`,
  用户态读 `…/axp2202-battery/hallkey`(world-readable,0 即合盖)。
  三个 event 设备的 EV_SW 全为 0,所以 evtest 永远抓不到合盖。
- **轮询 hallkey 的是启动器 `/mnt/vendor/bin/dmenu.bin`**(其字符串里有
  `++++ hall to sleep` 与 `/mnt/vendor/ctrl/pwr_new.sh`)。
- ★ **App 在前台时 dmenu.bin 是退出的**:`loadapp.sh` → `dmenu_ln` 循环先跑 `$CMD`,
  它退出后才 `sh /tmp/.next`(= 我们的 MuMuPlayer.sh)。取样日志证实 App 进程中时
  `pidof dmenu.bin` 为空。→ **第三方 App 前台期间没人检测盒盖**,
  实测在 MuMu 里合盖 57 秒 dmesg 只有 hall 中断、无 suspend;回到启动器则 2~4s 就睡。
- 因此“关闭不休眠后要合盖待机”**只能由我们自己实现**:
  `App._watch_power()` 边沿触发(开→合且稳定 `LID_HOLD=1.5s`)后
  `bash /mnt/vendor/ctrl/pwr_new.sh auto`(阻塞到唤醒才返回);
  之前先 `_save_state()` + `set_pause(True)`,回来 `_after_standby()` 把
  wall-clock 计时字段(`_SHIFT_T`)整体后移 slept,再放开播放,
  声卡真死了就由 `_watch_stall` 逐级自愈。
- 闩锁读写约定:本机只有两个写入者(我们 + pwr_new.sh 自己那 0.3s),所以
  `_pwr_take()` 直接把内容改写成自己的 pid(**能接管被 kill 实例留下的陈旧锁**),
  `_pwr_drop()` 无条件删;开启态下 `_watch_power` 每 1s 查一次,被删就补。
- 其它可用能力:`systemd-inhibit/systemctl/loginctl` 均在,`HandlePowerKey=ignore`,
  `HandleLidSwitch` 无意义(内核不上报合盖给 logind)。
- ★ **唤醒后 mpv 手里那条流是死的**:设备实测(14:45 那次)唤醒后位置永远停在
  276.2s,`set_pause(False)` 与播放键都救不回来,只有重新 `loadfile`(用户按下一曲)
  才出声 —— 所以 `_after_standby()` = **原位重载本曲**,不能只“解除暂停”。
  重载时 `_play_current(play=False)` 用于“待机前本来就是暂停”,避免刚唤醒就偷鸣。

## 3. 工具脚本(`_devtools/tools/`)

PowerShell 侧全部基于 Posh-SSH,默认 IP 已是 109,可 `-Ip` 覆盖。

| 脚本 | 用法 | 说明 |
| --- | --- | --- |
| `rc.ps1` | `-Cmd "远程命令" [-Timeout 秒] [-Ip]` | 跑单条命令。**复杂命令别用这个**,嵌套双引号会被剥 |
| `runsh.ps1` | `-Script 本地.sh [-Args2] [-Timeout]` | 上传到 /tmp → `sed -i 's/\r$//'` → bash 执行。远程操作首选 |
| `put.ps1` / `get.ps1` | `-Local -Remote` / `-Remote -Local` | SCP 收发;`put` 的 Remote 是**目录** |
| `push_key.ps1` | 无参 | 重装免密公钥 |
| `deploy.ps1` | 无参 | 打包 `_devtools/mu_music` → 设备 APPS 目录 |
| `check_app.sh` | `runsh -Script ..\check_app.sh` | 12 模块导入自检 + 全页面渲染 + 看门狗/弹层冒烟 + 残留进程清理 |
| `test_playback.sh` | 同上 | 用真实 MpvPlayer 跑一遍 启动→加载→进度→暂停→退出 |
| `state.sh` | 同上 | 设备快照:挂载、APPS、userdata、日志尾部、heartbeat、boot.log |
| `snap.sh` / `snap.ps1` | `-Out` | 从 `/dev/fb0` dd 出真实屏幕截图 |
| `shots.ps1` | — | 批量抓各页面截图回 `Dev/_scratch/shot` |
| `make_release.ps1` | 无参 | 生成 `Dev/release/Roms/APPS/{MuMuPlayer.sh, mu_music/, Imgs/MuMuPlayer.png}` + 把 `Dev/release/` 压成 **`MuMuPlayer v<版本>.zip`**(用户要求,以后固定);版本号取自 `core/config.py` 的 `VERSION`,带 4 直接 throw |
| `verify_zip.ps1` | 无参 | 校发布物本身(不再对暂存区 diff):14 项——Dev\release\\ 只有一个 zip / 条目数 25 / 无反斜杠 / 无 pyc / 缺项与多项 / 解出来与 `_devtools\mu_music` 逐文件 SHA1 一致 / sdl2+pillow 包一致 / .sh 是 LF / config VERSION 与 Readme 首行对版 |
| `push_music.ps1` + `unpack_music.sh` | — | 批量推含中日韩文件名的音乐目录(见第 5 节第 7 条) |
| `run_safe.sh` | `setsid bash /tmp/run_safe.sh 30 >... &` | 停前端→限时跑 app→无论如何恢复前端,防 SSH 掉线把机器留在黑屏 |

※ 表里带 mu_music 字样的(deploy.ps1 / check_app.sh / make_release.ps1 /
verify_zip.ps1 / push_music.ps1)属于**音乐播放器**;视频侧的
`deploy_video.ps1` / `check_video.sh` / `make_release_video.ps1` 见
`video-h700.md`。上面 `rc.ps1` / `runsh.ps1` / `put.ps1` / `get.ps1` /
`push_key.ps1` / `snap.*` / `shots.ps1` 是两台程序共用的通道。

本地开发副本:`_devtools/mu_music/`(唯一源码真身);`参考项目/YYplayer/` 是 Android 参考实现。

### H700 背光控制(2026-12-18 深夜,**已实现:只用 0x102/0x103**)

厂家研发给的文档(`_devtools/tools/H700背光.txt`)方向正确,但**里面推荐的
0x104/0x105 是个坑,不能用**。实测结论:

```
/dev/disp 的亮度 ioctl(参数是 unsigned long[] 缓冲区,args[0]=通道 0,args[1]=档位)
  0x102 DISP_LCD_SET_BRIGHTNESS  设档位 0~255  ★ 可用,极性安全
  0x103 DISP_LCD_GET_BRIGHTNESS  读档位 —— 返回码就是值(0~200 标度)★ 可用
  0x104 / 0x105 开/关背光              ✘ 禁用!会翻转 PWM polarity,只能重启恢复
```

两个标度不一样(经亮度曲线,`lcd_bright_curve_en` 开着):

```
SET   0 → duty     0  GET   0
SET 100 → duty  7891  GET 100
SET 200 → duty 13359  GET 170
SET 255 → duty 15703  GET 200      → GET 与 duty 成正比(duty ≈ GET×78.5)
```

所以**不能把 GET 的值直接写回 SET**。实现方案(`ui/app.py`):

- 合盖:`_disp_get_level()` 存档 → `_disp_set_level(0)` 压黑;
- 开盖:`_disp_restore_to(target)` 用**二分搜索**(最多 8 次)把 GET 逼回 ±2;
- 遗留标记文件 `BL_SAVED` 内容写成 `disp:<档位>`,`_recover_backlight()` 同样走二分还原;
- 通道选择:`BL_KIND = "file"`(有 /sys/class/backlight/*/brightness,如 MIYOO)
  / `"disp"`(只有 /dev/disp,如 H700)/ `"""`(都没有 → 自动隐藏设置项)。

实测证据(RG34xxSP,重启后基线 duty 15703 / **polarity inverse**):

- 一轮 `0x105 关 → 0x104 开`:polarity 变成 **normal 且不可恢复** → 用户看到
  亮度 8→5、系统 M+音量方向反了,**只能重启恢复**。这就是禁用它的原因。
- 一轮 `0x102` 压 0 → 二分还原:档位 200→0→199,duty 15703→0→15625,
  **polarity 仍为 inverse** → 安全。
- 调用要点(踩过两次):必须传**指针**;ctypes 必须写
  `argtypes=[c_int, c_ulong, c_void_p]`,否则可变参数把 64 位指针截成 32 位 →
  全部 EFAULT(当时误判为“用户态无入口”);缓冲区给 64 个 unsigned long,
  给小了会越界读(表现为 EPERM)。
- 为什么 strace 没看到:这些号是**裸数字**,显示成 `_IOC(_IOC_NONE, 0, 0x…, 0)`,
  按标准 `_IOC` 位域过滤会漏看。

仍然无效的老路(别再试):

| 入口 | 结果 |
| --- | --- |
| `/sys/class/backlight/**`、`/sys/class/leds` | 不存在 / 空 |
| `/sys/class/power_supply/axp2202-battery/brightness` | 与背光无关(调亮度时 90s 不变;写 255 时 dmesg `--store_brightness: value = 255 err`) |
| `fb0/blank`、`disp/attr/sys` 写 `screen 0 0`、`setterm --blank/--powerdown` | 只闪不黑 |
| `/sys/class/pwm/pwmchip0/export` | EBUSY(pwm-0 被 `lcd` 驱动独占) |
| uinput 注入 MENU(312)+VOL(114/115) | duty 不动(内核按键驱动读自己 GPIO,不吃事件流) |

全部实测过的入口与结果:

| 入口 | 结果 |
| --- | --- |
| `/sys/class/backlight/**` | 不存在(内核 4.9 纯 fbdev,无 backlight class、无 DRM) |
| `/sys/class/leds` | 空 |
| `/sys/class/power_supply/axp2202-battery/brightness` | 可读写(当前 7),但用户按 M+音量调亮度时它 90s 纹丝不动;写 0/3/50/255 屏幕无变化,写 255 时 dmesg 打 `--store_brightness: value = 255 err` → 与 LCD 背光无关 |
| `/sys/class/graphics/fb0/blank` | 可写,屏幕只闪一下,背光不灭 |
| `/sys/class/disp/disp/attr/sys` 写 `screen 0 0/1` | 写入成功不报错,屏幕不黑 |
| `setterm --blank/--powerdown force` | 只闪不黑 |
| `/sys/class/pwm/pwmchip0/export`(pwm-0) | EBUSY,被 `lcd` 驱动独占 |

真相线索:

- `cat /sys/kernel/debug/pwm` 前后对比:亮度变化**只体现在** `pwm-0 (lcd)` 的
  `duty: 15703 → 3984 → 469` ns(period 20000ns,polarity inverse)→ 背光就是 PWM 占空比。
- 厂商二进制(dmenu.bin / muos1、2.bin / *.dge / /usr/bin/volumeCtrl.dge)字符串里都有
  `set_brightness_ioctl` / `get_brightness_ioctl` + `/dev/disp`;而 volumeCtrl.dge 缺
  `libSDL_image-1.2.so.0` 根本跑不起来。内核符号:`disp_ioctl`、
  `bsp_disp_lcd_set_panel_funs`、`store_brightness`。
- **第一轮 strace**(只追 ioctl,挂在 dmenu.bin pid 4721,fd9=/dev/disp、fd10=/dev/fb0):
  按 M+音量期间 fd9 上只有渲染循环那 5 个(`0x7`取宽=720、`0x8`取高=480、`0xd/0xe/0x49`),
  **没出现新 ioctl**。
- **第二轮 strace**(补追 write/openat/execve,日志 `/mnt/mmc/tr2.log`):
  按亮度期间 `execve` 计数 **0**、打开的只有
  `spk_state / debug_reg /dev/input / hdmi_state / hallkey / voltage_now / status / capacity`,
  `write` 全部只针对 `debug_reg`(渲染参数),`ioctl` 仍只有循环那 5 个
  → **启动器根本没写任何亮度相关文件**。
- **按键真实事件录相**(`Dev/_scratch/probe/h700_evrec_start.sh`,非 grab 读 event1/event2):
  物理按键上报就是 `event1 type=1 code=312`(MENU 按下/松开) + `code=114/115`
  (音量减/加),与设备树换算一致。
- **uinput 注入试验**(两版:`Dev/_scratch/probe/h700_uinjet.sh`、`Dev/_scratch/probe/h700_uinjet2.sh`):
  按同样顺序发 MENU+VOL 事件 —— 第一版用普通名字,第二版把设备名和 id 都抄成
  `ANBERNIC-keys` / bustype=25 vendor=1 product=1 version=256 —— **duty 全程 15703 不动**。

**当时误判的结论**(已被厂家文档推翻,保留在此供参考):上面两轮 strace + uinput
都证明“启动器没写文件、事件注入无效”,我就断定“用户态无入口”——错在
**我自己的 ctypes 把 64 位指针截断了**,ioctl 全部 EFAULT,自然什么都看不到。
教训:**接口探不通时,先怀疑自己的调用方式(尤其 ctypes/FFI 的指针与参数宽度)**,
而不是先下“硬件不支持”的结论。

本轮收尾(代码已改、已部署、已出包):

- `_find_backlight()` 仍只认标准 backlight 接口(**撤掉了误判的 axp2202 节点回退**);
  找不到时回退到 `DISP_DEV=/dev/disp` 的 ioctl 通道,两者都没有才隐藏开关。
- H700 实测:`BL_KIND=disp`,check_app 里“`/dev/disp` 背光 ioctl 端到端 OK”通过。
- MIYOO 侧行为不变(仍走亮度节点),且**用户已实测合盖真黑屏、揭盖恢复**。
- 2026-12-18 深夜:H700 已部署 v0.3.6(SET 方案),`check_app.sh` 全绿 ——
  含真机端到端“档位 200→0→199、极性仍 inverse”;`MuMuPlayer v0.3.6.zip`
  (26 项 / 2.96 MB)已出、`verify_zip.ps1` all checks passed。
  MIYOO 也已部署 v0.3.6M 并出包 `MuMuPlayer-MIYOO v0.3.6M.zip`(25 项 / 1.02 MB,
  .py 与本地 SHA1 一致、launch.sh 为 LF、Readme 首行对版)。
  `check_miyoo.sh` 全绿:`BL_KIND=file`、`DISP_DEV=''`、背光节点
  `/sys/class/backlight/backlight/brightness`、霍尔节点存在、英文审计 0 条。
  两台包名对齐:`Dev\release\` = `MuMuPlayer v0.3.6.zip` + `MuMuPlayer-MIYOO v0.3.6M.zip`。
  MIYOO 上 /tmp 排查残留已清(`Dev/_scratch/probe/miyoo_cleanup.sh`)。
- 排查环境已还原(`Dev/_scratch/probe/h700_cleanup.sh`):
  • H700:`strace` 已 `apt-get remove` 卸载并 `apt-get clean`,`/mnt/mmc/tr2.log`、
    `tr2.err`、`ev.log`、`/tmp/mu_evrec.py` 已删;亮度节点仍为 7(未被改坏)、
    输入设备仍 3 个、无 `MuMuBriInject` 虚拟键盘残留、`/tmp/.power_key` 无(App 未跑)。
  • MIYOO:留下的只在 `/tmp`(tmpfs)—— `hall.log`、`mc.txt`、`mu_test_bl*`、
    `mu_*.sh` 等,清理脚本 `Dev/_scratch/probe/miyoo_cleanup.sh` 已写好但设备当时未插,
    **重启即可自动清空**;没装过任何包、没改过系统文件。
  • 两台的应用本体与发布包不受影响(H700 v0.3.5 / MIYOO v0.3.5M 均为部署后状态)。
