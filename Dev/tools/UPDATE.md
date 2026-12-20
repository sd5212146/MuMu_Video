# MuMuVideo 更新日志(UPDATE)

> 按机型分两条独立版本线,**倒序**(最新在上)。版本号唯一来源是各平台 `core/config.py:VERSION`,任何一位不得出现数字 4。
> 内容依据 [`Dev/notes/`](../notes) 里的会话记录整理。**说明**:0.1.1→0.2.x 之间笔记未逐条钉死每个小版本的发布边界,0.2.x 段落按功能归并列出;更早(0.1.0 / 0.1.1)有明确的出包记录。

---

## H700 线

### v0.2.2(当前)
- 与 MIYOO 线同步维护,保持两版 UI/行为一致。
- "解码方式"设置从"音频设置"组移到"播放设置"组(hwdec 是视频硬解,与音频无关),并删掉因此变空的音频设置组。
- 三处圆角 UI 修复:弹框顶部色条贴合卡片圆角(新增 `graphic.top_bar()`,遮罩交集裁切);小窗视频框统一圆角 paste;关于页顶部色条同修。
- 轨道面板拆成**字幕 / 音轨两个独立按钮**(`sub` 只管字幕、`audio` 只管音轨),面板标题动态;移除合并的 `tracks` 按钮。

### v0.2.1
- **新功能 · 隐藏进度条**:设置→功能设置 toggle `hide_progress`(默认关),开后全屏底部细进度条隐去。
- **新功能 · 轨道面板**:MKV 多字幕/多音轨可直接选(全屏暂停控件行进入),分区表头 + 高亮 + 已选标记 + 置灰,导航跳过 header/disabled 项。
- **新功能 · 长按方向键加速快进**:`input.held_dir()` 轮询判断是否仍按住,按持有时长加速连续 seek(步进与间隔逐级放大)。
- **1080p 卡顿 / 爆音调优(软解)**:`audio-buffer=0.5`、`framedrop=vo`、`vd-lavc-skiploopfilter=nonref`、`vd-lavc-fast=yes`、`sws-scaler=bilinear`;播放页时暂停后台缩略图抽帧,不再抢第二个 libmpv 实例的 CPU。
- **解码方式设置**(自动/硬解/软解,默认自动):H700 无 cedar 用户态硬解库,`HWDEC_MAP` 把 hw→auto(等同软解),desc 注明"本机无硬解库"——仅为与 MIYOO UI 一致。
- 三项新功能经 SSH 部署到设备并自检 `VERDICT: PASS`。

### v0.1.1
- **seek 宽限窗定 2.0s**:修复"偶发卡零点几秒"——自愈曾把 mpv 正常寻址缓冲误判成故障、再补发一次 seek 把卡顿放大成两次。`SEEK_GRACE` 3.0→2.0,断言钉区间 `1.5 ≤ SEEK_GRACE ≤ 3.0`。
- **充电状态秒切**:顶栏电量 `capacity`(20s)与 `status`(2s)拆成独立缓存,不再共用时间戳导致插电最长 20s 才出闪电。
- **播放页行距按字体度量算**:新增 `graphic.line_h()`(缓存 `getmetrics()`),修标题与信息行墨迹重叠(实测空白从 −3px→9px)。
- **合盖唤醒花屏 / 自动退出修复**:`recreate_renderer()`(丢 AA 纹理缓存),`_after_standby` 醒来即重建,`run()` 异常到 3/7 自动重建、上限提到 20;`_present()` 补返回值检查。
- **充电判据精确匹配**:原 `"chargin" in status` 会被 `Discharging` 命中(不插电也显示充电),改 `st in ("charging","full")`。
- **性能**:每帧重算的 `clip()` 加 `(文本,字号,宽度)` 结果缓存,小窗整帧 27.9→21.9ms。
- 发布 `MuMuVideo v0.1.1.zip`(20 条目 / 2.33MB,含三个自举包),`verify_video_zip.py` 11 项全过。

### v0.1.0(首版)
- 进程内 libmpv + `MPV_RENDER_API_TYPE_SW` 软件渲染架构;真机 852×480 H.264 取帧 25.6fps 满帧实时。
- 视频库默认宫格;播放页全屏 / 小窗两模式 + 三态焦点机;B 逐级退出、START toggle、L2/R2 双击切集回绕、↑↓ 调屏幕亮度。
- 主题重做:6 深 1 浅,默认墨黑 + 品牌红;对比度用标准 WCAG(带 sRGB 线性化)验收。
- **随包 libmpv**:只打 `libmpv.so.1 + libfontconfig.so.1.12.0`(压缩后 ~1.11MB),系统版优先、加载失败才自举解压——小白用户零操作、不联网不 apt。
- 分页游标统一为"页内游标"约定,修跨页选择/尾页钳制;`main.py` 强制进自检。

---

## MIYOO 线

### v0.2.2M(当前)
- **rkmpp 硬解落地**:自带 `libmpv-rkmpp-miyoo.tar.gz`(mpv 0.35 + ffmpeg6,45 库/40MB,比软解包 82MB 还小)。关键:硬解必须用 `rkmpp-copy`(`rkmpp` 输出 DRM prime,SW render 读到黑帧)。0.35 的 render 枚举与 0.34.1 备用表一致,无需重标。
- **爆音根因定位 + 音量键修复**:日志确认 fps 掉到 5-7 = 软解 4K/高码率吃满 RK3566 → 音频线程饿死 ALSA buffer。推上软解调优(framedrop/audio-buffer/暂停抽帧守卫)。音量键在 event0/event3 而非手柄 event5,新增 `find_vol_device()` + 独立线程投递 VOL 事件。
- **充电判据修好**:优先读 `ac/online`/`usb/online`(即插即变),online 能读到就完全信它(都为 0→直接 False,不回退 `battery/status`——满电拔电后 status 会滞留 "Full")。
- **合盖关背光选项失效修复**:孤儿键 `"brightness"` 与代码用的 `"lid_blanking"` 不一致导致"显示关、行为开",改回并补 `"show_fps": False`。
- 三处圆角 UI 修复、轨道面板拆字幕/音轨、解码方式移入播放设置组(与 H700 同步)。

### v0.1.1M(移植首版)
- 从 H700 `robocopy` 移植并逐文件改机型差异:640×480(4:3)布局、Saves 路径、device-tree 识别、wqy 字体、Xbox 码手柄与 L2/R2 模拟扳机、stay_awake/hall-mh248 盒盖、背光走 `/sys/class/backlight`、`LID_STANDBY=False`(待机交 keymon)。
- 进程内 libmpv SW 渲染端到端跑通,实测 **47.1fps**;随包 Debian 库依赖闭包(82MB),用 Python `tarfile` 解包(busybox tar 无 gzip)、解引用去重平铺(vfat 无软链)。
- **缩略图无 ffmpeg 也能开**:常驻后台线程复用进程内 libmpv 抽帧,多点采样挑最亮(不抓开头黑场);时长改用 libmpv 探(修复"没等 file-loaded 就读 duration 会抄上一个片子时长"的 bug)。默认 `thumb=True`、进宫格视图。
- **启动闪退修复**:随包 Mesa EGL 遮蔽系统 Mali EGL 导致 `EGL not initialized`,launch.sh 加 `LD_PRELOAD` 系统图形栈;`LD_LIBRARY_PATH` 里随包目录须排 `/usr/lib` 前(否则旧库命中段错误);自举后 `os.execv` 重启一次规避同进程刚解压即 dlopen 失败的内核可见性问题。
- 新建 `check_video_miyoo.sh` / `make_release_video_miyoo.ps1` / `verify_video_miyoo_zip.py` 与 Readme,自检 `VERDICT: PASS`,出包 `MuMuVideo-MIYOO v0.1.1M.zip`。

---

## 说明
- 本日志由项目记忆笔记整理;具体每一项的实现细节、坑与验收证据见对应笔记的「会话记录」与小节正文。
- 更细的坑编号(如 H700 坑 27-52)与交叉引用规则见 [`Dev/tools/NOTES.md`](NOTES.md)。
