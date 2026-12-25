<a name="chinese"></a>

# MuMuVideo

面向复古掌机 / 嵌入式 Linux、Android 与 Nintendo Switch 的本地视频播放器，掌机版（H700 / MIYOO）**0.3.3c**，安卓版与 Switch 版 **0.3.3a**。

> ### ⚠️ Nintendo Switch 版文件名必须用 拼音 / 英文
> 部分 Switch 的 exFAT 读取层读不了中文 / 日文 / emoji 文件名，这类视频在机器上会直接“看不见”。
> 请把**视频文件名和所在文件夹名**在电脑上改成**纯英文或拼音**（例：`shilizhe.mp4`、`ACG/juren-01.mp4`，空格用 `-` 或 `_`）。
> Switch 版视频直接以文件名显示标题，改成拼音后标题也显示为拼音，属正常现象。

## 📥 下载（最新版：H700 / MIYOO v0.3.3c，安卓 / Switch v0.3.3a）

👉 **Releases 页面** —— 点进去在页面底部 **Assets** 里下载对应机型的压缩包：H700 / MIYOO 看 [v0.3.3c](https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.3c)，安卓与 Switch 看 [v0.3.3a](https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.3a)

| 你的设备 | 点击下载 | 大小 |
| --- | --- | --- |
| 安卓掌机 / 手机（能自己装 APK 的） | [MuMuVideo-Android v0.3.3a.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3a/MuMuVideo-Android.v0.3.3a.zip) | 27 MB |
| ANBERNIC RG34XX / 34XXSP（即 H700，720×480） | [MuMuVideo-H700 v0.3.3c.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3c/MuMuVideo-H700.v0.3.3c.zip) | 3 MB |
| MIYOO Flip 355（翻盖，640×480） | [MuMuVideo-MIYOO v0.3.3c.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3c/MuMuVideo-MIYOO.v0.3.3c.zip) | 39 MB |
| Nintendo Switch（已破机 / hbmenu，1280×720） | [MuMuVideo-Switch v0.3.3a.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3a/MuMuVideo-Switch.v0.3.3a.zip) | 10 MB |

不确定自己是哪台？能装 APK 的就是安卓；开机后屏幕 720×480、机身是 ANBERNIC 的就是 H700；640×480 的翻盖机就是 MIYOO；能打开 hbmenu 自制程序列表的就是 Switch（已破机）。

### 三分钟装好（照这个顺序做就行）

**安卓**

1. 下载并解压 `MuMuVideo-Android v0.3.3a.zip`，得到 `MuMuVideo-Android v0.3.3a.apk`
2. 把 apk 传到设备上（TF 卡、数据线、浏览器下载都行），点开安装；提示“未知来源 / 外部来源应用”时允许本次安装
3. 首次打开会请求“所有文件访问权限”，点允许（不给就扫不到视频）
4. 把视频放进设备存储的 `Video` 或 `Movies` 文件夹，打开软件就能看到

**H700（ANBERNIC RG34XX 系列）**

1. 关机取出 TF 卡，用读卡器插到电脑
2. 解压 `MuMuVideo-H700 v0.3.3c.zip` 到卡上的 `Roms/APPS/` 目录（解压后得到 `mu_video/` 程序目录与同名启动入口）
3. 卡插回机器开机，在启动器的应用列表里就能看到 MuMuVideo
4. 视频放在卡上的 `Video` 或 `Movies` 目录

**MIYOO Flip 355**

1. 解压 `MuMuVideo-MIYOO v0.3.3c.zip` 到 TF 卡的 `App/` 目录（得到 `App/MuMuVideo/`）
2. 按机器现有的“添加应用”方式指向里面的 `launch.sh` 启动
3. 视频放在卡上的 `video` / `Video` 目录

**Nintendo Switch（已破机 / hbmenu）**

1. SD 卡插电脑，把 `MuMuVideo-Switch v0.3.3a.zip` 里的 `switch` 文件夹整个复制到卡根目录（得到 `switch\MuMuVideo.nro` 与 `switch\MuMuVideo\`）
2. 卡插回 Switch，打开「相册」进入 hbmenu（或按住 R 键进入任意游戏再点右上角进 hbmenu，内存更足），找到 MuMuVideo 按 **A** 启动
3. 视频放到卡上的 `video` 文件夹（也扫 `videos` / `movies` / `switch\MuMuVideo\videos`，或在 `roots.txt` 里补路径）——**⚠ 视频文件名和文件夹名请用拼音 / 英文**（见上方提示）
4. 支持手柄 + 触摸屏；删掉 `switch\MuMuVideo.nro` 就是卸载（想连设置 / 记录一起清，再删 `switch\MuMuVideo\`），不影响系统和游戏

> 观看进度、收藏和设置都保存在设备上，覆盖或卸载程序不会丢。
> 每个压缩包里都有 `Readme.txt`（按键表与常见问题）和 `Updata.txt`（完整更新日志）。
> 下载慢或失败：GitHub 在国内可能需要代理（挂上 VPN 再试，或到 [Releases 页面](https://github.com/sd5212146/MuMu_Video/releases) 重新点一次）。

## 🆕 Nintendo Switch 版（v0.3.3a 首发）

- **libnx 纯 C**（devkitPro + FFmpeg + FreeType）：启动页、视频库（收藏 / 最近 / 全部 / 目录分组，宫格与列表视图、缩略图与时长进度）、小窗播放页（左画面 + 下方信息 + 右侧播放列表）、全屏播放（底部细进度条 + 控件层）、设置 6 分组、字幕 / 音轨 / 确认 / 关于 / 使用说明弹层，界面与操作 1:1 对照 H700 版。
- **解码**：FFmpeg 解复用 + **NVDEC 硬件解码**（失败自动回退 CPU 软解）；设置里可选 自动 / 硬解 / 软解，切换立即重开当前视频生效；5 种画面比例（保持原比例 / 铺满裁边 / 拉伸填满 / 16:9 / 4:3）、默认倍速 0.5x～2x。
- **播放**：暂停 / 继续、快退快进 10 秒（长按加速）、断点续播、播完自动下一集、音轨切换。
- **字幕**：内嵌文本字幕（ASS / SSA / SRT / mov_text 等）+ 同名外挂字幕自动加载（支持 subs 等子目录）；字幕大小 / 延迟 / 编码均生效（PGS / DVD 图片字幕暂不支持）。
- **触摸屏 + 手柄**：底部导航、卡片 / 宫格点按、右侧播放列表拖动滚动、全屏单击显隐控件 / 双击暂停继续、点按钮与进度条跳转；完整按键见下方「Switch 按键与触屏」。
- **中英双语**、8 套主题（默认粉白）、整页 UI 缓存（小窗播放流畅、切到设置页不卡）。
- ⚠ **文件名要求**：视频文件名与文件夹名请用拼音 / 英文（部分 Switch 的 exFAT 读取层读不了中文 / 日文 / emoji 文件名）。

## 🆕 v0.3.3c 更新了什么（H700 / MIYOO）

- 音量上限不再显示奇怪的 130：设置里是 0%～100%，按音量键的提示也改成百分比（实际最大声不变）
- 旧设置自动兼容，100 以内的音量数字保持不变
- MIYOO：修复插耳机按到 0 档时的持续电流声（外放不受影响）

（安卓版本次无改动，仍为 v0.3.3a）

## 🆕 v0.3.3a 更新了什么

- 三端换用新版高清 LOGO（红渐变圆角底 + 白色 MuMu 播放标），启动页 / 关于页 / 桌面图标同步
- H700 与 MIYOO 的启动器预览图一并更新
- 安卓压缩包内的 APK 改名为 `MuMuVideo-Android v0.3.3a.apk`
- 安卓应用显示名改为 MuMu Video（中间加空格）
- 安卓修了同一 APK 在不同启动器上图标大小不一致，并新增「设置 - 界面设置 - 桌面图标」三选一（大图形 / 小图形 / 整图）
- 安卓关于页顶部改成真 LOGO
- 三端版本号统一为 0.3.3a

## 🆕 v0.3.3 更新了什么

- 全新图标与圆角 LOGO（三端同步），三端版本号统一为 0.3.3
- 缩略图生成明显变快：后台 2 路并发 + 预取下一页 + 改用关键帧取帧
- 视频库顶部会显示「获取缩略图 X/Y」进度，生成完自动消失
- 修复一批问题：H700 实机缩略图整批生成失败、缩略图生成完仍显示无图、视频库翻页返回后白屏、安卓高分屏全屏右边缘红线
- 完整日志见 [`Updata.txt`](Dev/tools/Updata.txt) 或 [Releases 列表](https://github.com/sd5212146/MuMu_Video/releases)

---

同一个 UI 思路（视频库 → 小窗预览 → 全屏播放 → 设置）在四类设备上各写一份实现（H700 / MIYOO / Android / Switch），
针对各自的解码能力分别适配，而不是套一个跨平台框架。

| | H700 | MIYOO Flip 355 | Android | Nintendo Switch |
| --- | --- | --- | --- | --- |
| 目录 | [`h700/`](h700) | [`miyoo/`](miyoo) | [`android/`](android) | [`switch/`](switch) |
| 设备 | ANBERNIC RG34xx（720×480） | MIYOO Flip 355（640×480） | 安卓掌机 / 手机（arm64） | Nintendo Switch（1280×720） |
| 语言 | Python 3 | Python 3 | Kotlin + Jetpack Compose | C（libnx） |
| 界面 | PySDL2 + Pillow | PySDL2 + Pillow | Compose | 自绘 framebuffer + FreeType |
| 解码 | libmpv（软解） + Allwinner cedar / TPlayer（硬解） | libmpv + rkmpp（硬解） | libVLC 3.7.8 | FFmpeg + NVDEC 硬解（CPU 软解回退） |
| 接入调试 | SSH（`ssh/scp`） | ADB | ADB | nxlink（日志 / 调试 TCP 28500） |
| 部署脚本 | `Dev/tools/deploy_video.ps1` | `Dev/tools/deploy_video_miyoo.ps1` | `Dev/tools/build_android.ps1` | `Dev/tools/build_switch.sh` / `switch_push.sh` |

<p align="center"><b>中文</b> | <a href="#english">English</a></p>

---

## 功能

- **视频库**：自动扫描 `Video` / `Movies` 等目录，缩略图、分页、收藏、多级目录浏览
- **播放**：小窗预览与全屏两种模式；进度条、屏幕比例可调、底部进度条可隐藏
- **续播与连播**：记住上次看到的位置；同目录播完自动放下一集（L2/R2 手动切集）
- **字幕与音轨**：内嵌字幕 + 同名外挂字幕（srt / ass / ssa / sub 等），多音轨切换
- **解码方式可切**：设置 → 播放设置 → 自动 / 硬解 / 软解（切换后退出重进生效）
- **界面**：多种主题、中文 / 英文、手柄全按键操作
- **格式**：mp4 / mkv / avi / ts / m2ts / wmv / rmvb / flv / webm 等常见容器

## 手柄按键（H700 / MIYOO）

| 按键 | 作用 |
| --- | --- |
| L1 / R1 | 切换页面：视频库 / 播放 / 设置 |
| A / START | 进入目录或播放、进全屏 |
| ← → | 全屏快退 / 快进（长按加速） |
| ↑ ↓ | 屏幕亮度调节 |
| Y | 显示 / 收起控件（不暂停） |
| A / Y | 播放 / 暂停 |
| L2 / R2 | 上一集 / 下一集（默认需连按两次防误触） |
| SELECT / MENU | 字幕开关 / 切换音轨 |
| X | 收藏 / 取消收藏 |
| 长按 MENU | 退出程序 |

Android 端支持手势：单击显示控件、双击暂停/播放、左右滑动进度、上下滑动亮度与音量。

### Switch 按键与触屏（Nintendo Switch）

| 按键 / 操作 | 作用 |
| --- | --- |
| 触摸屏 | 底部页面标签、视频库卡片 / 宫格点按、小窗右侧播放列表拖动滚动、设置三层点选与列表拖动；全屏单击显 / 隐控件、**双击暂停 / 继续**、点按钮与进度条跳转 |
| L / R | 切换页面：视频库 / 播放 / 设置 |
| A / B | 确定 / 进入 / 播放；返回（视频库首页按两次 B 退出程序） |
| Y | 视频库目录页切 宫格 / 列表；小窗播放页播放 / 暂停；全屏显示 / 收起控件（不暂停） |
| X | 收藏 / 取消收藏 |
| ZL / ZR | 上一集 / 下一集（默认双击确认） |
| - | 小窗 → 全屏 / 全屏 ↔ 小窗 |
| L3 / + | 字幕开 / 关 / 换轨、切换音轨（右摇杆按下同效） |
| 全屏播放 ← → | 快退 / 快进 10 秒（长按加速） |
| 全屏暂停 方向键 | 在进度条与底部按钮间选择，A 执行，Y 继续播放 |
| 长按 ZL+ZR | 退出程序（回 hbmenu） |
| 机身音量键 | 音量（系统音量，应用内不单独设音量） |

> ⚠ Switch 版的文件名要求：视频文件名与所在文件夹名请用**拼音 / 英文**（部分 Switch 的 exFAT 读取层读不了中文 / 日文 / emoji 文件名）。

## 目录结构

```
h700/               H700 版程序
  core/             配置、i18n、日志、视频库、播放（libmpv / TPlayer 硬解）、依赖自举
  ui/               主循环、绘制、输入、主题
  native/           alsa_pass —— 声卡挂载/pass-through 用的小型 C 组件
  MuMuVideo.sh      启动器入口
miyoo/              MIYOO Flip 355 版程序（结构同上，解码走 libmpv + rkmpp）
android/            Android 版 Gradle 工程（Kotlin / Compose / libVLC）
switch/             Switch 版程序（C + libnx，产物 MuMuVideo.nro）
  source/           UI / 视频库 / 播放器（FFmpeg + NVDEC）/ 字幕 / 主题 / i18n / 音频 / 日志与调试
  Makefile          devkitPro + libnx 构建脚本；icon.jpg 为 hbmenu 图标
docs/screenshots/   README 实机截图
Dev/
  notes/            开发与排查笔记（设备事实、硬解路线、踩坑记录）
  tools/            部署、自检、出包脚本与各端使用说明
```

## 运行

### H700 / MIYOO（Python 版）

程序不依赖系统 Python 包，随包自带 `sdl2.zip`、`pillow.tar.gz`、`libmpv.tar.gz`，
首次启动在 `core/deps.py` 里自检并离线自举，**不需要联网**。

- H700：解压到 TF 卡 `Roms/APPS/mu_video/`，用 `MuMuVideo.sh` 启动
- MIYOO：解压后用 `launch.sh` 启动
- 设置与观看记录存在设备 `/userdata/mu_video/`，删除程序不会丢

播放黑屏或有声无画时，先到 **设置 → 播放设置 → 解码方式** 改成「软解」，退出重进一次。

### Android

```
cd android
./gradlew :app:assembleRelease        # 或 Windows 下 Dev/tools/build_android.ps1 -Type release
```

需要 JDK 17、Android SDK（`compileSdk 36` / `minSdk 24` / `targetSdk 34`），
默认只打 `arm64-v8a`。

### Nintendo Switch（libnx 纯 C）

在 WSL 里安装 devkitPro（devkitA64 + switch-dev + libnx）及 portlibs（switch-ffmpeg / libcurl / mbedtls / freetype / harfbuzz / libpng / libjpeg-turbo / libass / dav1d / mpg123 等）：

```
bash Dev/tools/build_switch.sh          # 增量编译，产物 switch/MuMuVideo.nro
bash Dev/tools/build_switch.sh clean    # 干净重编
```

打包：`Dev/tools/make_release_switch.ps1`（WSL 里以 `DEBUG_CMD=0` 净编译后压 zip，打包完自动恢复可调试版）。
真机推送：Switch 进 hbmenu 按 **Y** → `Dev/tools/switch_push.sh`（nxlink）；运行日志 / 调试命令走 TCP 28500（`switch_log.sh` / `switch_cmd.sh`）。

## 开发笔记

`Dev/notes/` 下是按「程序 × 机型」拆分的排障记录，`Dev/tools/NOTES.md` 是索引：

- `video-h700.md` —— H700 硬解（TPlayer / cedar）路线、性能实测、坑位记录
- `video-miyoo.md` —— MIYOO 移植与 libmpv 卡点
- `video-switch.md` —— Switch 移植（构建 / 推送 / 按键映射 / 模块结构 / 触摸手势 / 性能优化记录）
- `device-h700.md` / `device-miyoo.md` —— 设备本身（接入方式、路径、背光、盒盖）

`Dev/deps/`、`Dev/release/`、`Dev/_scratch/`、各端 `build/` 属于本地产物，不入库。

## 许可

Copyright © 2026 MuMu SD

本仓库的原创代码以 **GNU General Public License v2.0 or later** 授权，全文见 [`LICENSE`](LICENSE)。
选择 GPL-2.0+ 是因为本项目链接的解码库（libmpv、libVLC）本身即为 GPL-2.0+。

随包/依赖的第三方组件保留各自原许可：

| 组件 | 许可 |
| --- | --- |
| libmpv / mpv | GPL-2.0+ |
| libVLC / VLC | GPL-2.0+ |
| SDL2 | zlib |
| PySDL2 | Public Domain |
| Pillow | MIT (HP) |
| Allwinner TPlayer 相关 | 厂商专有，仅调用设备上的系统库，本仓库不含其二进制 |
| FFmpeg / libav*（Switch 版） | LGPL / GPL（依构建选项） |
| libnx / devkitPro（Switch 版） | ISC / 各自许可 |
| FreeType / libjpeg-turbo / libpng（Switch 版） | FTL / BSD / libpng |

## 截图 · Screenshots

### Nintendo Switch 版（v0.3.3a 新增）

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/switch-library.jpg" alt="Switch 视频库" width="400"></td>
    <td align="center"><img src="docs/screenshots/switch-player.jpg" alt="Switch 小窗播放页" width="400"></td>
  </tr>
  <tr>
    <td align="center">视频库：收藏 / 最近 / 全部 / 目录分组</td>
    <td align="center">小窗播放页：画面 + 信息 + 右侧播放列表</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/switch-fullscreen.jpg" alt="Switch 全屏播放与字幕" width="400"></td>
    <td align="center"><img src="docs/screenshots/switch-settings.jpg" alt="Switch 设置页" width="400"></td>
  </tr>
  <tr>
    <td align="center">全屏播放 + 字幕</td>
    <td align="center">设置：分组首页（6 组）</td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/switch-hbmenu.jpg" alt="hbmenu 里的 MuMuPlayer / MuMuTV / MuMuVideo" width="540"><br>
  <sub>hbmenu 里的 MuMu 系列：MuMuPlayer / MuMuTV / MuMuVideo（Switch 三件套）</sub>
</p>

### H700 / MIYOO / Android 版

<p align="center">
  <img width="420" alt="掌机截图 1" src="https://github.com/user-attachments/assets/1d1930aa-5907-421f-ac2a-e47590e005e4" />
  <img width="420" alt="掌机截图 2" src="https://github.com/user-attachments/assets/11c375f4-8b09-4982-b5d3-1e532bfd6c72" />
  <br>
  <img width="320" alt="安卓 / 掌机截图 3" src="https://github.com/user-attachments/assets/4fd7d109-3aef-4eea-b82a-80102e77bb4c" />
  <img width="320" alt="安卓 / 掌机截图 4" src="https://github.com/user-attachments/assets/122d49ad-7a8a-407c-8ffd-7133572f5465" />
  <img width="280" alt="安卓 / 掌机截图 5" src="https://github.com/user-attachments/assets/84ff2fb9-982a-4ab5-8637-84ab5f467f3a" />
</p>

---

<a name="english"></a>

# 🇬🇧 English

<p align="center"><a href="#chinese">中文</a> | <b>English</b></p>

A local video player for retro handhelds / embedded Linux, Android and the Nintendo Switch — handheld builds (H700 / MIYOO) **0.3.3c**, Android & Switch **0.3.3a**.

> ### ⚠️ Nintendo Switch build: file names must be pinyin / English
> Some Switch consoles have an exFAT layer that cannot read Chinese / Japanese / emoji file names — such videos simply stay invisible on the device.
> Rename both the **video files and their folders** on your PC to **plain English or pinyin** (e.g. `shilizhe.mp4`, `ACG/juren-01.mp4`; use `-` or `_` instead of spaces).
> The Switch build shows the file name as the title, so titles will appear in pinyin too — that is expected.

## 📥 Download (latest: H700 / MIYOO v0.3.3c, Android / Switch v0.3.3a)

👉 **Releases page** — grab the archive for your device under **Assets** at the bottom: [v0.3.3c](https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.3c) for H700 / MIYOO, [v0.3.3a](https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.3a) for Android & Switch.

| Your device | Download | Size |
| --- | --- | --- |
| Android handheld / phone (anything that installs APKs) | [MuMuVideo-Android v0.3.3a.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3a/MuMuVideo-Android.v0.3.3a.zip) | 27 MB |
| ANBERNIC RG34XX / 34XXSP (a.k.a. H700, 720×480) | [MuMuVideo-H700 v0.3.3c.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3c/MuMuVideo-H700.v0.3.3c.zip) | 3 MB |
| MIYOO Flip 355 (clamshell, 640×480) | [MuMuVideo-MIYOO v0.3.3c.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3c/MuMuVideo-MIYOO.v0.3.3c.zip) | 39 MB |
| Nintendo Switch (custom firmware / hbmenu, 1280×720) | [MuMuVideo-Switch v0.3.3a.zip](https://github.com/sd5212146/MuMu_Video/releases/download/v0.3.3a/MuMuVideo-Switch.v0.3.3a.zip) | 10 MB |

### Install in three minutes

- **Android**: unzip the archive, copy `MuMuVideo-Android v0.3.3a.apk` to the device and install it (allow "unknown sources" when prompted), grant all-files access on first launch, then put videos into `Video` / `Movies`.
- **H700**: unzip into `Roms/APPS/` on the TF card (you get `mu_video/` plus its launcher entry), put videos into `Video` / `Movies`.
- **MIYOO Flip 355**: unzip into `App/` on the TF card (you get `App/MuMuVideo/`), launch via `launch.sh`, put videos into `video` / `Video`.
- **Nintendo Switch**: copy the `switch` folder from `MuMuVideo-Switch v0.3.3a.zip` to the SD card root (you get `switch\MuMuVideo.nro` + `switch\MuMuVideo\`), open hbmenu via the Album applet (or hold R into a game then hbmenu for more RAM) and start MuMuVideo with **A**. Put videos into `video` on the card — **⚠ file and folder names must be pinyin / English** (see the notice above). Deleting `switch\MuMuVideo.nro` uninstalls it.

> Watch history, favorites and settings live on the device — replacing or removing the app does not lose them.
> Every archive contains `Readme.txt` (buttons and FAQ) and `Updata.txt` (full changelog).

### What's new: Nintendo Switch edition (first release, v0.3.3a)

- **libnx pure C** (devkitPro + FFmpeg + FreeType): splash, library (favorites / recent / all / folder groups, grid & list views, thumbnails and durations), mini-player page (video + info + queue), fullscreen playback (thin bottom progress bar + control layer), 6-group settings, subtitle / audio / confirm / about / guide panels — a 1:1 port of the H700 UI.
- **Decoding**: FFmpeg demux + **NVDEC hardware decoding** (falls back to CPU software decoding); Auto / Hardware / Software selectable, applied by reopening the current video; 5 aspect modes, default speed 0.5x–2x.
- **Playback**: play / pause, ±10 s seek (hold to accelerate), resume position, auto-play next, audio track switching.
- **Subtitles**: embedded text tracks (ASS / SSA / SRT / mov_text …) + same-name sidecar subtitles (incl. `subs` folders); size / delay / charset settings all work (PGS bitmap subtitles are not supported).
- **Touch + gamepad**: bottom tabs, card / grid taps, queue drag-scroll, fullscreen single-tap show/hide controls, double-tap pause/resume, button and seek-bar taps; key map below.
- **Bilingual Chinese / English**, 8 themes, cached UI layer (smooth mini playback, no stutter when browsing settings).
- ⚠ **File names**: use pinyin / English for video files and folders (the Switch exFAT layer cannot read Chinese / Japanese / emoji names).

### What's new in v0.3.3c (H700 / MIYOO)

- The volume cap is no longer a weird 130: Settings shows 0%–100%, and the volume-key toast shows a percentage too (maximum loudness is unchanged)
- Existing settings migrate automatically; volume values up to 100 stay as they are
- MIYOO: fixes the continuous hiss when headphones are plugged in and volume is at 0 (speakers unaffected)

(Android is unchanged and stays on v0.3.3a)

### What's new in v0.3.3a

- New high-resolution logo on all three platforms (red gradient rounded tile + white MuMu play mark), splash / about / launcher icons all in sync
- H700 and MIYOO launcher preview images refreshed
- The APK inside the Android archive is now named `MuMuVideo-Android v0.3.3a.apk`
- The Android app is now labelled "MuMu Video" (with a space)
- Android: fixed the launcher icon rendering differently on different launchers, and added a Settings - UI - Home Icon choice (large mark / small mark / full logo)
- Android: the About page now shows the real logo at the top
- Version unified to 0.3.3a across all three platforms

### What's new in v0.3.3

- New app icon and rounded-corner logo on all three platforms, versions unified to 0.3.3
- Much faster thumbnail generation (2 concurrent workers, next-page prefetch, keyframe seeking) with a "Loading thumbnails X/Y" progress line in the library
- Fixes: batch thumbnail failure on the real H700, thumbnails not appearing after generation, white screen after paging back in the library, red line on the right edge when fullscreen on high-DPI Android
- Full changelog: [`Updata.txt`](Dev/tools/Updata.txt) or the [Releases list](https://github.com/sd5212146/MuMu_Video/releases)

The same UI idea (video library → preview window → fullscreen playback → settings) is implemented separately on four kinds of devices (H700 / MIYOO / Android / Switch), adapted to each platform's decoding capabilities rather than wrapped in a cross-platform framework.

| | H700 | MIYOO Flip 355 | Android | Nintendo Switch |
| --- | --- | --- | --- | --- |
| Directory | [`h700/`](h700) | [`miyoo/`](miyoo) | [`android/`](android) | [`switch/`](switch) |
| Device | ANBERNIC RG34xx (720×480) | MIYOO Flip 355 (640×480) | Android handhelds / phones (arm64) | Nintendo Switch (1280×720) |
| Language | Python 3 | Python 3 | Kotlin + Jetpack Compose | C (libnx) |
| UI | PySDL2 + Pillow | PySDL2 + Pillow | Compose | custom framebuffer + FreeType |
| Decoding | libmpv (software) + Allwinner cedar / TPlayer (hardware) | libmpv + rkmpp (hardware) | libVLC 3.7.8 | FFmpeg + NVDEC hardware (CPU software fallback) |
| Debug access | SSH (`ssh/scp`) | ADB | ADB | nxlink (log / debug TCP 28500) |
| Deploy script | `Dev/tools/deploy_video.ps1` | `Dev/tools/deploy_video_miyoo.ps1` | `Dev/tools/build_android.ps1` | `Dev/tools/build_switch.sh` / `switch_push.sh` |

## Features

- **Video library**: auto-scans `Video` / `Movies` and similar folders, thumbnails, paging, favorites, multi-level folder browsing
- **Playback**: preview-window and fullscreen modes; progress bar, adjustable aspect ratio, hideable bottom progress bar
- **Resume & next-up**: remembers where you left off; auto-plays the next episode after the folder's current one ends (L2/R2 switch episodes manually)
- **Subtitles & audio tracks**: embedded subtitles + sidecar subtitle files with the same name (srt / ass / ssa / sub …), multiple audio tracks
- **Switchable decoding**: Settings → Playback settings → Auto / Hardware / Software (takes effect after restarting the app)
- **UI**: multiple themes, Chinese / English, fully playable with the gamepad
- **Formats**: common containers such as mp4 / mkv / avi / ts / m2ts / wmv / rmvb / flv / webm

## Gamepad Controls (H700 / MIYOO)

| Button | Action |
| --- | --- |
| L1 / R1 | Switch page: Library / Player / Settings |
| A / START | Enter a folder or play, enter fullscreen |
| ← → | Fullscreen rewind / fast-forward (hold to accelerate) |
| ↑ ↓ | Screen brightness |
| Y | Show / hide controls (without pausing) |
| A / Y | Play / pause |
| L2 / R2 | Previous / next episode (double-press by default to prevent mistaps) |
| SELECT / MENU | Toggle subtitles / switch audio track |
| X | Favorite / unfavorite |
| Long-press MENU | Quit |

The Android build supports gestures: single tap to show controls, double tap to play/pause, horizontal swipe to seek, vertical swipe for brightness and volume.

### Switch controls & touch (Nintendo Switch)

| Button / gesture | Action |
| --- | --- |
| Touch screen | Bottom tabs, library cards / grid taps, queue drag-scroll in the mini player, settings taps & drag-scroll; in fullscreen: single tap show/hide controls, **double tap pause/resume**, tap buttons and seek bar |
| L / R | Switch page: Library / Player / Settings |
| A / B | Confirm / open / play; back (press B twice in library root to quit) |
| Y | Library folder: grid / list; mini player: play / pause; fullscreen: show / hide controls (no pause) |
| X | Favorite / unfavorite |
| ZL / ZR | Previous / next episode (double-press by default) |
| - | Mini → fullscreen / fullscreen ↔ mini |
| L3 / + | Subtitles on/off/cycle, switch audio track (right-stick click works too) |
| Fullscreen ← → | Seek ±10 s (hold to accelerate) |
| Fullscreen paused arrows | Move between the seek bar and the button row, A runs, Y resumes |
| Hold ZL+ZR | Quit to hbmenu |
| System volume keys | Volume (mixer level is fixed; no in-app volume) |

> ⚠ Switch file-name rule: keep video files and folders in **pinyin / English** (some Switch exFAT layers cannot read Chinese / Japanese / emoji names).

## Directory Structure

```
h700/               H700 app
  core/             config, i18n, logging, video library, playback (libmpv / TPlayer hardware decoding), dependency bootstrap
  ui/               main loop, drawing, input, themes
  native/           alsa_pass — small C component for sound-card mount / pass-through
  MuMuVideo.sh      launcher entry
miyoo/              MIYOO Flip 355 app (same layout; decoding via libmpv + rkmpp)
android/            Android Gradle project (Kotlin / Compose / libVLC)
switch/             Switch build (C + libnx, produces MuMuVideo.nro)
  source/           UI / library / player (FFmpeg + NVDEC) / subtitles / themes / i18n / audio / log & debug
  Makefile          devkitPro + libnx build; icon.jpg is the hbmenu icon
docs/screenshots/   README screenshots
Dev/
  notes/            development & troubleshooting notes (device facts, hardware-decoding routes, pitfalls)
  tools/            deploy, self-check, packaging scripts and usage docs per platform
```

## Running

### H700 / MIYOO (Python builds)

The app does not depend on system Python packages — it bundles `sdl2.zip`, `pillow.tar.gz` and `libmpv.tar.gz`, checks them in `core/deps.py` on first launch and bootstraps offline; **no network required**.

- H700: unzip to `Roms/APPS/mu_video/` on the TF card and start via `MuMuVideo.sh`
- MIYOO: unzip and start via `launch.sh`
- Settings and watch history are stored on the device in `/userdata/mu_video/`, so removing the app does not lose them

If playback shows a black screen or audio without video, first switch **Settings → Playback settings → Decoding** to “Software”, then quit and relaunch.

### Android

```
cd android
./gradlew :app:assembleRelease        # or on Windows: Dev/tools/build_android.ps1 -Type release
```

Requires JDK 17 and the Android SDK (`compileSdk 36` / `minSdk 24` / `targetSdk 34`); only `arm64-v8a` is built by default.

### Nintendo Switch (libnx pure C)

Install devkitPro (devkitA64 + switch-dev + libnx) and portlibs (switch-ffmpeg / libcurl / mbedtls / freetype / harfbuzz / libpng / libjpeg-turbo / libass / dav1d / mpg123 …) inside WSL, then:

```
bash Dev/tools/build_switch.sh          # incremental build -> switch/MuMuVideo.nro
bash Dev/tools/build_switch.sh clean    # clean rebuild
```

Packaging: `Dev/tools/make_release_switch.ps1` (clean release build with `DEBUG_CMD=0`, zips the SD layout, then restores the debug build).
Device push: press **Y** in hbmenu → `Dev/tools/switch_push.sh` (nxlink); logs / debug commands on TCP 28500 (`switch_log.sh` / `switch_cmd.sh`).

## Development Notes

`Dev/notes/` holds troubleshooting records split by “app × device”; `Dev/tools/NOTES.md` is the index:

- `video-h700.md` — H700 hardware-decoding route (TPlayer / cedar), performance measurements, pitfalls
- `video-miyoo.md` — MIYOO port and libmpv blockers
- `video-switch.md` — Switch port (build / push / key map / modules / touch gestures / performance notes)
- `device-h700.md` / `device-miyoo.md` — the devices themselves (access, paths, backlight, lid)

`Dev/deps/`, `Dev/release/`, `Dev/_scratch/` and each platform's `build/` are local artifacts and are not tracked.

## License

Copyright © 2026 MuMu SD

The original code in this repository is licensed under the **GNU General Public License v2.0 or later** — full text in [`LICENSE`](LICENSE).
GPL-2.0+ was chosen because the decoding libraries this project links against (libmpv, libVLC) are themselves GPL-2.0+.

Bundled / depended-upon third-party components keep their own licenses:

| Component | License |
| --- | --- |
| libmpv / mpv | GPL-2.0+ |
| libVLC / VLC | GPL-2.0+ |
| SDL2 | zlib |
| PySDL2 | Public Domain |
| Pillow | MIT (HP) |
| Allwinner TPlayer related | Vendor proprietary — only calls the system library on the device; no binaries are included in this repository |
| FFmpeg / libav* (Switch build) | LGPL / GPL (depending on build options) |
| libnx / devkitPro (Switch build) | ISC / respective licenses |
| FreeType / libjpeg-turbo / libpng (Switch build) | FTL / BSD / libpng |

## Screenshots

### Nintendo Switch (new in v0.3.3a)

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/switch-library.jpg" alt="Switch library" width="400"></td>
    <td align="center"><img src="docs/screenshots/switch-player.jpg" alt="Switch mini player" width="400"></td>
  </tr>
  <tr>
    <td align="center">Library: favorites / recent / all / folders</td>
    <td align="center">Mini player: video + info + queue</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/switch-fullscreen.jpg" alt="Switch fullscreen with subtitles" width="400"></td>
    <td align="center"><img src="docs/screenshots/switch-settings.jpg" alt="Switch settings" width="400"></td>
  </tr>
  <tr>
    <td align="center">Fullscreen playback + subtitles</td>
    <td align="center">Settings: group home (6 groups)</td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/switch-hbmenu.jpg" alt="MuMuPlayer / MuMuTV / MuMuVideo in hbmenu" width="540"><br>
  <sub>The MuMu family in hbmenu: MuMuPlayer / MuMuTV / MuMuVideo</sub>
</p>

### H700 / MIYOO / Android

<p align="center">
  <img width="420" alt="handheld shot 1" src="https://github.com/user-attachments/assets/1d1930aa-5907-421f-ac2a-e47590e005e4" />
  <img width="420" alt="handheld shot 2" src="https://github.com/user-attachments/assets/11c375f4-8b09-4982-b5d3-1e532bfd6c72" />
  <br>
  <img width="320" alt="handheld / Android shot 3" src="https://github.com/user-attachments/assets/4fd7d109-3aef-4eea-b82a-80102e77bb4c" />
  <img width="320" alt="handheld / Android shot 4" src="https://github.com/user-attachments/assets/122d49ad-7a8a-407c-8ffd-7133572f5465" />
  <img width="280" alt="handheld / Android shot 5" src="https://github.com/user-attachments/assets/84ff2fb9-982a-4ab5-8637-84ab5f467f3a" />
</p>
