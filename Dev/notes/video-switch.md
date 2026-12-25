# MuMuVideo 视频播放器 · Nintendo Switch(libnx) 移植

> 2026-12-25 起。目标:把 `h700/` 的视频播放器 UI/功能/菜单设置移植到 Switch(libnx 纯 C),
> 基础设施/调试套路照 `e:\Program\MuMuPlayer-Open\Switch`(同作者音乐播放器 Switch 版,
> 已上机验证)与 `e:\Program\MuMuTV`(同作者 TVBox Switch 版,播放器/NVDEC 已验证)。
> 开工前读本文件 + `Dev/tools/NOTES.md`。

| 项 | 值 |
| --- | --- |
| 源码 | `switch/`(Makefile + `source/*.c` + `data/logo.bin` 生成资源 + `icon.jpg`) |
| 产物 | `switch/MuMuVideo.nro`(约 20.8 MB;临时分发副本 `Dev/SwitchTest/switch/MuMuVideo.nro`) |
| 数据目录 | `sdmc:/switch/MuMuVideo/`(settings.txt/state.txt/favorites.txt/resume.txt/recent.txt/library.txt/roots.txt/log.txt/cache/thumbs/) |
| 视频扫描根 | 常见目录 `sdmc:/video`、`videos`、`movies`(大小写不敏感)+ `sdmc:/switch/MuMuVideo/videos`;`roots.txt` 追加;都不存在则扫整张卡(跳过 Nintendo/switch/atmosphere 等) |
| 设备 | Switch IP `192.168.0.112`,nxlink 端口 **28280**,日志/调试命令 TCP **28500** |
| 版本 | `MUMU_VERSION` 在 `switch/source/settings.h`,Makefile `APP_VERSION` 同步;当前 **0.3.3a**(按用户指定;任何一位禁数字 4) |
| 构建 | `wsl -d kali-linux -u root bash -lc "bash /mnt/e/Program/MuMuVideo-Open/Dev/tools/build_switch.sh [clean]"` |
| 推送 | Switch 进 hbmenu 按 **Y**(等 nxlink)→ `wsl ... "bash Dev/tools/switch_push.sh 900"`(循环重试)或根目录 `Push MuMuVideo.bat` |
| 看日志 | `wsl ... "bash Dev/tools/switch_log.sh 5 120"`(也落盘 `sd:/switch/MuMuVideo/log.txt`) |
| 调试命令 | `wsl ... "bash Dev/tools/switch_cmd.sh \"DUMP\""`(`KEY A/B/X/Y/L/R/ZL/ZR/UP/DOWN/LEFT/RIGHT/PLUS/MINUS/L3/R3`、`TAP <逻辑x> <逻辑y>`、`LOGFILE [N]`、`LOG [N]`、`LS <路径>`、`SCAN`、`PLAY [路径]`、`SEEK <秒>`) |
| 生成器 | `Dev/tools/gen_switch_video_assets.py`(logo.bin+icon.jpg)、`gen_switch_i18n.py`(i18n.c)、`gen_switch_charset.py`(charset_tab.h)、`audit_switch_i18n.py`(中文 key 缺译审计)、`ns_escape.py`(C 字符串中文转 \uXXXX) |

## 1. 开发约定(沿用 MuMuPlayer-Open Switch / MuMuTV 验证过的做法)

- 编译在 WSL kali-linux,`/opt/devkitpro`(devkitA64 + libnx + portlibs switch-ffmpeg/curl/mbedtls/freetype/png/jpeg/libass/fribidi)。
- 改代码用编辑工具;**C 源码里的中文全部 `\uXXXX` 转义**(写可读中文→跑 `ns_escape.py`;注释英文)。
- Makefile recipe 用「4 空格 + @」,`build_switch.sh` 每轮 `sed` 成 TAB + 去 CRLF。
- 逻辑画布 960x540,`gfx` 层 ×4/3 映射 1280x720(与 MuMuPlayer Switch 同坐标系;H700 的 px 字号/常量直接照抄)。
- 安全:推 netloader 前先本地编译通过;未验证的构建(尤其新增后台线程/socket)不要盲推。
- 旧坑直接参考:`MuMuPlayer-Open/Dev/notes/music-switch.md`、`MuMuTV/DEV/NOTE/Remember.md`(BSD 会话 16、逐字节 recv 慢、退出新 ABI 残留线程、SD 非 ASCII 名等)。

## 2. 代码结构(switch/source/)

| 文件 | 职责 |
| --- | --- |
| main.c | 状态机/按键/触摸/渲染:启动页、视频库(分组/宫格/列表/缩略图)、播放页(小窗+全屏控件层+队列+meta)、设置三层(6 分组)、弹层(字幕/音轨/确认/关于/使用说明)、调试命令、main() |
| gfx.c/.h | libnx framebuffer 1280x720 + FreeType 共享字体(Standard + ChineseSimplified);图元(圆角/描边/渐变/线/圆/弧/多边形 3x3 超采样/图像双线性贴图/文字 fit)+ `gfx_getbuf/gfx_pack/gfx_text_h` |
| theme.c/.h | H700 同款 8 套主题(pink_white 默认/墨黑/石墨蓝/夜紫/深林绿/琥珀棕/中性灰/晴日白),派生色 accent_d/l、is_dark |
| i18n.c/.h | 中文当 key + EN 表(381 条,来自 h700/core/i18n.py 的 EN 全表 + Switch 专属 EXTRA)+ 回退;`i18n.c` 由 `gen_switch_i18n.py` 生成 |
| settings.c/.h | Settings 结构 + key=value 持久化(`switch/MuMuVideo/settings.txt`)、路径常量、`MUMU_VERSION` |
| vlibrary.c/.h | 视频库:扫描(线程+主线程 apply)、分组(收藏/最近/全部/目录)、收藏/续播/最近/state.txt、library.txt 时长缓存、缩略图路径 |
| thumbs.c/.h | 缩略图后台 2 线程:ffmpeg 抽帧(15% 处)→sws 320x180 黑边→libjpeg 写 `cache/thumbs/<fnv>.jpg`;顺手回填时长;播放时暂停;清缓存 |
| subs.c/.h | 字幕事件库:外部 SRT/ASS/SSA 解析、内嵌文本字幕包解析(player 投放)、编码表解码(auto/GBK/Big5/SJIS/Latin1)、延迟/按时间取活动文本 |
| player.c/.h | 播放引擎(照 MuMuTV):demux 线程 + audio 线程(swr→s16→[libavfilter atempo 变速]→audren)+ 主线程视频解码渲染(ffmpeg NVDEC nvtegra 硬解,失败回退软解);seek/暂停/音量/aspect 5 模式/PiP/音轨/字幕包;`file:sdmc:` 本地文件 |
| audio.c/.h | libaudren 流式输出(MuMuPlayer Switch 验证版:页对齐 mempool + 8 wavebuf + 2s 环 + pause/resume + 音量) |
| image.c/.h | JPEG/PNG 解码 + 36 槽 LRU 缓存(缩略图 `img:<path>`) |
| assets.c/.h | 内嵌 logo(data/logo.bin) |
| log.c/.h / cmd.c/.h / net.c/.h / util.c/.h | TCP 28500 日志+调试命令(DEBUG_CMD=1,发布改 0)、BSD 会话 16+nxlink、小工具 |
| charset_tab.h | GBK/Big5/Shift-JIS → Unicode 表(gen_switch_charset.py 生成,~300KB 数据) |

## 3. 按键映射(Switch → H700 语义)

| H700 | Switch | 说明 |
| --- | --- | --- |
| A / B / X / Y | A / B / X / Y | 同 |
| 方向键 | 十字键 + 左/右摇杆(均支持) | |
| L1 / R1 | L / R | 切页(视频库/设置/小窗) |
| L2 / R2 | ZL / ZR | 上/下一集(默认双击确认,`trig_double`) |
| START | **-** | 小窗→全屏 / 全屏↔小窗 |
| SELECT | **L3(左摇杆按下)** | 字幕开关/换轨 |
| MENU | **+**(R3 同) | 切换音轨 |
| 音量键 / 屏亮度 | 全屏播放中 ↑↓ = 应用内音量(±5);设置里也有音量行 | Switch 无应用可控亮度,故 ↑↓ 改音量 |
| 长按 MENU 退出 | 长按 ZL+ZR ~1s / 视频库根 B×2 / 设置→退出程序 | |
| — | 触摸 | 掌机模式:导航栏/卡片/网格/按钮/进度条点按、列表拖动滚、弹层点选 |

## 4. 与 H700 的有意差异 / 当前限制

- 字幕用自绘文本渲染(白字黑描边居中底部):支持外挂 SRT/ASS/SSA(自动/GBK/Big5/SJIS/UTF-8/Latin1)与内嵌
  文本字幕(ASS/SSA/SUBRIP/TEXT/MOV_TEXT,取文字去样式);**PGS/DVD 图片字幕不支持**(面板显示「图片」置灰)。
  字幕大小(60~170%)/延迟(±3s,累加 OSD 无)/编码设置均生效。外挂字幕同目录同名(.srt/.ass/...)自动加载;外挂子目录(subs 等)模糊匹配同 H700。
- 视频库默认宫格 4 列(960 宽画布比 H700 3 列多 1 列,每页 8 个;H700 3×2=6);列表/根分组每页 6/8。
- 播放页小窗 960x540 下 meta 区高度小于 H700(87 vs 113),`render_video_meta` 在 h<105 时自动压缩行距。
- 设置里「屏幕比例」保留行但固定 1280×720(仅提示重启生效);「合盖关背光省电」保留开关(无实际作用);
  「播放时不休眠」→ `appletSetAutoSleepDisabled`。「默认倍速」用 libavfilter atempo(0.5~2x,未上机验证)。
- 解码方式(自动/硬解/软解):硬解=ffmpeg NVDEC nvtegra(自动失败回退软解并重开);软解=CPU 解码;切换下次播放生效(不弹重启确认)。
- 启动仍恢复上次视频在小窗**暂停**显示首帧(play=False),不自动起播。
- 备份/恢复:状态存 state.txt(队列+当前+位置),每 10s 存;退出/暂停/切页写入 resume/recent。
- 音频走 audren;音量 = 应用内 0-100 映射到 audren mix factor(默认 70)。
- 触摸坐标原生 1280x720 → 逻辑 960x540(同 MuMuPlayer 已标定)。

## 5. 会话记录(倒序)

### 2026-12-25 发布首版 v0.3.3a(Switch) + 文档/主页/清理
- 出包:新增 `Dev/tools/readme-switch.txt`、`updata-switch.txt`、`make_release_switch.ps1`(WSL 里 `MAKE_EXTRA=DEBUG_CMD=0 bash build_switch.sh clean` 净编译→压 zip 正斜杠条目→可选恢复 debug)。
  产物 `Dev/release/MuMuVideo-Switch v0.3.3a.zip`(5 条目 9.95MB: switch/MuMuVideo.nro、switch/MuMuVideo/Readme.txt、Readme.txt、Updata.txt、LICENSE)。
- 上传:更新 `gh_release.ps1`(tag v0.3.3a、title `MuMuVideo v0.3.3a (Android + Switch)`、body `Dev\_scratch\release_body_033a.md`、assetGlob 只留 Switch 包),复用已有 release id 491035619,新增附件 `MuMuVideo-Switch.v0.3.3a.zip`(9.95MB),title/body 同步。
- 文档:README(中英)加 Switch 前言醒目提示「文件名必须拼音/英文」、下载表/安装/新功能/按键表/对比表/目录/运行/许可/截图;新增 `docs/screenshots/switch-{library,player,fullscreen,settings,hbmenu}.jpg`。
- MuMuPlayer-Open 仓库:新增 `docs/screenshots/switch-{player,settings}.jpg`,README(中英)加 Switch 截图段与醒目文件名提示,`Dev/tools/readme-switch.txt` 顶部加同样提示(commit 01c76f4,本地补了 repo 级 user.name/email)。
- Git 主页:通过 contents API 更新 `sd5212146/sd5212146` README(commit 08cc467):MuMuVideo 改「四端」、项目表更新徽章/描述、实机预览追加 Switch 三件套 hbmenu + MuMuPlayer Switch 2 图 + MuMuVideo Switch 4 图(含文件名提示);MuMu_Video 仓库 About 描述与 topics 更新(加 nintendo-switch/libnx/homebrew/ffmpeg/nvdec,共 19 个)。
- MuMuVideo 代码提交:62dcb01 `Switch: 新增 Nintendo Switch 版(libnx 纯 C) v0.3.3a; 文档/截图/出包脚本`。
- 清理:删 Dev/_scratch(内仅留 gh/发布临时脚本)、Dev/SwitchTest、Dev/TMP、Dev/tools/logo.png;switch 构建中间产物清掉(release zip 留在 Dev/release 不进库)。

### 2026-12-25 第四轮:全屏触屏手势 + 爱心图标重绘
- 用户指定版本号改为 **0.3.3a**(settings.h MUMU_VERSION + Makefile APP_VERSION 同步;启动页/关于页/日志均显示 0.3.3a)。
- 用户要求:①全屏双击屏幕暂停、单击显示控件、再点击立即隐藏;②全屏控件里的爱心难看+锯齿。
- 补充(同轮):暂停后单击空白不得恢复播放(用户反馈“双击暂停,双击播放,你现在单击就播放”)——全屏空白区单击仅在播放中切控件显隐,不再 toggle_play;暂停态单击只记录双击计时,双击才恢复(或点播放钮/A/Y)。
- 补充2:小窗播放页右侧队列支持触摸拖动: `touch_row_h(slx,sly)` 新增窗口态队列面板命中(行高56)、`touch_scroll` 窗口态改 `g_queue_sel`(自动置 FA_QUEUE 并从当前播放项起算);顺手修拖动步长单位:dy 为原生像素、step 为逻辑像素,改为 `step_raw = step*720/540` 比较(全局列表拖动更一致)。
  - 全屏触屏手势(`handle_tap` 全屏分支重写):控件层可见时先判按钮/进度条点击;空白区域 0.32s 内同位置(±140 逻辑px)二次点击=暂停/继续(`g_fs_tap_t/x/y` 记录,按钮/进度条/ toggle_play/进出全屏均清记录);播放中控件隐藏→单击显示,控件可见→再点立即隐藏(`g_ctrl_until=0`);暂停中单击空白=继续播放。
  - 爱心:gfx.c 新增 `gfx_heart(cx,cy,r,rgb,filled)`:隐式心形曲线 `(x²+y²-1)³ - x²y³ <= 0`(bbox x±1.138 / y -0.998..1.236,按最大边=2r 归一化居中),6x6 超采样覆盖 + 按 (R,lw,filled) 缓存 alpha 图块(24 槽),描边用内缩小比例 `1-lw/R`(`lw=r*0.26` 逻辑px,最小 2 物理px)画成平滑粗描边;main.c draw_icon 的 heart/heart_outline 改调 gfx_heart,删旧 icon_heart(64 段细折线/3x3 采样)。

### 2026-12-25 第三轮:后台变速修复/全屏面板/设置清理
- 用户反馈(第三轮上机):①小窗播时切到别的页面会突然加速;②全屏控件层里字幕/音频按钮点不动;③删掉设置里音量;④检查设置页未实现项。
  - ①根因:隐藏(音频-only)模式里把 `video_pts = audio_pts`,导致 gate_audio(`ap - vp > 0.7s` 才限流)失效,音频线程自由解码把 2s 环冲溢(旧的未播样本被覆盖)→ 听感快进。修:隐藏分支 `video_pts = ap - latency*g_speed`( audible 位置),gate 恢复正常 ~0.7s 缓冲。
  - ②根因:`ui_overlay()`(全屏叠加层)不画 `g_panel` 面板,全屏中开字幕/音轨/确认面板看不到;修:`ui_overlay` 末尾加 `if (g_panel) render_panel()`。
  - ③删除设置行:播放设置「音量」(Switch 只能系统音量;settings.c 把 volume 固定 100 且从持久化表移除,旧 settings.txt 的 volume= 被忽略)、界面设置「屏幕比例」(Switch 固定 1280×720 点也无效果)、功能设置「合盖关背光省电」(无合盒盖);全屏播放中 ↑↓ 不再调音量(无操作),帮助条/使用说明同步去掉。
  - ④设置页逐项核完并补全:解码方式改立即生效(原位重开,`g_force_sw` 清零重试硬解;描述去掉“下次播放生效”);字幕显示打开但无当前轨时自动选首条文本轨;字幕编码改后若已加载外挂字幕则重新加载;默认倍速开机按设置值生效(`g_speed_idx = g_set.speed_idx`)。

### 2026-12-25 第二轮:小窗卡顿性能修复 + 全屏触摸/后台播放修复
- 用户反馈(首版上机):「小窗播放特别卡」。日志证据:10s 播了 184 帧只显示 108、丢 76(`player closed: shown=108 dropped=76`)。
  根因:①小窗每帧重画整页(几十次 gfx_text 逐字 FreeType 栅格化+测量、图标多边形)②小窗视频用 gfx_img 逐像素双线性浮点缩放 ③播放时循环里还多睡 5ms。
  - gfx.c:新增 `gfx_blit_direct`(物理像素 1:1 整行 memcpy,忽略 alpha);`gfx_img_a` 改整数定点+预算 x 采样表;`gfx_text_w` 加 128 槽宽度缓存。
  - main.c:新增整页 UI 缓存(`g_ui_cache` 1280x720 + `ui_sig_calc()` 状态签名;输入即脏):平时每帧只「复制缓存+直拷 PiP 帧」;`render_frame` 小窗每帧合成 pip+字幕(字幕不再烘进缓存);`pip_dims` 改成精确物理像素(允许奇数);播放时去掉额外休眠。
  - player.c:PiP 去掉 alpha 循环与偶数对齐限制;新增 `player_pip_seq()`;掉帧阈值 -0.08→-0.12;每 3s 统计日志 `play fps=.. | beg/sws/ovl/pres ms/f`。
- 用户反馈(第二轮上机):①全屏点下方控件没反馈、点右下「回小窗」无效;②小窗播放切设置页卡顿。
  - ①根因:`handle_tap` 里底部导航栏命中测试(`ly >= LH-NAV_H=488`)写在全屏分支之前,全屏控件按钮 cy=496 全被当成导航栏点击(还会带着 fullscreen 标志跳页)。修:把全屏分支提到 topbar/导航命中之前,并加按钮水平命中(±34)。
  - ②根因:小窗播放时主循环仍每帧 `player_step`(音频钟 wait 最长 100ms+sws),阻塞 UI 线程。修:player.c 新增 `player_set_video_hidden`(音频-only 模式:demux 丢弃视频包、`player_step` 隐藏分支不等钟不渲染并把 audio_pts 回写 video_pts 防 gate_audio 卡死、更新 position_sec);main tick 按 `page==PLAYER && loaded` 同步该标记,切回播放页时用 `player_audio_pos()` 做一次 seek 重新同步视频(keyframe);`play_current` 打开后立即同步标记避免误 seek。隐藏时主循环 idle 10ms。

### 2026-12-25 首版移植(编译通过,待上机)
- 阅读 h700/ 全部 UI/播放器/库代码、MuMuPlayer Switch 基础设施与 music-switch.md、MuMuTV player.c/Remember.md。
- 新建 switch/ 工程:Makefile + 17 个源文件 + icon.jpg + data/logo.bin;工具脚本 gen_switch_video_assets/i18n/charset/audit、build_switch.sh、switch_push/log/cmd.sh、ns_escape.py。
- 移植 theme(8 套)、i18n(H700 EN 全表 355 条 + Switch 26 条)、settings、vlibrary(扫描/分组/收藏/最近/续播/state)、thumbs(抽帧+时长)、subs(外挂/内嵌事件+编码表)、player(NVDEC/软解/倍速 atempo/5 种画面比例/PiP/音轨/字幕包/暂停首帧/seek 暂停帧)、main.c(全 UI + 触摸 + 调试命令)。
- 链接加 `-lavfilter -lass -lpostproc -lfribidi`(ffmpeg 7 无 avfilter_register_all;libavfilter 拉 vf_pp→postproc;lass 需 fribidi)。
- 编译通过:`switch/MuMuVideo.nro` 20,786,098 字节。
- 待办:上机验证(启动/日志/UI 观感/触摸/双语/缩略图/播放/硬解/字幕/倍速/退出不崩);蓝牙/手柄模式未测。

## 6. 待验证清单(下次接手)
1. 推送后 `switch_log.sh` 看 `MuMuVideo Switch v0.3.5 start` / `log_net_start rc=0` / `lib ready: N videos` / `scan done`。
2. `DUMP` 看页面/库数量;`LS sdmc:/` 看卡目录与视频位置(如无视频需用户放 `F:\video\*.mp4` 或加 roots.txt)。
3. UI 截图对照 H700:启动页/视频库根/宫格/列表/小窗播放页/全屏控件层/设置三层/关于/使用说明/弹层;中英切换。
4. 触摸:导航栏、卡片、网格、设置、全屏按钮/进度条、拖动滚。
5. 播放:硬解日志 `nvtegra hwdevice rc=0` + `play fps=.. hwdec=1`;seek ±10s/长按加速;暂停/恢复;aspect 5 模式;音轨切换;外挂字幕;倍速。
6. 退出:设置→退出确认 / ZL+ZR 长按 / B×2,观察是否崩溃(SD log.txt 最后 `exit: ...` 面包屑)。
