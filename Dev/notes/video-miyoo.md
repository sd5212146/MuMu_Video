# MuMuVideo 视频播放器 · MIYOO(移植中:核心链路已跑通)

> 本文件是 **视频播放器移植到 MIYOO Flip 355** 的工作笔记。当前状态:
> **源码已移植、设备上已能真出帧(47.1fps)、已部署 0.1.1M**;还差完整自检、
> 出包、以及声音(alsa)与缩略图(ffmpeg)两项未测。H700 版的实现与规范看
> `video-h700.md`(母体);MIYOO 机型事实看 `device-miyoo.md`。

| 项 | 值(移植时) |
| --- | --- |
| 源码 | `MuMuVideo-Miyoo/`(已从 H700 拷出并改完机型差异) |
| 版本 | **0.3.3**(与 H700 / 安卓统一,不再带 M 后缀) |
| 母体 | `MuMuVideo-H700/` v0.1.1 |
| 随包依赖 | `_devtools/ref/libmpv-miyoo.tar.gz`(82.58MB / 209 成员 / 解引用去重 + fontconfig 1.12.0) |
| 设备端 | `/mnt/sdcard/App/MuMuVideo/`(launch.sh + config.json + icon.png + main.py + core/ ui/ logo.png + libmpv-miyoo.tar.gz) |
| 运行数据 | `/mnt/sdcard/Saves/mu_video/`(libs 解压到这里的 libs/,208 个库 187MB) |
| 部署 | `_devtools/tools/deploy_video_miyoo.ps1`(已建;bundle 同尺寸则跳过重传) |
| 自检 | `_devtools/tools/check_video_miyoo.sh`(7 步,目标 `VERDICT: PASS`) |
| 出包 | `_devtools/tools/make_release_video_miyoo.ps1` → `Dev/release/MuMuVideo-MIYOO v<版本>.zip`;校验 `Dev/_scratch/build/verify_video_miyoo_zip.py` |
| 探测/冒烟 | `mv_miyoo_smoke.sh`(端到端取帧)、`mv_miyoo_extract.sh`、`mv_miyoo_fd.sh`、`mv_miyoo_dbg.sh`、`miyoo_video_probe*.sh` |
| 参考移植 | `miyoo/mu_music/` —— 机型差异(input/背光/盒盖/路径/字体)照抄它的做法 |

## 一、已确认的事实(2026-12-19 实测)

- **libc = glibc aarch64**(`/lib/ld-linux-aarch64.so.1`、`libc.so.6`)→ H700 那套
  `ctypes.CDLL` + 进程内 libmpv 的思路在 ABI 层面是通的。
- **系统里没有任何 libmpv**;`/mnt/sdcard/Emu/MPV/` 只有 `mpv` 二进制(0.34.0)
  和它的 ffmpeg5 依赖(`libavcodec.so.58`),**不含 libmpv.so**。
- **唯一的 libmpv 在 WiliWili 里**:`/mnt/sdcard/App/WiliWili_v1.6.0_Flip_RKMPP/lib/libmpv.so.2`
  = **mpv 0.35.0**,client API **2.0**;整套依赖 112MB(`libavcodec.so.60` 单个 51MB),
  系统里没有对应的 ffmpeg6/libass/libharfbuzz → 借它就必须把它整个 lib 目录加进
  `LD_LIBRARY_PATH`。
- **没有 `/usr/include/mpv`** → vplayer 靠解析 `render.h`/`client.h` 拿枚举的路子
  在这台机器上走不通,只能吃备用表;而备用表是按 H700 的 **0.34.1** 校准的,
  对 0.35.0 **未验证**(这正是 NOTES 第 28/29 条警告的那类坑)。
- **无硬解节点**:`/dev/video*` 不存在 → 只能软解(RK3566 4×A55,与 H616 4×A53 同级,
  预计 480p 实时、720p 勉强)。
- 显示:`/dev/dri/card0 + renderD128/129`,系统有 libEGL/libdrm/libgbm;屏幕 **640×480(4:3)**。
- 输入:`event5 = MIYOO Player1`(Xbox 码,音乐侧已解决 L2/R2 模拟轴与 ABXY 错位)。
- 卡上已有素材:`/mnt/sdcard/video/` 下 4 个中文目录、**265 个 mp4**(最大 1.19GB)。
  另已推入 ASCII 名的测试片 `/mnt/sdcard/video/mvtest.mp4`(96MB,852×480 H.264,
  与 H700 那两台同源,便于横向比帧率)。

## 二、SW 渲染已跑通(2026-12-19 实测),剩下的只有包体问题

把 H700 的 libmpv 0.34.1 依赖闭包整包搬到 MIYOO,按 `vplayer.render_frame`
的真实调用方式跑:

```
dlopen OK → initialize = 0 → render_context_create("sw") = 0  ctx ✓
loadfile = 0 → 事件 START_FILE(6) / FILE_LOADED(8) / SUB_STATS(19) / CHAPTER(18)
render = 0 → 缓冲非零采样 3065/3065(整帧有画面)
连续渲染 61.5 fps(纯 render,不含 PIL 转图与 UI;640×480)
```

对比 H700:render+PIL 取帧 35.2ms ≈ 28fps@720×480。RK3566 这边余量更足。

### 两个探针错误(差点让我误判方案不可行,记下来防重踏)

1. **API 类型字符串是 `"sw"`,不是 `"software"`。** 传错不会报错在 create
   之前,而是 `mpv_render_context_create` 返回 **-19 NOT_IMPLEMENTED** ——
   我一度据此判定“WiliWili 那份 libmpv 没编 SW 渲染”,错的。
2. **SW_* 参数要作为 `mpv_render_context_render` 的参数数组一次性传入**,
   不是用 `mpv_render_context_set_parameter`(那条路在两台机器上对 1..25
   全部返回 -19)。`vplayer.py` 里就是这个写法,探针应该直接复用真代码。

→ **教训:验设备能力优先跑项目自己的模块(推 `vplayer.py` 上去 + stub
  `core.config`),而不是凭记忆重写一遍 ctypes 序列。** 重写一遍就是
  把 NOTES 第 28/29 条的坑再踩一次。

### 真正的待决问题:包体

依赖闭包 `ldd` 递归共 207 个库,**解引用后 181MB / tar.gz 82MB** —— 跟当年
H700 否掉的数字一样(“整棵依赖树 206 个库 177MB/压缩 82MB ✘”)。
大头:libcodec2.so.1.0 14.6MB、libplacebo.so.192 6.7MB、libcrypto.so.3 3.9MB、
libx265 2.6MB、libdb-5.3 1.6MB。它们都是 DT_NEEDED,直接删会 dlopen 失败,
要裁得先验证。可选方向:

- **接受 82MB**(卡上有 61GB 空闲,下载/拷贝对小白用户是负担);
- **改走 A 路线**:直接借 WiliWili 的 `libmpv.so.2`(0.35.0,包体几乎为零),
  代价是依赖用户装了 WiliWili + 需要重标 0.35 的枚举值;
- 两个都做:优先借,借不到再自举解压自带的。

### MIYOO 两条硬约束(影响自举实现)

- **busybox tar 没编 gzip**:`tar xzf` 直接报 `invalid option -- 'z'` →
  解包只能用 Python `tarfile`(移植后 `deps.py` 自举得这么写);
- **SD 卡是 vfat,不支持符号链接** → 依赖包必须**解引用 + 按内容去重**
  平铺存放(`cp -L` + md5 去重保留短名/soname),不能直接搬 Debian 的软链结构;
  临时验证时可以先解到 `/tmp`(tmpfs)。

## 三、移植步骤(问题 2 解决后的既定路线)

1. `robocopy MuMuVideo-H700 MuMuVideo-Miyoo` 后逐文件改机型差异,顺序照音乐侧:
   `core/config.py`(路径/分辨率/字体/board 检测)→ `ui/input.py`(设备发现 +
   Xbox 码 + 模拟扳机)→ `core/vplayer.py`(libmpv 候选路径 + 枚举备用表)→
   `ui/app.py`(PWR_LOCK→`/tmp/stay_awake`、去掉 systemd-inhibit、电池节点、
   背光走 `/sys/class/backlight`、`LID_STANDBY=False`)→ `launch.sh`/`config.json`/图标。
2. 布局:640×480 是 4:3,小窗几何要重算 —— `qw=int(w*0.315)` 那套是按 720×480 调的,
   4:3 下信息区高度会挤压(视频侧 NOTES 第 48 条行距问题在小屏更容易复发),
   改完必须逐屏截图。
3. 新建 `deploy_video_miyoo.ps1` / `check_video_miyoo.sh` /
   `make_release_video_miyoo.ps1`,自检要覆盖:libmpv 端到端取帧、640×480 离屏全页面、
   逐屏英文审计、行为断言。
4. 版本号规则:MIYOO 视频线末尾标 **V**?音乐侧用的是 `M`。建议 `0.1.1V` 以示
   “视频 MIYOO 版”,待用户定。

## 会话记录(倒序)

### 2026-12-22(v0.3.3c 出包发布:H700 + MIYOO;MIYOO 本轮改动 = 音量 0-100 + 0 档电流声)

- `miyoo/core/config.py` VERSION `0.3.3a` → **`0.3.3c`**（安卓仍 0.3.3a）;`readme-miyoo.txt` 首行同步。
- `deploy_video_miyoo.ps1` → 设备 `VERSION = "0.3.3c"`;`check_video_miyoo.sh` → **VERDICT: PASS**
  （含 5b 0 档断言;当时耳机已拔:检测脚 False / 通路 2(SPK)）。
- `make_release_video_miyoo.ps1` → `MuMuVideo-MIYOO v0.3.3c.zip`（20 条 39.41 MB,
  SHA256 前 16 `0e460bc448031639`）;`verify_33c.py` 过（Readme v0.3.3c / 包内含 set_mute、
  `_fix_zero_output` / 字节与本地一致）。
- 提交 `6b0607b` 已 push;Release **v0.3.3c**(id 492160716) 附件上传成功、digest 与本地
  SHA256 MATCH。细节与 H700 侧看 `video-h700.md` 同名会话条。

### 2026-12-22(按 tips 上「0 档耳机电流声」对策;已部署 MIYOO + 自检 PASS)

- 用户要求:按 `Dev/notes/tips-miyoo-0档耳机电流声.md`(音乐版真机定案)把视频版也修上。
- 改动(只 miyoo,不动 h700):
  · `core/vplayer.py` 加 `set_mute(val)`(mpv 的 `mute` 属性,返回 `_set(...) >= 0`)。
  · `ui/app.py`:模块级 `_find_hp_det_node / _hp_det_in / _amixer_value`;
    App 加 `PATH_*` 常量与 `_amixer_set / _read_playback_path / _apply_zero_mute /
    _fix_zero_output / _watch_output`;`__init__` 加 5 个状态字段(`_hpdet_node` 等);
    挂接:`change_volume` 尾 → `_path_due = now + 0.25`、`_tick` → `_watch_output(now)`、
    `_after_standby` 重建后 → `_apply_zero_mute()`、`_SHIFT_T` += `_path_t/_path_due`。
- 与 tips 的差异(自己量过的):读通路用 `amixer cget name='Playback Path'` 而不是
  `contents` —— 两者在机器上都 ~12ms(cget 11.5 / contents 11.8),但 `contents` 首行是
  BOOL 控制(`: values=on`),简单解析会读错;cget 只印一个控制,`: values=` 就是结果。
  `_fix_zero_output` 额外门控:播放器不在(`not live`)时不动通路(静音无从保证 = 漏音)。
- 上机实测事实:gpio150 节点在、当前值 `0`(耳机插着);`cget` 读出 `Playback Path=3(HP)`, `SPK Volume=28`。
- `check_video_miyoo.sh` 新增 `== 5b) 0 档通路对策 ==`(6 组断言 + 真机检测脚/读数 +
  挂接点源码校 + `_amixer_set` 打桩不写设备)。部署 `deploy_video_miyoo.ps1` 后整支自检
  → **VERDICT: PASS**(含旧有 7 步;英文残留 0)。
- 未改 `VERSION`(仍 0.3.3a,三端统一约定);待用户戴耳机按到 0 档做听觉判定。

### 2026-12-22(音量上限对外改 0-100,130 那层刻度藏进后端;与 H700 同改)

- 用户报 MIYOO/H700 音量上限 130 对用户不友好 → 现在界面与 `settings["volume"]`
  一律 0-100 百分比(候选行 `VOLS = 0,10..100`、toast `音量 %d%%`)。
- `core/config.py` 新增 `VOL_MAX=100 / VOL_ENGINE_MAX=130 / vol_to_engine()`;
  `core/vplayer.py` 的 `self.volume`/`set_volume()` 改成用户刻度,写 mpv 时才换算
  (`volume-max` 仍 130 → 100% 的顶格响度与旧版一致)。
- 旧配置(0-130)在 `_load_settings()` 里兼容:>100 按比例映射(130→100),其余夹范围。
- 本地静态:`py_compile` 通过,换算与 `tr()` 已单点核对;完整结论见 `video-h700.md`
  的「音量刻度」小节。
- **已部署 + 上机验证**(用户要求部署):`deploy_video_miyoo.ps1` → v0.3.3a 到
  `/mnt/sdcard/App/MuMuVideo`(rkmpp bundle 同尺寸会跳过重传);常规自检与专项探针都 PASS:
  `check_video_miyoo.sh` → **VERDICT: PASS**(110 个视频/12 页离屏渲染/音量键设备
  /dev/input/event0/英文残留 0),专项探针 `Dev/_scratch/probe/vol_scale_miyoo.sh`
  → **VERDICT: PASS**(刻度换算/越界夹位/11 档候选/旧值迁移)——探针把
  `_save_settings` 打桩置空,设备 `settings.json` 没被写。

### 2026-12-20 晚(修: 播放时按音量键无提示、设置页音量数值不同步)

- **用户反馈**:MIYOO 播放时音量键能调但没有 H700 那样的提示(OSD),设置页音量数值
  也不跟着变;H700 一切正常。
- **定位**:`mu_video.log` 里从未出现 `VOL_UP/VOL_DOWN` → App 根本没收到音量键事件。
  `find_vol_device()` glob 的是 `/sys/class/input/event*`,匹配后把 `d` 原样返回 =
  **`/sys/class/input/event0`(sysfs 目录)**;`_run_vol` `os.open` 后 `os.read` 报
  EISDIR → except → 0.05s 后重开,死循环。之前“find_vol_device()=event0”的验证
  只比对了字符串含 event0,没拦住。H700 音量键和手柄在同一设备上走 `CODE_NAME`
  映射,所以 H700 无此问题。
- **实测本机 device**:event0=gpio-keys-polled(capabilities/key 位 50/51=114/115),
  event3=adc-keys 不含音量键。
- **修**(`ui/input.py`):`find_vol_device()` 返回 `"/dev/input/" + os.path.basename(d)`。
- **验证**:设备注入合成 EV_KEY 115/114 到 `/dev/input/event0` → InputManager 队列
  收到 `['VOL_UP','VOL_DOWN']`(`Dev/_scratch/probe/miyoo_vol_e2e.sh`);已部署 MIYOO;
  `check_video_miyoo.sh` 新增断言(find_vol_device 须为可 open 的字符设备 + `_run_vol`
  线程存活）→ **VERDICT: PASS**。修好后音量键走 `change_volume()` → 与 H700 一样
  有 `_toast("音量 %d")` 且 `settings["volume"]` 同步。
- **版本号**:用户要求这次 MIYOO 单独加 a → `miyoo/core/config.py` `VERSION =
  "0.3.2a"`(H700 / 安卓仍 0.3.2)。已重新部署 MIYOO(设备 config.py 校验 0.3.2a)并
  跑 `check_video_miyoo.sh` → **VERDICT: PASS**。
- **打包发布**:`Updata.txt` 加 v0.3.2a 条目后重打 `Dev/release/MuMuVideo-MIYOO v0.3.2a.zip`
  (20 条目 38.34MB,Readme 首行 / 包内 config.py 均为 v0.3.2a,sha256
  `cb9c1c55…`);旧 v0.3.2 zip 由脚本自动删除。`gh_release.ps1` 改为 tag `v0.3.2a` /
  只传 `MuMuVideo-MIYOO*.zip`(H700 / 安卓仍看 v0.3.2 release)。
- **推送**:commit `974200f` 已推 `origin/main`;GitHub Release
  <https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.2a> 已建(id=490054464,
  非 draft),附件 `MuMuVideo-MIYOO.v0.3.2a.zip`(38.34MB)上传完,在线 SHA256 与本地
  一致(`cb9c1c55…`)。

### 2026-12-21 下午(打包发布 v0.3.1)

- `MuMuVideo-MIYOO v0.3.1.zip`(20 条目 38.34MB) 重打并校验(Readme 首行 v0.3.1、全屏 Y/退出/恢复说明、
  Updata 新条目、py/sh 全 LF、含 _ask_exit_app 与 power 图标)。


### 2026-12-21 下午(退出程序移到设置最外层; 已推)

- 用户要求退出放设置最外层(不要二级菜单)。`_setting_groups()` 末尾加 exit 伪分组(power 图标, rows 空),
  `_handle_set_home` A → `_ask_exit_app()`; `_set_group_card` 无摘要居中 + 不画箭头; graphic 加 power 图标。
- 已重推(按要求未跑自检)。


### 2026-12-21 下午(设置→功能设置加“退出程序”; 已推)

- 与 H700 同改: 功能设置 `__exit_app` → 二次确认(默认停在取消) → `_quit_now()`; i18n 3 条英文。
- 已推 MIYOO + `check_video_miyoo.sh` → **VERDICT: PASS**。


### 2026-12-21 下午(全屏 Y=呼出/收起控件(不暂停))

- 与 H700 同改(`_handle_fs_keys` Y 全屏播放中呼出/收起控件不暂停; 渲染条件加 `_ctrl_shown()`;
  提示/guide/i18n 同步; check_video.sh 加断言)。用户重新插上 MIYOO 后已推最新
  (`deploy_video_miyoo.ps1`, v0.3.1) + `check_video_miyoo.sh` → **VERDICT: PASS**。


### 2026-12-21 下午(修: 候选页翻页返回外层光标错位; 已推)

- 音量选 100 按 A 后光标落“扳机双击切集”: 候选页与设置行列表共用 page_no, 回来没还原。
  已同 h700 修(`_apply_row` 记外层页/游标, `_leave_options()` 还原; A/B/None 三处)。
- 已重新部署到 MIYOO 并自检 `check_video_miyoo.sh` → **VERDICT: PASS**。


### 2026-12-21 下午(功能设置新增“恢复初始设置”)

- 与 H700 同改: 功能设置加 `__reset_settings` → 二次确认(tracks 面板, 默认停在取消) →
  `_reset_settings()` 全部设置回默认值并立即生效(不动视频/收藏/观看记录); i18n 加英文。
- 已重新部署到 adb `7ba545be793bd641` 并跑 `check_video_miyoo.sh` → **VERDICT: PASS**(英文残留 0)。
  自检旧断言同步: `LIBMPV_BUNDLE` 应是 `libmpv-rkmpp-miyoo.tar.gz`; `thumb` 默认 True / `view_idx` 默认 1(宫格)。


### 2026-12-21 下午(部署 0.3.1; 音量设置 bug 修复; 启动页英文)

- adb 7ba545be793bd641 已部署 v0.3.1(`deploy_video_miyoo.ps1`)。启动页副标题走 tr,
  i18n 加 "MuMu 视频 · Linux 掌机版" 英文。
- 音量 bug 与 H700 同源(设置页 `_opt_pick` 存的是台阶下标而不是数值: 选 100% 被存成 10):
  已同改 `_opt_pick` / `_opt_current`; 尚未重新部署。


### 2026-12-21 下午(发布打包:包内带 Readme.txt + Updata.txt)

- `make_release_video_miyoo.ps1`: readme 源改 `Dev/tools/readme-miyoo.txt`, 并在 stage 根加 `Updata.txt`;
  实产 `Dev/release/MuMuVideo-MIYOO v0.3.1.zip`(20 条目 38.34MB, 旧 v0.2.5 已清)。


### 2026-12-21 下午(版本号统一升级 0.3.1)

- `miyoo/core/config.py` `VERSION`: `0.2.5` → `0.3.1`(与 H700 / 安卓三端统一,不带后缀)。


### 2026-12-21 下午(启动页:与 H700 同款品牌红渐变启动页)

- 与 H700 同一改(miyoo/ui/app.py): `__init__` 加 `self.screen = None`; `run()` 在 `_scan_async()` 后
  调 `self._splash()`(展示 `SPLASH_HOLD = 1.6` 秒, 任意键跳过; `_handle` 在 splash 时 return);
  `render_splash` 换参考 MuMuPlayer 的样式: 品牌红竖渐变 `#e53935 → #7f1414` + 圆角透明 logo 200px
  + 标题 `config.APP_NAME` 40 号白粗体(h/2+96) + 副标题 `MuMu 视频 · Linux 掌机版`(h/2+134)
  + 底部 `v<版本>`(h-20) + 扫描中提示(h-44)。
- 验证: 离屏图 `Dev/_scratch/refs/splash_miyoo.png`; `_splash()` 实测 ~1.66s 后 screen 复位 None。


### 2026-12-19 下午(MIYOO 硬解落地:自带 rkmpp libmpv + 解码方式设置)
- 用户选“自己带一份”硬解库。调研确认:MIYOO(RK3566)有 MPP
  (`/dev/mpp_service`+`/dev/rga`+`librockchip_mpp.so`);WiliWili 的
  `libmpv.so.2`(mpv 0.35)**引用 AV_HWDEVICE_TYPE_RKMPP**,而随包的
  Debian libmpv 0.34.1 没编 rkmpp。
- **功能闸门**:用项目自己的 LibmpvPlayer 跑 WiliWili libmpv.so.2,
  全链路 OK(start/load/render/seek/probe/tracks)。**关键:硬解必须
  用 `rkmpp-copy`**——`rkmpp`(非 copy)输出 DRM prime,SW render 读到黑帧
  (实测 luma=0.0)。
- **枚举兼容**:0.35 的 render 枚举与 0.34.1 一致(SW_SIZE=17 等),
  备用表直接兼容,无需重标。
- **自带包**:`_devtools/ref/libmpv-rkmpp-miyoo.tar.gz`(45 库/40.41MB,
  比原 0.34.1 包 82MB 还小!ffmpeg6 压缩率高)。在设备上用 python
  tarfile 打包(busybox tar 无 gzip),平铺无软链。
- **代码改动**(config/vplayer/app/i18n):
  · config: LIBMPV_BUNDLE 换名;候选优先 LIBDIR/libmpv.so.2;新增
    `HWDEC_MODES=[(auto,自动)(hw,硬解)(no,软解)]` 与 `HWDEC_MAP={auto:auto,hw:rkmpp-copy,no:no}`;
    DEFAULT hwdec=no→auto;
  · vplayer: __init__ 把友好模式映射成 mpv 值;新增 `set_hwdec()` 热切;
  · app: 音频设置组把“硬解说明”换成“解码方式”cycle;_opt_current/_opt_pick
    特例存 mode 字符串;_set_changed 调 set_hwdec 即时生效。
  · ⚠ 修正:“解码方式”一开始放在“音频设置”组不合理(hwdec 是**视频**硬解,
    与音频解码无关)——已移到“播放设置”组,并删掉只剩这一项的空“音频设置”组。
    H700 同步。
- **验证**:清旧 libs 解压新包后,`_load_libmpv` 加载的是 libmpv.so.2;
  auto/hw(rkmpp-copy)/no 三模式都渲染非黑帧。VERDICT: PASS。
- **H700 对比**:全winner H616 无 cedar 用户态库,系统/WiliWili 都软解
  → H700 不能硬解。为 UI 一致也加了“解码方式”设置,但 HWDEC_MAP
  把 hw→auto(实际软解),desc 注明。
- ❗ **未验证项**:这台开发机只有 852×480 片,量不出 4K/1080p 硬解帧率
  提升——必须用户拿真高分辨率片实测。需重打发布包(新 bundle+设置)。

### 2026-12-19 下午(用户日志定位爆音根因 + 音量键读错设备)
- 用户日志(`_devtools/LOG/mu_video/log/mu_video.log`)关键证据:
  heartbeat 的 **fps 只有 5-7**(正常 40+),播的是「魔神坛斗士OP2
  武士之心『**4K** Hi-Res』」与 206s 高码率片。→ **软解 4K/高码率
  1080p 把 RK3566 四核吃满 → 音频线程喂不上 ALSA buffer → 爆音**,
  持续饿死时输出劣化(用户描述为“声音慢慢变小”)。进游戏正常是因为
  游戏轻、自己重初音频。音乐版日志干净(err=0),码率低有余量。
- 用户跑的 0.2.1M **不含**上一轮出包后加的 framedrop/audio-buffer/
  暂停抽帧——那些正是治爆音的关键,本轮已推 MIYOO。
- **音量键“调了没反应”根因**:MIYOO 音量键在 **event0(gpio-keys-polled)/
  event3(adc-keys)** 上,不在手柄 event5。InputManager 只开 event5 所以
  收不到。capabilities/key 位图解码:高字 bit50/51 = 全局 114/115。
  **修**(`ui/input.py`):新增 `find_vol_device()` + `_run_vol()` 线程,
  专读音量键设备把 VOL_UP/VOL_DOWN 投进同一队列。
- **验证**:`mv_audio_fix_check.sh` → find_vol_device()=event0、_run_vol
  存在、四个 mpv 优化选项在位、暂停抽帧守卫在位。VERDICT: PASS。
- 待用户实测:新包下 1080p 爆音是否缓解、音量键能否调。4K 软解仍
  十本不行——需硬解(下一步查 rkmpp 路线)。

### 2026-12-19 下午(三处圆角 UI 修复)
- 用户报三个圆角对齐问题(要求“实在不行用直角”,实际都解了):
  1. 字幕/音轨弹框顶部色条比背景圆角矩形“长一节”;
  2. 小窗播放框是圆角但视频图是直角,露在外面;
  3. 关于页顶部色条同问题1。
- **根因**:色条用 `rect_r(...,5)` 画在 `rect_r(...,16/18)` 卡片上,
  小半径近直角的色条顶部两角超出卡片大圆角曲线→多出一截。
- **修**(`ui/graphic.py` 新增 `top_bar(box, radius, bar_h, color)`):
  用卡片圆角遮罩 + 顶部 bar_h 行矩形取交集裁切后再 alpha 合成,
  色条顶部两角 = 卡片顶部两角。面板/关于页两处调用处换用 top_bar
  (面板 radius=16、关于页 radius=18)。
- **小窗视频框**(`video_frame`):原来 rounded 只在 fill 分支生效,
  keep/stretch 直接贴不圆角。改为末尾统一用圆角遮罩 paste
  (`cover_fit` 传 0 避免重复),圆角外透出下方已画的 `rect_r(...8)`
  卡片背景;调用处补 `rounded=8`。
- **验证**:H700+MIYOO 都渲染 panel/about/windowed 三图,拉回目检
  色条贴合、视频圆角正常。
- ⚠ 晚于出包:上一轮 `MuMuVideo-*.zip` 不含这三修,需重跑
  make_release_video*.ps1。

### 2026-12-19 下午(轨道面板拆成字幕/音轨两个按钮)
- 用户反馈:全屏里 `sub`(循环切字幕)与 `tracks`(字幕+音轨合并面板)
  职责重叠,要求**各司其职**——一个只管字幕、一个只管音轨。
- **改法**(H700 与 MIYOO 一致):
  · `FS_CTRL` 把 `tracks` 换成 `audio`(图标 audio);保留 `sub`;
  · `open_tracks()` 拆为 `open_sub_panel()`(只列字幕轨+关闭项)与
    `open_audio_panel()`(只列音轨,单轨置灰);面板带 `title` 字段;
  · `_activate_fs`:`sub`→open_sub_panel、`audio`→open_audio_panel;
  · `_render_list_panel` 标题改成 `panel.get("title", ...)` 动态;
  · i18n 加“无音轨”。
- **验证**:MIYOO `mv_two_panels.sh` 分别渲染两面板 PASS(字幕面板
  title=字幕、音轨面板 title=音轨,截图目检各自独立);H700
  导入检查 open_sub_panel/open_audio_panel=True、open_tracks 已移除、
  FS_CTRL=[prev,play,next,sub,audio,fav,window]。
- ⚠ **本次改动晚于上一轮出包**:之前打的 `MuMuVideo-H700 v0.2.1.zip` /
  `MuMuVideo-MIYOO v0.2.1M.zip` 不含此拆分,需重新跑 make_release_video*.ps1。

### 2026-12-19 下午(新功能:播放页轨道面板 MKV 多字幕/多音轨)
- 背景:用户会播 MKV(常带多条内嵌字幕/音轨)。排查发现后端全支持
  (`sub_tracks`/`audio_tracks`/`set_sub`/`set_audio`/`cycle_*`),但
  只能盲切(播放页按 X/MENU 循环),设置页无轨道列表。
- **方案**:轨道是每文件动态信息,不适合放全局设置页→在**全屏
  暂停控件行**新增“tracks”按钮(图标 list),按 A 开轨道面板。
- **实现**(H700 与 MIYOO 两版一致,`ui/app.py`):
  · `FS_CTRL` 加 `"tracks"`(变 7 项:prev/play/next/sub/tracks/fav/window);
  · `open_tracks()` 构造 `self.panel={kind:"tracks",items,sel}`,items =
    字幕段(header+各轨+关闭字幕/无内嵌字幕)+音轨段(header+各轨/单音轨),
    每项带 selected 标记与 act 回调(`_pick_sub`/`_pick_audio`/`_sub_off`);
  · `_handle_panel` 通用分支重写:导航**跳过 header 与 disabled 项**;
  · 新增 `_render_list_panel()`:分区表头 + 高亮 + 已选圆点 + 置灰
    + 滞动窗口(maxrows=8 保 sel 可见);渲染分发加 `kind=="tracks"`;
  · `core/i18n.py` 加“字幕 / 音轨”“↑↓ 选择…”“无内嵌字幕”等 7 条。
- **验证**:`mv_tracks_check.sh`(导入/方法/FS_CTRL)PASS;
  `mv_tracks_render.sh` 端到端(真 libmpv 装载→读轨→渲染 PNG)PASS,
  面板图目检正常(TEST-VIDEO 那支 0 字幕/1 音轨,降级态显示正确)。
- MIYOO 已推设备;H700 本地已改,设备未连,待接上后 `deploy_video.ps1` 推。

### 2026-12-19 下午(新功能:隐藏全屏底部进度条)
- 需求:两个视频播放器都加“隐藏进度条”开关,默认关,开后隐去全屏
  播放时底部的细进度条(`_render_mini_progress`)。
- **改动**(H700 与 MIYOO 两版一致):
  · `core/config.py`:DEFAULT_SETTINGS 加 `"hide_progress": False`;
  · `ui/app.py`:设置菜单“功能设置”分组加 toggle 行(key=hide_progress,
    label=“隐藏进度条”);`_render_mini_progress` 开头 `if settings.get
    ("hide_progress", False): return`;
  · `core/i18n.py`:加“隐藏进度条”/“隐去全屏播放时底部的细进度条”
    两条英文翻译。
- **验证**:`mv_verify_hideprog.sh` → VERDICT: PASS(默认 False、
  菜单含行、mini_progress 早退、英文翻译到位)。MIYOO 已推设备;
  H700 本地已改,设备未连,待接上后 `deploy_video.ps1` 推。

### 2026-12-19 下午(充电状态不变化 + 合盖关背光选项失效)
- **Bug1 充电插拔不变化**:原代码只读 `battery/status`,rk817 PMIC 上
  这个节点在插拔瞬间更新滞后。设备实测节点:`ac/online=1`(插电)、
  `usb/online=0`、`battery/status=Full`。**修**(`ui/app.py:_read_charging`):
  优先查 `ac/online` 与 `usb/online`(即插即变,1=插电),任一为 1 就算
  充电;回退才读 `battery/status`。保留“不能写 `chargin in st`”的
  精确匹配注释(Discharging 含 chargin)。
- **Bug2 关了“合盖关背光省电”仍关背光**:**键名不一致**。`config.py`
  默认项写的是孤儿键 `"brightness": True`,但代码逻辑与设置菜单
  都用 `"lid_blanking"`。导致:显示用 `get("lid_blanking")`→None→“关”,
  行为用 `get("lid_blanking", True)`→True→照样熄屏 → “显示关、行为开”。
  **修**(`core/config.py`):`"brightness"` 改回 `"lid_blanking": True`,
  并补上缺失的 `"show_fps": False`(同类 toggle 默认不一致隐患)。
- **验证**:`mv_verify_bugs.sh` → VERDICT: PASS(lid_blanking 在 DEFAULT
  且为 True、brightness 已删、show_fps 已加;_read_charging() 当前=True
  走 ac/online=1)。旧 settings.json 已删,下次启动走新默认。
- 待用户上手:实际拔一次充电器看闪电图标能否秒切;实际合盖
  (选项关时不应熄屏、选项开时应熄屏)。
- ⚠ **二次修正(用户反馈“还是一直显示充电中”)**:上一版
  `_read_charging` 在 ac/usb 都为 0 时还会**回退读 battery/status**,
  而满电拔充电器后 rk817 的 status 会滞留 "Full" 一段时间 → 回退
  分支又返回 True → 拔了还显示充电。**正确逻辑**:online 节点只要
  能读到就完全信它(都为 0 → 直接 False,不回退 status);仅当
  online 都缺失/读不到时才回退 status。`mv_charge_logic.sh` mock 6 个
  分支全 PASS(含“拔电+status滞留Full→False”关键场景)。
- ⚠ **测试盲区**:MIYOO 跑 ADB 时 USB 线本身在供电,ac/online 恒为 1,
  无法通过 ADB 复现“拔电”。用户必须**完全拔掉 USB/充电器看实体屏**,
  闪电应在 ≤2s 内消失。音乐版 `miyoo/mu_music/ui/app.py` 已同步此修复。

### 2026-12-19 下午(MIYOO 缩略图:无 ffmpeg 也能开)
- 用户反馈“所有的缩略图都没显示”。之前 `thumb=False` 是因为笔记里
  写了“MIYOO 无 ffmpeg/ffprobe → 缩略图无解”。但那是针对子进程
  `mpv --vo=image` 不落盘的实测;当时没考虑**进程内 libmpv 本身就能抽帧**
  ——播放页的 SW render 管线就是抽帧。
- **实现**(`core/vlibrary.py`):
  · 新增常驻后台线程 `_thumb_worker_loop`,自持一个 `LibmpvPlayer(audio=False)`
    实例(与主播放器隔离,避开 vplayer 的线程绑定限制);
  · `make_thumb()` 优先 ffmpeg(H700 行为不变),无 ffmpeg 时回退到
    `_make_thumb_libmpv()` 投递任务 + 等 Event;
  · 抽帧参数:**不抓开头**(黑场淡入/台标必黑)。多点采样 20%/45%/70%
    三个候选点,逐点 `seek_to` + 等 pos 追上(±3s) + render,算 8×8 均值
    luma,**挑最亮的一张**;luma>40 提前短路不再采后面。**play=True**
    (暂停态下 mpv 不为 seek 后新位置解码帧 → 黑屏,笔记“file-loaded
    后立刻取帧会全黑”同理)。
- ⚠ **踩坑**:`v.dur` 在抽帧时经常还是 0(时长探测与抽帧同线程排队,
  谁先谁后不定),导致候选退化成 `[1.0]` 正好落在黑场淡入→全黑
  (实测 luma 1.7/1.5)。而且 mpv 的 `duration` 在 file-loaded 后还要
  短暂才填上,单次 `probe()` 读到 0。修:装载起播点先给安全 30s,
  file-loaded 后**轮询等 duration 真出现**(最多 2s),彻底读不到
  就用固定 `[30,60,120]` 兑底,绝不落到 1s。
- **实测(修后)**:TEST-VIDEO 两支 3.36s / 2.51s,luma **194.9 / 101.3**,
  PNG 88-93KB 真画面(人物+字幕+bilibili 水印可见,拉回本地目检确认)。
- **默认值**(`core/config.py`):`thumb: False → True`、`view_idx: 0 → 1`
  (进宫格才能看到缩略图)。旧 settings.json 已删。
- **与主播放器的互斥**:主 App 在播放页时,抽帧线程也在跑,两个
  libmpv 实例并行。实测 RK3566 4×A55 能扛住(主 47fps + 后台
  抽帧),但 CPU 会明显发热。后续可考虑“进播放页时暂停抽帧队列”。
- **验证脚本**:`Dev/_scratch/probe/mv_thumb_direct.sh`(单支)、
  `mv_thumb_both.sh`(两支)、`mv_thumb_smoke.sh`(启启 8s 看队列)。

### 2026-12-19 下午(启动器菜单闪退:随包 Mesa EGL 遮蔽系统 Mali EGL)
- **症状**:从 MIYOO 启动器菜单点 MuMuVideo,画面一闪即回桌面;重启设备也一
  样。日志 `/mnt/sdcard/Saves/mu_video/log/mu_video.log` 里每次都是:
  `ERROR SDL 不可用: SDL_CreateWindow failed: EGL not initialized`
- **根因**:随包 libs 目录(208 个 Debian arm64 库)含 `libEGL.so.1` /
  `libgbm.so.1` / `libdrm.so.2`(来自 libplacebo 的 DT_NEEDED)。
  launch.sh 把该目录排在 LD_LIBRARY_PATH 首位 → SDL KMSDRM 加载到 Mesa
  EGL → MESA-LOADER 找不到 `rockchip_dri.so` → EGL_NOT_INITIALIZED。
  系统的 Rockchip/Mali EGL 在 `/lib`,正确但被遮蔽。
- **为什么之前没暴露**:自检脚本 `check_video_miyoo.sh` 全程用
  `MU_OFFSCREEN=1`,不走 SDL 窗口创建。
- **修复**:`launch.sh` 加 `export LD_PRELOAD="/lib/libEGL.so.1
  /lib/libgbm.so.1 /lib/libdrm.so.2"`。动态链接器先加载系统 Mali 图形栈,
  后续 SDL dlopen libEGL 命中已加载实例,不走随包路径。随包目录仍排在
  `/usr/lib` 前面保证 libmpv 依赖自洽(坑 1 不变)。
- **验证**:`arm_release_ver: g13p0-01eac0, rk_so_ver: 3`(Mali 驱动加载);
  BOOT_LOG 完整:`App() done sdl=False player=True`;心跳正常。
- 附带修掉 `vplayer.py:567` 的 `self.log(...)` → `self.log.log(...)`
  (logger 是模块不是函数,触发会 TypeError);`main.py` 去掉 re-raise
  改为写完日志后正常退出,并提前往 `/tmp/mv_boot.log` 写 breadcrumb。
- 还差的:**从启动器菜单实机测声音/按键**、640×480 布局逐屏截图目视、
  背光/合盖实测。

### 2026-12-19 中午(声音/缩略图两个未知项查清 + 自检与出包完成)
- **声音**:`LibmpvPlayer.start(audio=True)`(ao=alsa)起得来、pos 按音频
  时钟实时推进。但 `/proc/asound/card0/pcm0p/sub0/status` 的
  `owner_pid=1236` 是 **MainUI(启动器)**,不是我们 —— 从 adb 起进程时
  启动器仍占着声卡。**是否真出声必须从启动器菜单里测**(音乐版能出声,
  说明从菜单启动时 MainUI 会让出设备)。已写进 Readme 常见问题。
- **缩略图/时长**:MIYOO **没有 ffmpeg/ffprobe**(只有 aplay/arecord);
  `mpv --vo=image --image-format=png` 跑了但**不落盘**(exit=0、目录空)。
  → 缩略图无解,MIYOO 默认 `thumb=False` + `view_idx=0`(列表视图);
  → 时长改用随包 libmpv 探:`_probe_duration_libmpv()`,**实测 0.15~0.73s/个、
  6/6 命中**,中文文件名正常。
- ⚠ 踩到一个真 bug:复用同一个 libmpv 实例连续探时长时,没等 file-loaded
  就读 `duration` 会把**上一个片子的时长**抄过来(实测两个不同片子都回
  523.0s)。修成循环里先 `if not p._file_loaded: continue`,修完 523/480/428
  就分开了。已写进 `check_video_miyoo.sh` 第 3 步(多个片子时长全相等就报错)。
- **新建三个工具**:`check_video_miyoo.sh`(7 步)、`make_release_video_miyoo.ps1`、
  `verify_video_miyoo_zip.py`;`_devtools/release/Readme-Video-MIYOO.txt`。
- **自检结果**:`VERDICT: PASS` —— 导入 10/10、枚举 SW_SIZE=17/SW_POINTER=20/ADV=10
  (与 H700 备用表一致)、首帧非黑、**47.3fps**、时长回退 4 个 2.0s、
  12 页离屏渲染 OK、机型/几何/行距/充电/SEEK_GRACE 断言全过、英文审计 0 条。
  日志 `Dev/_scratch/logs/mv_miyoo_check4.log`。
- **出包**:`Dev\release\MuMuVideo-MIYOO v0.1.1M.zip` 19 条目 / **82.14 MB**,
  `verify_video_miyoo_zip.py` 10 项全 PASS。
- 自检脚本自身踩两处:①file-loaded 后立刻取帧会全黑(给 2s 重试窗);②英文
  审计把被 `clip()` 截断的演示片名误报成残留(改成双向前缀比)。
- 还差的:**从启动器菜单实机启动测声音/按键**(只能你上手)、640×480 布局
  逐屏截图目视、背光/合盖实测。

### 2026-12-19 中午(B1 开工:源码移植完成 + 设备上真出帧)
- 用户选 B1(82MB 随包自带 libmpv,自动部署)。完成:
  · 依赖包重新生成并修了一个**致命细节**:按 `ldd` 拷过来的
    `libfontconfig.so.1` 是软链指向的 1.10.1(缺 `FcWeightFromOpenTypeDouble`),
    必须换成同目录的 **1.12.0** 且两个名字都放(H700 坑 27 在 MIYOO 上重现了)。
  · `robocopy` 拷出 `MuMuVideo-Miyoo/`,逐个改机型差异:`core/config.py`
    (Saves 路径 / 640×480 / device-tree 识别 / wqy 字体 / 扫描根与排除集 /
    LIBMPV・FONTCONFIG 候选)、`core/deps.py`(PYLIBS 改到 RUNTIME_DIR、
    改用 config.LIBMPV_BUNDLE)、`ui/app.py`(PWR_LOCK→`/tmp/stay_awake`、
    HALL→`hall-mh248/hallvalue`、PWR_SCRIPT→空、电池节点→`battery/`)、
    `ui/input.py`(直接用 `miyoo/mu_music/ui/input.py`,它是超集)。
  · 新建 `launch.sh` / `config.json` / `icon.png`(72×72 RGBA,从 logo 缩放)、
    `deploy_video_miyoo.ps1`。删掉了 H700 专用的 `MuMuVideo.sh`。
- **两个必须记住的 MIYOO 坑**:
  1. `LD_LIBRARY_PATH` 里**随包目录必须排在 `/usr/lib` 前面**。排后面时系统旧库
     先被命中 → `libopenmpt.so.0: undefined symbol: mpg123_param2` → 段错误。
     (实测两种顺序对比确认)
  2. **同进程里刚 `tarfile.extractall` 完就 dlopen 会失败**(报依赖找不到),
     而新进程完全正常。已排除:包缺件(209 成员全部落盘、尺寸一致)、
     路径顺序、FD 耗尽(fd=4/limit=1024)、文件不可读(open() 能读)。
     定性为“新建目录/文件在同进程 loader 视角不可见”的内核可见性问题。
     **工程解法**:`main.py` 在自举后若本进程仍加载不到 libmpv 就
     `os.execv` 重启一次(`MU_BOOTSTRAPPED` 防死循环)+ `deps` 解压后 `os.sync()`。
     已验证首次运行链路:自举→重启(同 pid)→第2次正常出帧。
- **设备实测结果**:`MU_OFFSCREEN=1 main.py player` → 640×480、识别
  MIYOO-Flip-355、扫到 266 个视频、`SHOT_OK`;端到端取帧
  `player start=True / load=True / 帧均值264(非黑) / dur=1948.2 / 47.1fps`。
- 还没做:`check_video_miyoo.sh`、`make_release_video_miyoo.ps1`、
  **声音(`ao=alsa`)与缩略图(ffmpeg 在 MIYOO 上是否存在)两项未测**、
  640×480 的布局逐屏目视(4:3 下小窗几何要重算)、从启动器菜单实机启动。
- 工具坑:`deploy_video_miyoo.ps1` 第一版带中文的双引号字符串让 PS5.1 报
  莫名其妙的“`<` 运算符”解析错误;改成**纯 ASCII** 后正常。新建 .ps1 优先 ASCII。

### 2026-12-19 中午(B 路线验通了:SW 渲染在 MIYOO 上跑出真帧)
- 用户选 B(自己带一份带 SW 输出的 libmpv)。先把可行性验到底:
  `Dev/_scratch/probe/h700_mpv_closure.sh`(量闭包)→ `h700_mpv_flat.sh`(打包)
  → `miyoo_h700libmpv.sh`(MIYOO 上端到端)。
- 结果:`render_context_create("sw")=0`、`render=0`、整帧非零、
  **61.5fps 纯渲染**。B 成立。
- 中途两次误判都是我的探针写错(见第二节那两条),包括一度宣布
  “WiliWili 那份不支持 SW” —— 那个结论作废,所以 **A 路线重新可选**。
- 新增设备事实:MIYOO glibc = **2.36(Buildroot)**,比 H700 的 Debian 新,
  所以 Debian 的库能直接跑;但 busybox tar 无 gzip、vfat 无软链。
- 包体 82MB 这个数得用户定(接受 / 裁剪 / 改回 A 路线)。
- 卡上多了两个测试文件:`/mnt/sdcard/video/mvtest.mp4`(96MB)、
  `/mnt/sdcard/video/mpvflat.tar.gz`(86MB),`/tmp/mpvlib`(tmpfs,重启即消)。

### 2026-12-19 上午(移植探测第一轮)
- 用户插上 MIYOO,要求“准备移植视频播放器”。
- 跑了 5 个探测脚本,拿到上面「已确认的事实」与「卡住的问题」。
- 结论:**先别急着抄代码**,libmpv 这一关没过(见第二节)。要么找到可用的
  SW 渲染 libmpv,要么换架构(子进程 + 帧管道)。这一步定了,后面才是体力活。
