# MuMuVideo

面向复古掌机 / 嵌入式 Linux 与 Android 的本地视频播放器，三端统一版本 **0.3.1**。

同一个 UI 思路（视频库 → 小窗预览 → 全屏播放 → 设置）在三台设备上各写一份实现，
针对各自的解码能力分别适配，而不是套一个跨平台框架。

| | H700 | MIYOO Flip 355 | Android |
| --- | --- | --- | --- |
| 目录 | [`h700/`](h700) | [`miyoo/`](miyoo) | [`android/`](android) |
| 设备 | ANBERNIC RG34xx（720×480） | MIYOO Flip 355（640×480） | 安卓掌机 / 手机（arm64） |
| 语言 | Python 3 | Python 3 | Kotlin + Jetpack Compose |
| 界面 | PySDL2 + Pillow | PySDL2 + Pillow | Compose |
| 解码 | libmpv（软解） + Allwinner cedar / TPlayer（硬解） | libmpv + rkmpp（硬解） | libVLC 3.7.8 |
| 接入调试 | SSH（`ssh/scp`） | ADB | ADB |
| 部署脚本 | `Dev/tools/deploy_video.ps1` | `Dev/tools/deploy_video_miyoo.ps1` | `Dev/tools/build_android.ps1` |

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

## 目录结构

```
h700/               H700 版程序
  core/             配置、i18n、日志、视频库、播放（libmpv / TPlayer 硬解）、依赖自举
  ui/               主循环、绘制、输入、主题
  native/           alsa_pass —— 声卡挂载/pass-through 用的小型 C 组件
  MuMuVideo.sh      启动器入口
miyoo/              MIYOO Flip 355 版程序（结构同上，解码走 libmpv + rkmpp）
android/            Android 版 Gradle 工程（Kotlin / Compose / libVLC）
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

## 开发笔记

`Dev/notes/` 下是按「程序 × 机型」拆分的排障记录，`Dev/tools/NOTES.md` 是索引：

- `video-h700.md` —— H700 硬解（TPlayer / cedar）路线、性能实测、坑位记录
- `video-miyoo.md` —— MIYOO 移植与 libmpv 卡点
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

## 展示：
1.
<img width="714" height="626" alt="image" src="https://github.com/user-attachments/assets/1d1930aa-5907-421f-ac2a-e47590e005e4" />
2.
<img width="689" height="517" alt="image" src="https://github.com/user-attachments/assets/11c375f4-8b09-4982-b5d3-1e532bfd6c72" />
3.
<img width="475" height="455" alt="image" src="https://github.com/user-attachments/assets/4fd7d109-3aef-4eea-b82a-80102e77bb4c" />
4.
<img width="518" height="523" alt="image" src="https://github.com/user-attachments/assets/122d49ad-7a8a-407c-8ffd-7133572f5465" />
5.
<img width="350" height="455" alt="image" src="https://github.com/user-attachments/assets/84ff2fb9-982a-4ab5-8637-84ab5f467f3a" />




