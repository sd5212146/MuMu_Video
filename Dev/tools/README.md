# MuMuVideo · 开发与发布工具说明

> 面向**维护者**的操作手册:工程结构、部署 / 自检 / 出包流程、`Dev/tools/` 脚本索引与全局约定。
> 跨会话的项目记忆与踩坑记录看 [`Dev/tools/NOTES.md`](NOTES.md)(索引)与 [`Dev/notes/`](../notes)(正文)。
> 版本更新历史看 [`Dev/tools/UPDATE.md`](UPDATE.md)(面向用户的更新日志在 `Dev/tools/Updata.txt`,随发布包一起打)。

---

## 1. 这是什么

MuMuVideo 是运行在掌机上的**离线视频播放器**。Linux 两台是纯 Python
(PIL + PySDL2),在进程内嵌入 libmpv 做软件渲染(不是 mpv 子进程 + IPC),
每帧把画面渲进 BGRA 缓冲再叠加自绘 UI,从而做出"视频 + 统一界面"的一体效果;
安卓版是 Kotlin + Compose 的**整屏自绘**移植,播放走 libVLC。

| 机型 | 目录 | SoC / 屏幕 | 解码 | 版本 | 接入 |
| --- | --- | --- | --- | --- | --- |
| ANBERNIC RG34XX-SP(H700) | `h700/` | H616 / 720×480(3:2) | 仅软解 | `0.3.3c` | SSH `root@192.168.0.119` |
| MIYOO Flip 355 | `miyoo/` | RK3566 / 640×480(4:3) | rkmpp 硬解 + 软解 | `0.3.3c` | ADB(序列号 `7ba545be793bd641`) |
| 安卓掌机 | `android/` | arm64 / 各分辨率 | libVLC(MediaCodec 硬解 / ffmpeg 软解) | `0.3.3a` | ADB + Gradle |
| Nintendo Switch | `switch/` | Switch 主机 / 1280×720 | FFmpeg + NVDEC 硬解 / CPU 软解 | `0.3.3a` | nxlink + 日志/调试 TCP 28500 |

MIYOO 版由 H700 版移植而来(H700 是母体);三端通常统一同一版本号
(0.3.1 起不再带 `M` / `A` 后缀;0.3.2 起同样统一)。例外:MIYOO 和安卓的
`0.3.2a` 都是小修后单独加的 a 后缀(H700 仍 `0.3.2`);`0.3.3a` 是三端换新版
LOGO 后一起带 a 后缀(因为 0.3.4 含数字 4 不能用);`0.3.3c` 是 H700 / MIYOO
的音量刻度与 MIYOO 0 档电流声修复(安卓仍 `0.3.3a`)。Switch 版是 libnx 纯 C 移植(版本 `0.3.3a`,细节看
[`Dev/notes/video-switch.md`](../notes/video-switch.md))。安卓线细节(构建链、libVLC 的坑、未验证项)看
[`Dev/notes/device-android.md`](../notes/device-android.md)。

## 2. 仓库结构

```
MuMuVideo-Open/
├── h700/            H700 版程序:main.py + core/ + ui/ + MuMuVideo.sh + logo.png
├── miyoo/           MIYOO 版程序:main.py + core/ + ui/ + launch.sh + config.json + icon.png + logo.png
│   ├── core/        config / deps(依赖自举) / i18n / logger / vlibrary(视频库) / vplayer(libmpv 封装)
│   └── ui/          app(主循环/页面机) / graphic(绘制) / input(手柄事件) / theme(配色)
├── android/         安卓版(Kotlin + Compose + libVLC):settings.gradle.kts + app/src/main/kotlin/…
│   ├── core/        Cfg / Storage(卷与权限) / Store(JSON 落盘) / VideoLibrary / Vlc(libVLC 封装) / Theme / I18n / Log
│   └── ui/          Skin(绘制原语) / Icons(矢量图标) / Metrics(虚拟像素) / Widgets(外壳)
│                    LibraryPage / PlayerPage / SettingsPage / GuidePage / Host(SurfaceView+触摸) / Pad(手柄)
├── switch/          Switch 版(C + libnx,产物 MuMuVideo.nro):source/ + Makefile + icon.jpg + data/logo.bin
├── docs/screenshots/ README 实机截图(switch-*.jpg)
├── Dev/             开发支撑目录(不随程序发布)
│   ├── tools/       开发工具脚本 + 本 README + NOTES 索引 + UPDATE 变更日志
│   ├── notes/       跨会话记忆体正文(video-*/device-*.md)
│   ├── deps/        随包依赖归档(sdl2.zip / pillow.tar.gz / libmpv*.tar.gz)
│   ├── release/     出包输出目录(一次 release 一个 zip,不留散文件)
│   ├── _scratch/    探针/实验脚本、参考截图、备份、本地日志(可再生中间物)
│   └── log/         临时导出的设备应用日志 dump
```

随包依赖(`Dev/deps/`):

| 文件 | 用途 | 说明 |
| --- | --- | --- |
| `sdl2.zip` | PySDL2 DLL | 设备缺 SDL2 时自举 |
| `pillow.tar.gz` | Pillow | 设备缺 PIL 时自举 |
| `libmpv.tar.gz` | H700 随包 libmpv 0.34.1 + libfontconfig 1.12.0 | 压缩后 ~1.11MB;系统版优先,加载失败才解压兜底 |
| `libmpv-miyoo.tar.gz` | MIYOO 软解依赖闭包(mpv 0.34.1) | ~82MB;解引用去重平铺(vfat 无软链) |
| `libmpv-rkmpp-miyoo.tar.gz` | MIYOO rkmpp 硬解包(mpv 0.35 + ffmpeg6) | ~40MB;比软解包还小,当前 MIYOO 默认用它 |

## 3. 环境要求

- **Windows 主机**:PowerShell 5.1。⚠ 本机 `python` 是 WindowsApps 占位程序(跑了没输出),一律用 `C:\python-3.13.3\python.exe` 或 `py -3`。
- **PowerShell 不支持 `&&`**,多条命令用 `;` 分隔。
- **H700 通道**:基于 Posh-SSH 的 `ssh/scp`;免密别名 `Host h700`(`IdentityFile ~/.ssh/h700_key`)。PowerShell 下 `ssh/scp` 必须带 `-o BatchMode=yes -i $key`,否则会卡在交互式密码提示。
- **MIYOO 通道**:`adb`,设备侧是 busybox(⚠ busybox `tar` 没编 gzip,解包只能用 Python `tarfile`)。
- **H700 IP 会变**(路由器 DHCP)。连不上先扫段确认再改脚本默认值。

> **路径约定**:三个机型的源码在仓库根(`h700/` `miyoo/` `android/`),开发支撑都在 `Dev/`。`Dev/tools/` 下的脚本按自身位置推导仓库根,日志/产物一律落在 `Dev/` 内(`Dev/_scratch/`、`Dev/release/`),可在任意目录调用;下文命令示例默认在仓库根执行。

## 4. 标准工作流(收尾三步)

任何一次改动的收尾固定三步,顺序不能省:

1. **本地静态校验** —— 语法 / 依赖 / 断言先在本地过一遍。
2. **部署 + 设备自检到 `VERDICT: PASS`** —— 跑对应机型的 `check_video*.sh`,必须看到 `VERDICT: PASS`。
3. **写回记忆体** —— 结论更新到 `Dev/notes/` 里对应那份文件(事实类直接改小节,过程类倒序追加到该文件的「会话记录」)。

### 4.1 部署到设备

| 机型 | 命令 |
| --- | --- |
| H700 | `powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video.ps1`(内部调 `deploy_video.sh` 解包,带版本号跳 4 校验) |
| MIYOO | `powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video_miyoo.ps1`(bundle 同尺寸则跳过重传) |

部署目标:
- H700 → `/mnt/mmc/Roms/APPS/mu_video/`,入口 `MuMuVideo.sh`,图标须同名推 `APPS/Imgs/MuMuVideo.png`。
- MIYOO → `/mnt/sdcard/App/MuMuVideo/`,入口 `launch.sh`。

### 4.2 设备自检

自检覆盖:模块导入 / libmpv 端到端取帧 / 离屏全页面渲染 / 逐屏英文审计 / 行为断言。目标一律 `VERDICT: PASS`。

| 机型 | 脚本 | 运行方式 |
| --- | --- | --- |
| H700 | `Dev/tools/check_video.sh` | `runsh.ps1 -Script Dev\tools\check_video.sh`(7 步) |
| MIYOO | `Dev/tools/check_video_miyoo.sh` | `adbsh.ps1 -Script Dev\tools\check_video_miyoo.sh`(7 步) |

> ⚠ 自检全程走 `MU_OFFSCREEN=1` + `import ui.app`,**绕过了 `main.py` 的真实启动路径与 SDL 窗口创建**。历史上多次真机 bug(开屏即退、随包 EGL 遮蔽 Mali 导致启动闪退)都是自检漏掉的。因此:**主循环体相关的改动必须让自检强制跑 `main.py`;涉及 SDL 上屏 / 声音 / 按键 / 背光 / 合盖 的最终验收只能上真机从启动器菜单点。**

### 4.3 出包

| 机型 | 命令 | 产物 |
| --- | --- | --- |
| H700 | `Dev\tools\make_release_video.ps1` | `Dev/release/MuMuVideo-H700 v<版本>.zip`(含 `Readme.txt` / `Updata.txt` / `Roms/...`) |
| MIYOO | `Dev\tools\make_release_video_miyoo.ps1` | `Dev/release/MuMuVideo-MIYOO v<版本>.zip`(含 `Readme.txt` / `Updata.txt` / `App/...`) |
| 安卓 | `Dev\tools\build_android.ps1 -Type release` → `Dev\tools\make_release_android.ps1` | `Dev/release/MuMuVideo-Android v<版本>.zip`(含 `MuMuVideo-Android v<版本>.apk` / `Readme.txt` / `Updata.txt`) |
| Switch | `Dev\tools\make_release_switch.ps1`(WSL 净编译 DEBUG_CMD=0) | `Dev/release/MuMuVideo-Switch v<版本>.zip`(含 `switch/MuMuVideo.nro` / `switch/MuMuVideo/Readme.txt` / `Readme.txt` / `Updata.txt` / `LICENSE`) |

发布包根目录固定带两份给用户的文本(源文件在 `Dev/tools/`,打包时首行版本号自动同步):`Readme.txt`(小白使用说明)、`Updata.txt`(更新日志);安卓包内的 APK 就叫 `MuMuVideo-Android v<版本>.apk`(0.3.3a 起,不再统一叫 `MuMuVideo.apk`)。`Dev/release/` 最终只留这四个 zip(Switch 包内文本来自 `readme-switch.txt` / `updata-switch.txt`)。

出包后跑校验脚本确认包体(`verify_video_zip.py` / `verify_video_miyoo_zip.py`,检查 CRC / 无反斜杠条目 / 无 pyc / LF 换行 / VERSION 对版 / 包内源码与本地逐文件 SHA1 一致 / 包体大小)。

> ⚠ zip 条目名必须用**正斜杠**。PS 5.1 的 `Compress-Archive` 写反斜杠,Linux/macOS 解出来会变成名为 `Roms\APPS\...` 的单个文件——脚本已用 .NET 打包规避,别改回 `Compress-Archive`。

## 5. 工具脚本索引(`Dev/tools/`)

### 5.1 远程通道

| 脚本 | 适用 | 用法 / 说明 |
| --- | --- | --- |
| `rc.ps1` | H700 | `-Cmd "远程命令"` 跑单条命令。**复杂命令别用**,嵌套双引号会被剥 |
| `runsh.ps1` | H700 | `-Script 本地.sh [-Timeout]` 上传到 /tmp → `sed 's/\r$//'` → bash 执行。**远程操作首选** |
| `put.ps1` / `get.ps1` | H700 | SCP 收发;`put` 的 Remote 是**目录** |
| `push_key.ps1` | H700 | 免密重装公钥 |
| `snap.ps1` / `snap.sh` | H700 | 从 `/dev/fb0` dd 真实屏幕截图 |
| `adbsh.ps1` | MIYOO | `-Script x.sh [-Timeout] [-Device]` push /tmp → `tr -d '\r'` → sh 执行 |

### 5.2 部署 / 自检 / 出包

| 脚本 | 机型 | 说明 |
| --- | --- | --- |
| `deploy_video.ps1` / `deploy_video.sh` | H700 | 打包推送 + 设备端解包(CRLF 修正 + 清 `__pycache__`) |
| `check_video.sh` | H700 | 设备端 7 步自检 |
| `make_release_video.ps1` | H700 | 出 `MuMuVideo-H700 v<版本>.zip`(含 `Readme.txt` / `Updata.txt`) |
| `deploy_video_miyoo.ps1` | MIYOO | 推 MIYOO(bundle 同尺寸跳过重传) |
| `check_video_miyoo.sh` | MIYOO | MIYOO 端 7 步自检 |
| `make_release_video_miyoo.ps1` | MIYOO | 出 `MuMuVideo-MIYOO v<版本>.zip`(含 `Readme.txt` / `Updata.txt`) |
| `build_android.ps1` | 安卓 | 跑 `gradlew assemble<Type>`,把 APK 拷进 `Dev\release\` 并校版本号 |
| `make_release_android.ps1` | 安卓 | 把 release APK + `Readme.txt` + `Updata.txt` 打成 `MuMuVideo-Android v<版本>.zip`(包内 APK 叫 `MuMuVideo-Android v<版本>.apk`) |
| `deploy_video_android.ps1` | 安卓 | `adb install -r -t -g` + 启动 Activity;`-Log` 顺手拉 logcat |
| `gen_android_tables.py` | 安卓 | 从 `h700/ui/theme.py`、`h700/core/i18n.py` 生成 `ThemeGen.kt` / `I18nGen.kt` |
| `make_android_icon.py` | 安卓 | 从 `h700/logo.png` 生成各密度 `mipmap-*/ic_launcher.png` |
| `read_build_err.py` | 安卓 | 把 gradle 日志里的 Kotlin 错误抽成短行(PowerShell 会折行切断错误) |

### 5.3 设备端辅助 / 杂项

| 脚本 | 说明 |
| --- | --- |
| `run_safe.sh` | `setsid bash run_safe.sh <秒>` —— 停前端→限时跑 app→无论如何恢复前端,防 SSH 掉线把机器留在黑屏 |
| `state.sh` | 设备快照:挂载、APPS、userdata、日志尾部、heartbeat、boot.log |
| `test_playback.sh` | 用真实播放器跑 启动→加载→进度→暂停→退出 |
| `check_video.sh` 之外的 `fix_settings.sh` / `patch_settings.sh` / `restore_ui.sh` / `finalize.sh` | 设备端 settings.json / UI 状态的修补与还原 |
| `make_logo.py` | 从高清源图生成三端 LOGO / 启动器预览图 / 安卓方图源(见 6 的 logo 约定) |
| `make_android_icon.py` | 从 logo 生成安卓各密度启动图标与自适应图标 |
| `get.ps1` / `put.ps1` / `rc.ps1` / `runsh.ps1` / `adbsh.ps1` | 见 5.1 |

## 6. 全局约定

- **版本号**:唯一来源是各平台 `core/config.py`(安卓为 `core/Cfg.kt`)的 `VERSION`;**任何一位不得出现数字 4**(用户要求),出包脚本会拦。H700 / MIYOO / 安卓三端统一同一版本号,0.3.1 起不再带 `M` / `A` 后缀。
- **发布**:`Dev\release\` 只交压缩包,一次 release 一个 zip:`MuMuVideo-H700 v<版本>.zip` / `MuMuVideo-MIYOO v<版本>.zip` / `MuMuVideo-Android v<版本>.zip`。每个 zip 根带 `Readme.txt`(小白使用说明)与 `Updata.txt`(更新日志),源文件在 `Dev/tools/`。
- **LOGO / 图标**:`Dev/tools/make_logo.py` 一键生成 —— 高清源图(自带 18% 圆角、四角透明)先补成满幅不透明方图 `Dev/tools/MUMUVIDEO.png`(安卓传统图标 / 自适应背景要满幅,留透明角会漏黑或被启动器垫白底板),再套 18% 圆角 mask 出 `h700/logo.png`、`miyoo/logo.png` 1024px RGBA 与启动器预览图 `Dev/tools/imgs/MuMuVideo.png` 512px(须与 `.sh` 同名)、`miyoo/icon.png` 72px。缩放一律 LANCZOS,**不要用 256 色调量**(红渐变量化后有色带);安卓各密度图标接着跑 `make_android_icon.py`。
- **启动器预览图必须比显示框大**:H700 的 `dmenu.bin` 把 `Imgs/*.png` 画成约 290×290 屏幕像素,源图小于这个尺寸就会被上采样、白色笔画边缘发糊(v0.3.3a 的 128px 踩过这个坑,同期 MuMuPlayer 的 1165px 因为缩小所以清晰)。所以预览图一律出 512px,别为了省体积再缩回 128。
- **改机型无关的公共逻辑时**,两台程序各自改、各自跑自检(它们已是独立代码副本,不共享文件)。
- **事实来源优先级**:当前代码 / 配置 > 记忆笔记。笔记里可能有过时结论,动手前对着代码核一遍。

## 7. 已知限制 / 待办

- **H700 无用户态硬解**:能读 `/dev/cedar_dev` 但无 libvdecoder/libcedarapi,只能软解;"解码方式"设置里 hw 映射为 auto(等同软解)。
- **弱 CPU 上的 1080p/4K**:软解吃力,已用 `framedrop=vo` + 加大音频缓冲 + `skiploopfilter` 缓解爆音与不同步,但高分辨率帧率提升需真片实测。
- **只能上真机验收的点**:SDL 画面是否真上屏、声音、按键手感、合盖/背光、4K 硬解帧率。
- 待办方向:静态文字层缓存(进一步降帧时间)、字幕样式面板、章节跳转、进度条拖拽、A-B 循环。
