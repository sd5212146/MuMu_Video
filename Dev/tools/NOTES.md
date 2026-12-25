# MuMuVideo 记忆体索引(干活前先读这份)

> 用途:AI 助手跨会话记忆。本文件只索引视频播放器相关内容。

## 1. 我在改什么 → 读哪一份

| 当前任务 | 笔记文件 | 里面有什么 |
| --- | --- | --- |
| 视频播放器(H700) | `Dev/notes/video-h700.md` | **顶部 §9.0 = 硬解未来工作交接(TPlayer 方向,新会话先读)**;另含架构与性能实测、播放页模式机/按键/焦点机、主题、分页游标、坑 27-49、logo、发布、会话记录 |
| 视频播放器(MIYOO) | `Dev/notes/video-miyoo.md` | 移植落地:探测事实、libmpv 卡点、既定移植路线 |
| 视频播放器(Switch) | `Dev/notes/video-switch.md` | Switch libnx 移植:构建/推送/调试命令、按键映射、模块结构、与 H700 差异、待验证清单 |
| 视频播放器(安卓) | `Dev/notes/device-android.md` | 工程与构建链、渲染四坑、虚拟像素、libVLC 用法、手柄、存储权限、**启动图标两层为何要按可见窗口反推(§11)**、会话记录 |
| H700 这台机器 | `Dev/notes/device-h700.md` | SSH 接入、设备端路径、盒盖/待机机制、通用远程工具脚本、H700 背光控制 |
| MIYOO 这台机器 | `Dev/notes/device-miyoo.md` | 设备信息、运行环境、与 H700 差异、盒盖/背光/keymon、adb 工具 |
| 推代码到 GitHub | `Dev/tools/github-push.md` | 通用流程(不限本项目):体检、`.gitignore`/`.gitattributes`、noreply 身份、建空仓库、代理与 2FA、报错对照表 |

## 2. 程序 × 机型对照

| | H700(ANBERNIC RG34XX-SP,720x480) | MIYOO Flip 355(640x480) |
| --- | --- | --- |
| 代码目录 | `h700/` | `miyoo/` |
| 接入 | `ssh h700`(root@192.168.0.119) | `adb` |
| 部署 | `Dev/tools/deploy_video.ps1` | `Dev/tools/deploy_video_miyoo.ps1` |
| 自检 | `Dev/tools/check_video.sh` | `Dev/tools/check_video_miyoo.sh` |
| 出包 | `Dev/tools/make_release_video.ps1` | `Dev/tools/make_release_video_miyoo.ps1` |

Switch(libnx,1280x720):代码 `switch/`;构建 `Dev/tools/build_switch.sh`;推送 `Dev/tools/switch_push.sh`(nxlink 28280);
日志/命令 `Dev/tools/switch_log.sh` / `switch_cmd.sh`(TCP 28500);产物 `switch/MuMuVideo.nro`(数据目录 `sdmc:/switch/MuMuVideo/`)。
详见 `Dev/notes/video-switch.md`。

## 2.5 线上仓库

- GitHub:`https://github.com/sd5212146/MuMu_Video`(public,默认分支 `main`,GPL-2.0+)。
- 最新 Release:**`v0.3.3c`**(H700 + MIYOO:tag 指向 `6b0607b`,release id `492160716`,
  附件 `MuMuVideo-H700.v0.3.3c.zip` 3.70MB / `MuMuVideo-MIYOO.v0.3.3c.zip` 39.41MB,
  sha256 前16 `7dce932d62007968` / `0e460bc448031639`)。安卓仍看 **`v0.3.3a`**
  (`MuMuVideo-Android.v0.3.3a.zip` 27.36MB)。发布包不进 git 历史。
  重跑/发新版的脚本:`Dev\tools\gh_release.ps1`(改 tag/title/assetGlob 与 `Dev\_scratch\release_body.md`;
  存在则复用同 tag 的 release,不会重复建);发完用 `Dev\_scratch\probe\gh_check_33c.ps1` 同款思路验 digest。
- 注意:`Dev/tools/UPDATE.md` 版本线停在 v0.2.2,**已过期**;准确的 0.3.x 变更以随包 `Updata.txt` 为准。
- 远端 `origin` 已配好;推送**必须走代理**,仓库级已写 `http.proxy=127.0.0.1:10808`(v2rayN 开着才有效)。
- 提交身份是仓库级 noreply 邮箱,未动全局 git 配置。
- 细节与踩坑见 `Dev/tools/github-push.md`。

## 3. 小节编号沿用旧 NOTES(交叉引用查这张表)

正文里"见第 5 节第 24 条"、"NOTES 第 2 节"这类引用没有重排,按编号找文件:

| 编号 | 现居文件 |
| --- | --- |
| 第 1 / 2 / 3 节 | `device-h700.md` |
| 第 8 节 · 设备部分 | `device-miyoo.md` |
| 第 9 节 | `video-h700.md` |

## 4. 全局约定

- **版本号**:任何一位不得出现数字 4(用户要求);`VERSION` 只在各平台
  `core/config.py` 一处,出包脚本会拦。当前 H700 / MIYOO `0.3.3c`,安卓 `0.3.3a`。
- **发布**:`Dev\release\` 只交压缩包,一个版本每平台一个 zip。
  命名: `MuMuVideo-H700 v<版本>.zip` / `MuMuVideo-MIYOO v<版本>.zip`(0.3.3 起 MIYOO 不再带 M 后缀)。
- **收尾三步**:本地静态校验 → 部署 + 设备自检到 `VERDICT: PASS` →
  把结论写回**对应那份笔记**(事实类直接改小节,过程类倒序追加到该文件的「会话记录」)。
- 本机 `python` 是 WindowsApps 占位程序(跑了没输出),一律用
  `C:\python-3.13.3\python.exe` 或 `py -3`。
- PowerShell 不支持 `&&`,用 `;`。
