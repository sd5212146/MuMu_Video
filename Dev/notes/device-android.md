# 安卓掌机 · 记忆体

> 本文件讲 **MuMuVideo 安卓版这条移植线**:工程位置、构建链、libVLC 的
> 用法与坑、与 h700 母体的差异、以及"哪些还没在真机上验过"。
> 程序侧通用笔记看 `video-h700.md`;H700/MIYOO 两台 Linux 机器各自有
> `device-h700.md` / `device-miyoo.md`。

---

## 1. 这条线是什么

| 项 | 值 |
| --- | --- |
| 目录 | `android/`(Gradle 工程,与 `h700/`、`miyoo/` 平级) |
| 包名 | `com.mumu.video` |
| 版本 | `0.3.1`(三端统一,不再带 `A` / `M` 后缀) |
| 语言 | Kotlin + Jetpack Compose,**整屏自绘**(不是 Material 组件堆) |
| 播放内核 | libVLC 3.7.8(`org.videolan.android:libvlc-all`) |
| 目标机型 | 安卓掌机(RG5xx / Retroid / Odin 一类),横屏,有触摸屏 + 手柄 |
| 起点 | 由 `h700/` 移植;`miyoo/` 的移植经验同样适用 |

移植路线的选择:没有走"把 Python 塞进 APK"(pygame-subset + Pillow + ctypes +
libmpv 在安卓上每一环都要打架,且拿不到正常的存储/手柄路径),而是用
Kotlin 重写宿主、**把母体的绘制层与页面状态机逐函数对照翻译**。
`ui/graphic.py` → `ui/Skin.kt` + `ui/Icons.kt`,`ui/app.py` 的 App 类 →
`AppState.kt` + `ui/*Page.kt`,`core/*` → `core/*`。

## 2. 构建链(本机已验证)

```
Gradle        8.13   —— 本机缓存在 C:\Gradle\gradle-8.13(仓库里不放)
                      wrapper 已生成,distributionUrl 指向腾讯镜像
AGP           8.11.1
Kotlin        2.1.0(+ org.jetbrains.kotlin.plugin.compose 2.1.0)
JDK           Android Studio 自带 jbr(21.0.6)
              ⚠ 本机系统 JAVA_HOME 还挂在 JDK 8,直接跑 gradlew 会起不来;
                Dev\tools\build_android.ps1 内部把 JAVA_HOME 指到 jbr
compileSdk    36     ⚠ libVLC 3.7.x 的 AAR 元数据硬性要求 36,低于它会报
                     "requires libraries and applications that depend on it
                      to compile against version 36"
minSdk        24     targetSdk 34(故意不跟 compileSdk 走,避开安卓 14 新行为)
ABI           release=arm64-v8a;debug=arm64-v8a + x86_64(给模拟器)
```

产物与命令:

| 目的 | 命令 |
| --- | --- |
| 打 APK | `powershell -ExecutionPolicy Bypass -File Dev\tools\build_android.ps1 -Type release` |
| 装+启动 | `powershell -ExecutionPolicy Bypass -File Dev\tools\deploy_video_android.ps1 -Log` |
| 重生成主题/翻译表 | `C:\python-3.13.3\python.exe Dev\tools\gen_android_tables.py` |
| 重生成启动图标 | `C:\python-3.13.3\python.exe Dev\tools\make_android_icon.py` |
| 看被截断的编译错误 | `C:\python-3.13.3\python.exe Dev\tools\read_build_err.py Dev\_scratch\logs\build_android.txt` |

APK 体积:release 约 **50.7MB**(arm64 的 libVLC 原生库占绝大部分)。

## 3. 生成物:主题表与翻译表不要手改

`core/ThemeGen.kt`(8 套配色)和 `core/I18nGen.kt`(中英对照 300+ 条)由
`Dev/tools/gen_android_tables.py` 直接从 `h700/ui/theme.py`、`h700/core/i18n.py`
读出来生成。母体改了跑一下脚本就对齐;手抄一定会漏,漏了就是英文界面冒中文。

一个 Kotlin 专属坑:`0xFFEFF1F5` 这种字面量会被判成 **Long**,传给 `Int`
参数直接编译失败,生成器必须写成 `0xFFEFF1F5.toInt()`。

## 4. 渲染架构:透明洞换成 SurfaceView

母体是"libmpv 渲进 BGRA 缓冲 → PIL 画 UI → SDL 合成一帧"。安卓不这么做:

```
Box(不透明背景绝对不能铺!)
├── PlayerSurface   VLCVideoLayout(SurfaceView,在窗口下面)
└── Canvas          每帧自绘 UI;画到画面区时【什么都不画】
```

SurfaceView 的 surface 合成在窗口之下,窗口对应位置透明时视频就透出来 ——
和母体"在 PIL 画布上打透明洞"是同一条思路,只是混合交给了系统合成器,
省掉逐帧取帧 + 色彩转换。`Skin.bgHole()` 干的就是"铺满四周、绕开画面区"。

因此有两条硬约束:
1. `Root` 里那个 `Box` **不能** `.background(...)`,一铺不透明视频就没了;
2. 画面层常驻(切到视频库/设置页也只是被 UI 盖住),销毁 SurfaceView 会
   打断正在放的视频。

帧驱动:`LaunchedEffect { while(true) withFrameNanos { frame.longValue = it } }`
+ 读这个 state 触发每帧重组。`withFrameNanos` 是 suspend 函数,**不能**在
`@Composable` 里直接调,必须在协程里(LaunchedEffect),这是第一次编译就撞的错。

⚠ **帧计数器必须在 Canvas 的绘制块里读,不能在 `Root` 里读**。Compose 按
"读取集"判定是否跳过子节点:Root 读了而 Canvas 没读,Canvas 会被直接 skip,
界面画完第一帧就冻住(真机 gfxinfo 帧数永远停在 2,但进程活着、按键有日志)。
现在 `RootCanvas(app, frame)` 把 state 传进绘制块里读。
判断"界面在不在动"别靠截图(副屏 doze 时会返回冻结的旧帧),用
`adb shell dumpsys gfxinfo com.mumu.video | grep "Total frames rendered"`
隔几秒看两次,数涨不涨就是真相。

文字用 `android.graphics.Paint` 画在 `drawContext.canvas.nativeCanvas` 上,
不走 Compose 的 TextLayout —— 要的是 PIL 那种"给基线 + 锚点就能画"的模型
(`Skin.text(x, y, s, size, color, "lm")`),逐帧十几条文字时这条路最省。
`nativeCanvas` 是 `androidx.compose.ui.graphics` 的扩展属性,要单独 import。

### 4.1 画面层的三个坑(都踩过并修了,改动这块前必读)

1. **PlayerSurface 在组合阶段读的是普通字段,不会随 box 重组**。Root 不每帧
   重组后,`app.box` / `app.m.scale` 变化(小窗↔全屏、旋屏、多比例切换)不会
   触发 `AndroidView` 重排 → 画面框停在旧位置。现在用快照状态 `app.boxRev`:
   `syncBox()` 发现 box 变了、或 `Metrics` 变了(scale/vw/vh/portrait)就 `boxRev++`,
   `PlayerSurface` 在组合阶段读它。别每帧自增(会每帧重组)。
2. **Canvas 在 SurfaceView 之上,已起播时画面框里什么都不能画**。
   `renderWindowed` 底色 `#0B0D12` 只能在 `!loaded` 时画;漏了这个判断就是
   "在播但黑屏",而进度条/队列/图标全正常。
3. **切后台回来必须重挂画面**(见第 6 节 reattach):`onStop` 后 surface 销毁,
   libvlc 的 `AWindow.onSurfaceDestroyed()` 会主动 `detachViews()`,回来它
   自己不会接。另外别把画面层缩成 0×0 去"藏起来",同样会让 vout 丢 surface。

## 5. 布局基准:短边 480 虚拟像素(多比例统一方案)

母体所有尺寸是 720×480 那套 px,且页面全部按 `SCREEN_W/SCREEN_H` 相对计算。
安卓端保留这套数,**把短边钉在 480 虚拟像素上**:

- 横屏(掌机):`scale = hPx / 480`,`vw = wPx / scale`(≥480),`vh = 480`
- 竖屏(手机):`scale = wPx / 480`,`vh = hPx / scale`(≥480),`portrait = true`
- 1:1(720×720 方块屏):h==w 走横屏分支 → 虚拟 480×480

对应关系(2026-12-20 用 `sim_size.txt` 逐项验过,见会话记录):

| 比例 | 典型屏 | 虚拟画布 | 备注 |
| --- | --- | --- | --- |
| 1:1 | 720×720 | 480×480 | 窄横屏:小窗右栏加宽到 42%(否则片名只剩两三个字) |
| 3:2 | 720×480 | 720×480 | 母体原样 |
| 4:3 | 640×480 | 640×480 | |
| 5:3 | 800×480 | 800×480 | |
| 16:9 | 1280×720 / 854×480 | 853×480 | 小窗画面限高(totalH-112)给信息区保底;宫格 4 列 |
| 竖屏 | 1080×2400 等 | 480×~1067 | 专用竖屏排版,见下 |

于是 `TOPBAR_H=44 / NAV_H=52 / HINT_H=28 / GROUP_ROW_H=50 / VIDEO_ROW_H=62 /
SET_ROW_H=58 / OPT_ROW_H=52 / THUMB_W=84 / THUMB_H=47 / SET_GAP=6`
这些母体常量原样搬过来就能用,720p 屏和 480p 屏看到的是同一张皮。

**竖屏(portrait)专用设计**(宽固定 480,高 ≥ 480):
- 清单/设置/选项/宫格全部照用(行宽足够;宫格 480→2 列 4 行/页);
- 小窗播放是另一套几何:`windowGeom()` 返回上画面(满宽 16:9)+ 中信息
  (meta 104 高)+ 下队列(铺到导航栏),取代横屏的"左画面右队列";
- 全屏控件 8 个圆钮(含"旋转")span=(480-60)/8=52.5,圆钮半径缩到 21.5 才不贴;进度条两侧 92 留白也不挤;
- 看指南弹层:内容超出可视区时滚动窗口跟随 `guideSel`(短屏也要能翻到后面的节)。
- 刘海/挖孔:`Root` 的 Box 加了 `windowInsetsPadding(WindowInsets.displayCutout)`,
  没有挖孔时 insets 为 0 不影响掌机。
- 清单里 `screenOrientation` 从 `sensorLandscape` 改成 `fullSensor`(手机竖着能用,
  掌机照旧横着;旋屏会重建 Activity,已由 Holder + 同屏重建流程接住)。

**多比例验收开关(QA 钩子)**:往 `/sdcard/Android/data/com.mumu.video/files/sim_size.txt`
写一行如 `480x854` / `1280x720`,回 app(切后台再回来即重读,`Cfg.loadSimSize`)
就按那个比例排版并等比缩放进当前画布;空文件/不存在=关闭。真机上 
`wm size` 只管内屏 display 0,外屏改不了,所以做了这个。
配合 `Dev/_scratch/probe/sim_matrix.ps1` 可一次跑完五个尺寸的三页截图。

### 5.1 全屏方向切换(系统旋转优先,不支持则应用内自转)

全屏控件行第 8 个钮「旋转」(`rotate` 图标,见 Icons.kt)。点一下:

1. 先走系统:`requestedOrientation` 锁反方向,800ms 内 `onConfigurationChanged`
   拿到目标方向 → 系统旋转成功(普通手机/支持旋转的掌机走这条)。
2. 系统没转(三星 Fold 外屏这类方块副屏:请求后只把窗口缩成 679px 信箱,
   配置仍是 land) → 撤回 fullSensor 请求,改用**应用内旋转**(`AppState.rot90`)。
   本进程内 `sysRotateBroken=true`,之后再按直接走应用内、不再试探系统。
3. 退出全屏 / 回库 / 切页:`setRot90(false)` + 恢复 fullSensor。

应用内旋转怎么做(实测过的关键点,别走回头路):
- **UI**:RootCanvas 里 `rotate(90f, pivot=(physW/2, physW/2))` 画整幅 UI
  (映射 (lx,ly)→(physW−ly, lx))。pivot 不是 (physW,0) —— 算错就全画到屏外(踩过)。
  Metrics 用交换后的宽高算(逻辑屏 = 物理屏转置);触摸在 gestures() 里做逆变换
  `toLogical = (y, physW − x)`,之后手势/hitTest/拖进度条全在逻辑坐标里。
- **视频**:**SurfaceView 的 surface 不跟 View 变换**(Compose graphicsLayer 与
  View.rotation 都实测无效,SurfaceView 只跟位置不跟旋转)。
  → 自转时把画面层换成 **TextureView**:先 `vlcVout.detachViews()`(不摘会抛
  "Can't set view when already attached"),再 `attachViews(host,null,false,true)`
  (第4参 useTextureView),然后 `host.rotation = 90f`(TextureView 是普通视图,
  能被转);位置摆成「逻辑尺寸视图 + 居中偏移」让旋转后的包围盒正好铺满物理窗口。
- 切画面层类型后必须**重新 load 当前媒体**:MediaCodec 认死旧 surface,不重开
  就 `NdkMediaCodec: untranslated sf error code: -38` 不出画;重开时保留位置/
  播放状态,当前音轨/字幕轨用 pendingSub/pendingAudio 在 refreshTracks 接回。
  TextureView 路径下依然走硬解(c2.qti.avc.decoder),视频和字幕都在同一个
  画面层里,一起转 ✓(实测截图:转屏后视频/字幕/控件全部正立对齐)。
- ❌ 走过的弯路:VLC `--video-filter=transform` + `--transform-type=90`
  (Media 级 `:video-filter` 不生效必须建库参数;还得 `--no-mediacodec-dr`
  否则 Opaque 帧喂不进 CPU 滤镜,报 Failed to create video converter)→ 视频
  转是转了,但**字幕不跟着转**(VLC 的 spu 叠加不吃滤镜),弃用。

字号一律用 px 换算(`m.sp(size)` 实际返回像素值给 Paint),**不跟系统字体
缩放走** —— 这是掌机皮肤,系统把字号调大 30% 会把九行列表挤崩。

## 6. libVLC 用法与已验证的 API 名

AAR 里真正的签名(用 javap 对过,别凭 mpv/VLC 桌面版的直觉写):

| 要做的事 | 正确调用 | 容易写错的 |
| --- | --- | --- |
| 挂画面 | `player.attachViews(layout, null, false, false)` | 不是 `layout.attachViews(player, …)` |
| 字幕轨道 | `player.spuTracks` / `setSpuTrack(id)` / `spuTrack` | 不是 `textTracks` / `setTextTrack` |
| 字幕延迟 | `player.setSpuDelay(微秒)` | 不是 `setTextDelay` |
| 音轨 | `player.audioTracks` / `setAudioTrack(id)` | TrackDescription 字段是 `id` / `name` |
| 画面比例 | `player.setVideoScale(MediaPlayer.ScaleType.XXX)` | 见下对照表,比 setAspectRatio 准 |
| 外挂字幕 | `player.addSlave(0, uri, true)`,0 = SUBTITLE | 没有公开的 TYPE_* 常量,直接用 0 |
| seek | `player.setTime(ms, true)` | |
| 版本 | `LibVLC.version()` | 没有 `BuildInfo` 类 |
| 切后台回来重挂 | `if (vlcVout.areViewsAttached()) vlcVout.detachViews()`;`attachViews(layout,null,false,false)`;`updateVideoSurfaces()` | 不重挂就一直 `window: request 1 not implemented` / `video output creation failed`,有声黑屏;已 attach 时直接再调 attachViews 会抛 IllegalStateException |
| 硬解开关 | `Media.setHWDecoderEnabled(hwdec != "no", hwdec == "hw")`;软解另加全局 `--avcodec-hw=none` | 2026-12-20 实测:auto/hw → MediaCodec(`c2.qti.avc.decoder`,输出 Opaque 0x7F000789 零拷贝);no → avcodec 软解且无 CCodec 活动。第2参 force 仅"硬解"档为 true(自动=识别不出时退回软解) |
| 自转换 TextureView | `detachViews()` → `attachViews(host,null,false,true)` → `host.rotation=90f`;随后必须重 load 当前媒体 | 不 detach 抛 "already attached";不重 load → `NdkMediaCodec: -38` 不出画 |

`ScaleType` 正好覆盖母体那五档画面比例:

```
keep    → SURFACE_BEST_FIT
fill    → SURFACE_FILL
stretch → SURFACE_FIT_SCREEN
16:9    → SURFACE_16_9
4:3     → SURFACE_4_3
```

**事件回调里不能再调播放器方法**:VLC 的 `EventListener` 跑在它自己的事件
线程,在里面取轨道 / 切下一集会自锁。现在的做法是回调只往
`ConcurrentLinkedQueue` 里塞字符串,`AppState.onFrame()` 统一 `drainEvents()`
消费。这条是照抄母体"mpv 回调里不做重活"的同一条纪律。

⚠ **libVLC 全局参数宁少勿多**:`libvlc_new` 碰到认不出的参数是**直接拒建实例**。
真机实测 `--sub-autosave=0` 就把整个播放后端干挂了(报 `can't create LibVLC
instance`,VLC-std 那行才写着 `unknown option`)。现在只传 `--no-osd` 与
`--network-caching=600`,而且加了一层"建库失败就剔尾重试"的兜底;模块级参数
(`:file-caching` / `:drop-frame` / `:sub-*`)一律走 `Media.addOption`。

## 7. 输入:手柄 + 触摸两套并存

- 手柄:`KeyEvent` 映射(`ui/Pad.kt`)。掌机固件乱,一颗逻辑键挂多个来源码
  (`KEYCODE_BUTTON_A` 和 `KEYCODE_DPAD_CENTER` 都当 A;`BUTTON_START` 也当 A,
  因为掌机习惯拿 START 当确认)。`ACTION_UP` 时按够 900ms 补 `*_HOLD`,
  与母体 `InputManager.hold_ms` 一致。摇杆走 `onGenericMotionEvent` 的
  AXIS_X/AXIS_Y,死区 0.55,自己造 260ms 重复。
- 方向键**自动重复**不能直接当"再跳 10 秒"用,否则按住一秒就跳几十秒。
  现在 `phase=="repeat"` 走 `dirRepeat()` → 复用母体那套加速曲线
  (`FF_DELAY/FF_RATE/FF_INTERVAL_MIN`)。
- 触摸:轻点=执行热区、长按=收藏、左右滑=翻页/快进退、上下滑=亮度/音量、
  拖进度条=跳转。热区是绘制时顺手 `Skin.hit()` 登记的,**不做成 state**
  (在 draw 里写 snapshot state 会触发重组循环),用一个普通 ArrayList,
  指针事件读上一帧的结果。
- 顶部提示条两套:接了手柄给按键(`↑↓ 选择`),纯触摸给手势(`点按 进入`),
  由 `Pad.hasGamepad()` 决定。
- ⚠ **`Skin.hit()` 的 `onTap` 必须是最后一个参数**。写成 `hit(..., "nav1") { 动作 }`
  时 Kotlin 尾随 lambda **只绑最后一个参数**;当初 onTap 在前、onLong 在后,
  导航栏的切页动作全绑到长按上了 ——真机上的表现就是"底部导航点不动、进不去
  设置页"。现在参数序是 `onLong` 在前 `onTap` 在后,位置传参加上 `onTap =`。
- ⚠ **长按要独立协程定时**:手指按着不动时不会再有指针事件,把长按判定塞在
  `awaitPointerEvent` 循环里永远不会触发。现在用 `rememberCoroutineScope()`
  的 `launch { delay(480); ... }`,松手时 cancel。`pointerInput` 的 receiver 是
  restricted suspension scope,不能用它的 `launch`。
- 手势判定:**位移在阈值内就不算滑动,不管按了多久**。按久了但该元素没长按
  动作→什么都不做(以前会落到"竖滑"分支把列表选中项挪一行)。

## 8. 存储与权限

- API 30+ 走 `MANAGE_EXTERNAL_STORAGE`(所有文件访问),`Environment
  .isExternalStorageManager()` 判;29 及以下走 `READ/WRITE_EXTERNAL_STORAGE`
  运行时申请。清单里保留了 `requestLegacyExternalStorage`。
- 扫描根用 `StorageManager.storageVolumes` 枚举,再兜底试
  `/storage/sdcard1`、`/storage/XXXX-XXXX`(UUID 形式)等常见挂载点 ——
  部分固件不把第二张卡报进 storageVolumes。
- 数据落在**应用私有目录** `filesDir/mu_video/`,文件名与母体一致
  (`settings.json` / `library.json` / `favorites.json` / `state.json`),
  所以从卡上的备份目录手工搬库是可行的。写入一律"先 .tmp 再改名"。

## 9. 与母体的功能差异(有意为之)

| 母体 | 安卓 | 原因 |
| --- | --- | --- |
| 设置→屏幕比例(猜板型) | 设置→界面缩放(紧凑/标准/宽松) | 安卓直接拿真实屏幕,不需要猜 |
| 合盖关背光省电 / 霍尔开关 | 移除 | 安卓掌机没有霍尔节点,休眠交给系统 |
| 硬解 = TPlayer / 软解 = libmpv 两套后端 | 一个 libVLC,`hwdec` 切 `:avcodec-hw` | 平台没有对应物 |
| ffmpeg 子进程抽缩略图 | `MediaMetadataRetriever` | 系统硬件路径,零依赖 |
| 长按 MENU 退出 | 视频库首页连按两次 B / 返回键 | 安卓没有等价键 |
| 进度条拖拽(待办) | 已做(触摸必需) | 触摸端没有方向键长按那种手感 |

## 10. 真机验证进度(下次接手先看这里)

已在一台安卓 14 / arm64 的真机(SM-F731B,三星折叠屏,只用**外屏**)上跑过。

**已验证(截图 + logcat 为依据)**:

| 项 | 结果 |
| --- | --- |
| 安装启动、扫卡 | 118 个视频扫出,无崩溃无 ANR |
| 渲染帧率 | gfxinfo 约 61fps |
| 库首页/宫格/列表 | 渲染对、缩略图真出(MediaMetadataRetriever 可) |
| 设置三层 | 分组页→条目页→选项页 点得动,toggle 翻值、主题即时切、分页正确 |
| 底部导航 | 修复后点得动(之前尾随 lambda 绑错,见第 7 节) |
| 触摸手势 | 轻点/长按收藏/左右滑翻页/上下滑调亮度音量/拖进度条 均走通 |
| 播放 | libVLC 3.0.25 起库、硬解路径出画面、续播位置生效 |
| 切集 | 连点三次"下一集"队列不丢(修了 queue 自噬 bug) |
| 字幕/音轨 | 面板正常；外挂 SRT、外挂 ASS(含中文)正常；双音轨切换生效；**mkv 内嵌 ASS 不出字(未解决)** |
| 设置审计 | 5 组×分页/选项页/使用中/即时生效全验(第二轮,细节见会话记录) |
| 多比例 | 1:1 / 4:3 / 5:3 / 16:9 / 竖屏 五套比例逐页截图验过(sim_size.txt 模拟) |
| 切后台回来 | HOME → 回 app:小窗与全屏都能恢复画面(onStop 后需 reattach,见 4.1) |

**仍未验证 / 待继续**:

1. 真正的手柄(目前只用 adb 合成 `KEYCODE_BUTTON_*` / `DPAD_*` 验了映射链路)。
2. `wmv/rmvb` 的缩略图(预期抽不出、退回占位图)与播放。
3. 软解(`hwdec=no`)路径。
4. 权限弹窗首次引导(测试时用 `adb shell appops set ... MANAGE_EXTERNAL_STORAGE allow` 绕过了)。
5. 双屏设备(折叠/双屏掌机两块屏同时亮)实机、外接 HDMI/分屏。
6. 内嵌 ASS 不出字(已知限制,外挂正常)。

## 附:在折叠屏/多显示屏机器上调试的坑

- 外屏是 **display 1**,`am start -n …` 默认落在 display 0(内屏,可能息屏)→ 必须
  `am start --display 1 -n com.mumu.video/.MainActivity`。先拿
  `dumpsys display | grep -E "mDisplayId=|state=ON"` 确认哪块屏是亮的。
- 截图要指定显示屏:`screencap -d <SurfaceFlinger的display id> -p /sdcard/x.png`
  (不给 `-d` 会提示"Multiple displays")。
- 折叠/展开会**重建 Activity**(不是配置变化),所以状态对象挂在进程级
  `Holder` 上、`onDestroy` 只在 `isFinishing` 时拆播放器。
- adb 用 SDK 里的 `platform-tools\adb.exe`;本机 System32 那个是老版,会报
  server 版本不匹配并互相杀 daemon。
- 控制台看 adb logcat 中文全是乱码(UTF-8 被当 GBK),用 Python 读:
  `subprocess.run([adb,'logcat','-d','-s','MuMuVideo:V'],capture_output=True).stdout.decode('utf-8','ignore')`。
- 调试时先把媒体音量降到 0:`adb shell cmd media_session volume --stream 3 --set 0`
  (用户要求,外放很吵);用 `dumpsys audio` 看 `STREAM_MUSIC` 的 `streamVolume` 确认。

## 会话记录

### 2026-12-20 建立安卓移植线

- 决策(用户确认):播放内核 **libVLC**(不是 Media3 —— 播不了 wmv/rmvb,
  ASS 也只能简化渲染);UI **复刻现有皮肤**;验证方式 **只出 APK 用户自装**;
  目录新建 `android/`(不动那个拼错的 `Andriod/` 空目录)。
- 顺手补了个本地离屏渲染器 `Dev/_scratch/probe/shot_ref.py`:在 PC 上用
  `MU_OFFSCREEN=1` + 系统字体替换 `config.FONT_FILE`,把母体 15 个页面
  全渲成 PNG 落到 `Dev/_scratch/refs/`,当移植的对照图。移植 UI 时这是最省
  事的路子 —— 不用真机、不用 SDL,`graphic.py` 在 OFFSCREEN 下根本不碰
  SDL,只要有 PIL 就能跑。
- 首次编译撞的错(都已修):libVLC 要 compileSdk 36;AGP 8.9.2 撑不住 36
  → 升 8.11.1;`0xFF…` 字面量是 Long;`withFrameNanos` 不能在 composable
  里直接调;`attachViews` 在 MediaPlayer 上;`Modifier.size/offset` 缺 import;
  PowerShell 的 `Out-File` 会按控制台宽度折行,把 `e: file://…` 的错误行
  切断 → 加 `-Width 4000`。
- 版本号 `0.2.5A`,遵守"各位不得出现数字 4";`build_android.ps1` 里加了断言。

### 2026-12-20 真机第一轮(三星折叠屏外屏,安卓 14)

- 设备:SM-F731B,arm64-v8a,安卓 14/API 34,density 480。只用外屏。
  外屏是 display 1(748×720 逻辑区),内屏 display 0 息屏时拿不到帧。
- 用户反馈的两个问题与根因:
  1. "页面元素点不动、进不去设置页" → `Skin.hit()` 的尾随 lambda 绑到 `onLong`
     而不是 `onTap`(导航栏全中招)。改参数顺序 + 两处调用改具名。
  2. "卡住了" → 其实是界面真冻住:帧计数在 Root 里读,Canvas 被 Compose 跳过
     (gfxinfo 帧数停在 2)。改成在绘制块里读。
- 这一轮顺带摸出并修掉的:
  - libVLC `--sub-autosave=0` 导致整个后端起不来 → 参数白名单 + 剔尾重试。
  - `playVideo` 漏了 `page = PAGE_PLAYER`(按 A 播片后页面不跳)。
  - 库页没画底部导航/状态栏(母体是在 `_render_nav` 末尾顺手画的)。
  - `playCurrent()` 把 queue 自己传给 `playVideo`,而 `playVideo` 先
    `queue.clear()` 再 `addAll(items)` → 切一次集队列就被清空。
  - 设置页行/选项没按 per 分页(第 6 行被导航栏压住);`turnPage`/`handleSettings`
    用的是视频库那套每页行数;设置页提示文案不分层。
  - 长按判定靠事件驱动永不触发(按着不动没有事件);已改成协程定时。
  - 手势:位移在阈值内且按超过 480ms → 以前落到竖滑分支把列表选中项挪一行。
  - 折叠屏开合会重建 Activity → onDestroy 无条件 quit 会把播放器拆了;
    改成状态挂进程级 Holder、只在 isFinishing 时拆。
  - 构建:Windows 下 `lintVitalAnalyzeRelease` 的缓存 jar 会被上一个守护进程
    占住导致 assemble 挂(`FileSystemException`)→ `lint.checkReleaseBuilds=false`;
    D8 偶尔失败一次重试即好(杀过 daemon 后遗症)。
- 调试手法沉淀:gfxinfo 看帧数、`screencap -d <id>` 指定屏、Python 读 logcat
  避免乱码、`appops set … MANAGE_EXTERNAL_STORAGE allow` 绕过首次授权弹窗。
- 当前 release APK 即含上述全部修复(`Dev/release/MuMuVideo-Android v0.2.5A-release.apk`)。

### 2026-12-20 真机第二轮(设置/库/播放 逐项审计)

用 ffmpeg 造了一份"双音轨 + 两路内嵌 ASS + 同名外挂 SRT"的测试片
(`Dev/_scratch/probe/make_test_media.py` → `audit_sub.mkv/.srt/.ass` → 推到 `Movies/`),
把设置页 5 个分组、视频库、播放页逐项跑了一遍。本轮修掉的:

- **设置不生效**：`applySettingsToPlayer()` 写了但从未被调 → 起播时音量/倍速/比例/
  字幕开关/延迟全不生效。现 playVideo / playUri 末尾都调。
- **倍速设置**：改了不即时生效(母体立即 set_speed)；且播放器把 speedIdx 每次
  起播重置 1x。现改设置立即下发、会话内保持、重启回 1x(与母体一致)。
- **自动下一集到队尾会回绕循环** → 改为停止(母体 playlist.next(wrap=not auto))；
  自动续播不弹 toast。
- **启动自动开播**：恢复上次影片时直接 playVideo 出声 → 改为只恢复
  视频/队列/进度(`loaded=false`)，点画面或播放键才开播；全屏未起播回空态页。
- **按键语义对齐母体**：SELECT=字幕开关、MENU=切音轨(不是开面板)；START=小窗↔全屏
  (之前被映射成了 A)；全屏 L1/R1 拦阻并提示；小窗 B 队列焦点先回画面焦点。
- **硬件音量键不再拦**(交给系统媒体音量)——母体拦是因为那台 Linux 掌机没系统音量条。
- **设置选项页第 2 页起**：光标/「使用中」错位 + 点击选项索引算重(pageNo*per + i
  加两次) → 统一用 visible() 的页内序号；applyRow 进选项页时按当前值拆
  pageNo/optSel。
- **从第 2 页返回/点导航 → 首页空白**：pageNo 没复位。新增 `goPage()` 统一
  切页/复位(导航栏点击、L1/R1 都走它；点当前页签 = 回本层顶层)；系统返回键也复位。
- **断点写库太频**：原来每 5s 写 library.json → 改为 10s 只写 state.json，断点库只在
  暂停/换片/播完/退出/onPause 时写(母体同)。
- **轨道列表**过滤 libVLC 的 Disable(id=-1) 项，字幕面板不再出现重复的"关闭"。
- 设置项清理：删了「触摸提示」(与按键提示重复的死开关)与「只显示强制字幕」
  (mpv 遗留,libvlc 无对应能力)；「音量/倍速」说明文字按实际行为改。
- **英文模式漏译**：安卓新增文案不在母体表里(界面缩放/存储权限/触摸提示等)
  → `core/I18n.kt` 里加了一份 `ANDROID_EN` 补充表(不动生成的 I18nGen)；
  toggle 的值"开/关"原来没走 tr() → 已补。指南弹层正文仍是中文。

**字幕与字体(本轮最大的坑，结论重要)**:
- `attachViews(host, dm, enableSubtitles, useTextureView)` 实测：
  - `(false,false)` SurfaceView 直出 → SRT 正常(唯一出字组合，现用这个)
  - `(true,false)` 开专用字幕 SurfaceView → 在 Compose 里层序对不上，**所有字幕反而不显示**
  - `(false,true)` TextureView → 字幕也不显示
- libvlc-all 的 `LibVLC.buildFontCache()` 是**空转**(返回 true、不生成任何文件)，
  系统也没装 VLC App → libass 的 fontconfig 无配置无字体 → 不报错但 ASS 一个字不画。
  解法：建库前用 `Os.setenv` 设 `FONTCONFIG_FILE`/`FONTCONFIG_PATH` 指向自写的
  `files/fontconfig/fonts.conf`(dir=/system/fonts)——外挂 ASS 立刻正常(含中文)。
- **仍存在的限制**：`mkv` 的**内嵌 ASS 轨**选中后不出字(libass 已加载、不报错)；
  同名外挂 SRT / 外挂 ASS 都正常。实际用起来：追番常见的外挂形式可用。

**真机验证到的"都是对的"**:
- 设置 5 组、组内分页、选项页 3 页(音量 14 项)翻页/选中/使用中/应用均正确；
- 主题即时切、语言切换、缩放档、toggle 翻转均生效；
- 视频库：扫描/分组/收藏/最近/续播/缩略图/宫格列表、点片→全屏、长按收藏；
- 播放：全屏控件层、上一/下一集(L2/R2 双击)、字幕面板(关闭/切轨圆点)、
  音轨面板(国语/English 切换生效)、快进±10s(OSD 累加 "+20 秒"、1:18→1:28)、
  拖进度条 seek、外挂 SRT/ASS 自动加载。
- 未验：实体手柄、wmv/rmvb 等容器、软解(hwdec=no)路径、分屏/旋转。

### 2026-12-20 多比例适配 + 切后台恢复(第三轮)

**需求**：用户提出安卓掌机生态很杂(1:1 / 3:2 / 4:3 / 5:3 / 16:9、
双屏或单屏都可能),还需单独设计竖屏(可能有人拿手机用)。

**方案(详见第 5 节)**：短边钉 480 虚拟像素，横屏以高为基准、竖屏以宽为基准；
竖屏走专用小窗几何(上画面/中信息/下队列)；1:1 窄横屏右栏加宽到 42%；
宽屏小窗画面限高保信息区；宫格列数 480→2 / 640→3 / 1000→4；
指南弹层滚动窗口跟随选中节；`displayCutout` 内边距；`fullSensor` 开启竖屏。

**验收手段**：真机外屏改不了尺寸(`wm size` 只对内屏 display 0 生效)，
所以加了 QA 钩子 `sim_size.txt`(见第 5 节) + `Dev/_scratch/probe/sim_matrix.ps1`，
在一台 748×720 的设备上把 720x720 / 854x480 / 800x480 / 640x480 / 480x854
五个尺寸的 设置/库/播放 三页全部截图看过；竖屏额外验了 宫格(2×4)、
设置分组/选项页/倍速使用中、播放队列、起播、全屏、返回小窗。
截图存 `Dev/_scratch/logs/sim/`；拼好的带标注对比板在
`Dev/_scratch/refs/layout_landscape.png`(16:9/5:3/3:2/4:3/1:1 × 库/小窗/设置)
与 `Dev/_scratch/refs/layout_portrait.png`(竖屏 6 页)，脚本 `Dev/_scratch/probe/make_layout_sheet.py`。

**这一轮拓出并修掉的真 bug**(都是既有隐患，不是模拟器造出来的)：

1. `PlayerSurface` 在组合阶段读 `app.box`/`app.m.scale`(普通字段)，
   Root 不每帧重组后，**小窗↔全屏/旋屏时 SurfaceView 不会重排**(画面框
   停在旧位置)。修：快照状态 `boxRev`，`syncBox()` 或 `Metrics` 变化才自增。
2. `renderWindowed` 的底色 `#0B0D12` 原来无条件画，**已起播的小窗画面
   被这层盖住(在播但黑屏)**。修：只在 `!loaded` 时画。
3. **切后台(HOME)再回来：有声、进度走、界面正常，但画面永久黑屏**，
   日志刷屏 `libvlc window: request 1 not implemented` +
   `video output creation failed`。反编译 libvlc-all 定位：
   `AWindow.onSurfaceDestroyed() → detachViews()`，surface 重建时
   SurfaceHelper 虽会把新 surface 交回去，但 AWindow 已 detached 不会
   自己 attach。修：`MainActivity.onStop` 置 `surfaceLost`，回前台
   `postDelayed(300ms)` 调 `app.reattachVideo()` → `VlcPlayer.reattach()`
   (已 attach 先 detachViews，再 attachViews + updateVideoSurfaces)。
   实测小窗/全屏两种状态 HOME→回来都能恢复画面(番剧 + 内嵌字幕)。
4. 中途试过“不在播放页就把 box 清零把 SurfaceView 藏起来”：
   **不行** —— 缩成 0×0 会让 vout 丢 surface，回播放页有进度没画面。
   已撤回，保持“保留上次位置、靠不透明背景遮住”。
5. 设置页顶栏右侧原来是调试用的“虚拟分辨率(%dx%d)”，换成版本号。

**既有但未在本轮回归的项**：内嵌 ASS 仍不出字(已知限制)；实体手柄、
wmv/rmvb、`hwdec=no` 仍未验。

### 2026-12-20 解码方式核查 + 全屏方向切换(第四轮)

**硬解核查(用户问"是否支持硬解")** — 真机实测，截屏+logcat 为据：
- `auto`/`hw`：播 H.264 852×480 番剧时本进程出现系统 Codec2 `c2.qti.avc.decoder`，
  VLC 解码输出格式 `2130708361`(0x7F000789 = COLOR_FormatSurface/Opaque，零拷贝)→
  确实走 MediaCodec 硬解；画面/字幕/进度正常。
- `no`：建库参数带 `--avcodec-hw=none`，新播放器期间无任何 CCodec/MediaCodec
  活动 → ffmpeg 软解，画面正常。
- 顺手修了语义：`setHWDecoderEnabled(enabled, force)` 第2参只给"硬解"档开
  (`hwdec == "hw"`)，"自动"保持带软件回退；之前两档完全一样。
- 未单独验：1080p/HEVC 硬解、转屏(TextureView)下长时间烤机。

**全屏方向切换(用户插入需求：系统不支持也要能切)**：
- 起因：先做了 `requestedOrientation` 方案，真机(三星 Fold 外屏)一按日志
  明明发了请求，窗口只被缩成 679px 信箱、配置仍 land —— 这块副屏不支持旋转。
- 最终：系统旋转优先 → 800ms 没转成→撤回并降级为应用内自转(详见第 5.1 节)。
  控件层新增第 8 个钮「旋转」(圆钮半径 24→21.5 腾位置)。
- 难点记录：SurfaceView 不跟 View 变换(graphicsLayer/host.rotation 均无效)；
  改切 TextureView 并 host.rotation=90°；切层后必须重开媒体否则 -38；
  字幕跟画面同一层一起转 ✓。VLC transform 滤镜方案试过(视频能转、字幕不转，已弃)。
- 真机验证：横屏全屏暂停态 → 点旋转 →(系统失败后)应用内自转：UI/视频/字幕
  三者对齐正立(将截图逆时针转 90° 即用户实际所见，正确)；旋转坐标下点按钮
  → 切回物理方向，恢复 SurfaceView + 原位重载(位置/轨道保留)。
  截图：`Dev/_scratch/logs/sim/RT10_rot.png`(原始) / `RT10_paused_up.png`(转正后所见)
  / `RT10_land.png`(切回横屏)。
- 局限：在 Fold 外屏这种屏上，自转后右侧会多出原底部 66px 系统手势区
  (窗口本身只有 748×654，非应用可控)；普通手机走系统旋转没这问题。

### 2026-12-20 小窗切集黑屏 + 列表改连续滚动 + 旋转图标(第五轮)

用户反馈四个问题，逐条处理：

1. **小窗播放页点队列换集“有声音没画面”** — 根因同 4.1 类：全屏切集从
   库页进来时 box 会变(0×0→全屏)→ `boxRev++` → `PlayerSurface` 重组走
   `bindHost→refreshSurfaces`；而小窗里切集画面框不变、不自增，新解码器
   输出的 surface 没人推一把就黑屏。修：`playVideo` 成功后无条件调一次
   `player?.refreshSurfaces()`(小窗/全屏都覆盖)。
2+3. **视频库/设置页“上下拖动是换页不是滚动”** — 整个分页模型换成**连续
   滚动窗口**(详见下“新滚动模型”条)：`scrollPx` 取代 `pageNo`，`rowSel/setSel/optSel`
   改绝对序号，`gestures()` 对列表页逐帧 `setScrollFromDrag(startPx, dy/scale)` 直接
   改 scrollPx，配合新增的 `Skin.clip(top/bottom)` 把滚出可视区的行裁掉、热区 y
   钳进可视区；右侧 `pageMark` 分页圆点换成 `scrollbar` 细条。删除了
   `perPage()/visible()/absSel()/pageSel()/clampSel()/pages()/perPageRoot/Set/Opt()`
   /`settingsMove()` 等一批旧分页函数。宫格以“行”为单位滚。
4. **全屏“切换方向”按钮太丑** — 重画 `Icons.kt` 的 `"rotate"`：中心竖屏“手机”
   圆角矩形明显收在环内，外圈 230° 开口环 + 末端一个沿切线的实心三角箭头
   (不再小框贴环、箭头顶格)。FS_CTRL 仍八个钮，仅换了该 glyph。

⚠ 真机反馈“视频多了拖不动、拖一小段就停”：根因是 `currentRows()` 里把
`level == LEVEL_FOLDER` 写成了 `!=`，导致在目录里拖动 clamp/turnPage 用的是
分组列表(只有几条)的行数→最远只能滚那一小段。已改回 `==`(库首页=groups、
目录=videosOf)。教训:连续滚动 clamp 的 total 必须和渲染用的列表同源。

新滚动模型 API(均在 AppState，供 renderer / handler / gestures 共用)：
`viewportTop/Bottom/H`、`currentStep()`、`currentCols()`、`currentRows()`、
`selAbs()/setSelField()`、`scrollToVisible()`、`clampScroll()`、`scrollRange()`、
`moveSel(delta,n,step,cols)`、`turnPage(dir)`、`setScrollFromDrag()`、`resetScroll()`。
`applyRow` 进选项页改为 `optSel = optCurrent(r)`(全局) + `scrollToVisible`。

验证：`gradlew :app:compileDebugKotlin` 与 `:app:assembleDebug` 均 BUILD SUCCESSFUL
(debug APK 105.9MB,含 arm64+x86_64)。**未在真机回归**：小窗切集画面、
拖滚动的手感/惯性(本版无惯性)、旋转钮外观、多比例下滚动窗口高度。

### 2026-12-21 下午(冷启动启动页:参考 MuMuPlayer 的品牌红渐变页)

- 用户要求三端启动加启动页。Android 侧：
  - `AppStateBase.kt`：新增 `SPLASH_HOLD = 1.6`、`var splash = true`(bootAt 在 init 记 `now()`)、
    `skipSplash()`、`splashLogo()`(BitmapFactory 解 `R.mipmap.ic_launcher`,失败返回 null)。
    `onFrame` 里 `now() - bootAt >= SPLASH_HOLD` 自动 `splash = false`。
  - `Host.kt`：`paint()` 若 `app.splash` 先画 `renderSplash(s)` 并 return(不动 syncBox/画面框);
    `gestures()` 的 `awaitFirstDown` 后若 `app.splash` 则 `skipSplash()` + consume + return。
  - `MainActivity.kt`：`dispatchKeyEvent` 开头若 `app.splash` 则 ACTION_DOWN 时 `skipSplash()` 并吃掉事件;
    `openFromIntent`(ACTION_VIEW 外部打开视频)先 `skipSplash()` 直接进播放。
  - `GuidePage.kt` `renderSplash`：`Skin.gradientV`(新增,LinearGradient 竖渐变) 画
    `#e53935 → #7f1414`,logo 200 虚拟像素(`fit`),标题 `Cfg.APP_NAME` 40 白粗体(h/2+96),
    副标题 `MuMu 视频 · Android 版` 16 #ffe3e3(h/2+134),底部 `v0.2.5A` 13 #ffd0d0(h-20),
    扫描中提示 h-44。`colors.xml` 的 `mu_bg` 改 `#FFB02A2A` 接首帧。
- 验证：`build_android.ps1 -Type release` BUILD SUCCESSFUL(50.7MB),`adb install -r` 到 SM-F731B。
  ⚠ 折叠状态(内屏 OFF)要 `am start --display 1 -n com.mumu.video/.MainActivity` 才在外屏起来;
  `screencap` 默认取外屏。抓图 `Dev/_scratch/refs/android_splash.png`(启动页)与
  `android_after_splash.png`(1.6s 后自动进主界面)。

### 2026-12-21 下午(三端版本号统一升级到 0.3.1)

- 用户要求三个设备版本号统一升级到 `0.3.1`：
  - `h700/core/config.py`、`miyoo/core/config.py` 的 `VERSION`: `0.2.5` → `0.3.1`;
  - `android/.../core/Cfg.kt` 的 `VERSION`: `0.2.5A` → `0.3.1`(去掉 `A` 后缀),
    `android/app/build.gradle.kts` 的 `versionCode` 25→31、`versionName` `0.2.5A`→`0.3.1`。
  - 同步改 `Dev/tools/README.md` 版本表/全局约定与各 notes 顶部版本事实行。
- 验证：Android release 重新构建并安装到 SM-F731B,界面顶部/启动页/关于页均显示 `v0.3.1`。

### 2026-12-21 下午(发布打包:MuMuVideo-Android v0.3.1.zip 含 APK + Readme + Updata)

- 新增 `Dev/tools/make_release_android.ps1`(ASCII-only): 读 `Cfg.kt` VERSION(无 4 校验) →
  `release\MuMuVideo-Android v<ver>-release.apk` 或 `android\app\build\outputs\apk\release\app-release.apk`
  → stage `MuMuVideo.apk` + `Readme.txt`(源 `Dev/tools/readme-android.txt`) + `Updata.txt`
  → 逐条正斜杠打 `Dev/release/MuMuVideo-Android v0.3.1.zip`; 收尾删 `release\` 里 `MuMuVideo-Android v*.apk` 散件。
- 实产 26.59MB(包内 APK 与构建产物 SHA256 一致); `Dev/release/` 现为三个 zip:
  H700 v0.3.1 / MIYOO v0.3.1 / Android v0.3.1。

### 2026-12-21 下午(启动页副标题英文化; 待重出包)

- 启动页副标题 `MuMu 视频 · Android 版` 改走 `I18n.tr()`, `I18n.kt` ANDROID_EN 补
  `"MuMu 视频 · Android 版" to "MuMu Video · Android"`(英文界面下不冒中文)。
- 尚未重新 build / 重打 Android zip(等 H700/MIYOO 部署收尾后一并做)。

### 2026-12-21 下午(功能设置新增“恢复初始设置”)

- `Settings.kt` 功能设置组加 `__reset_settings`(label “恢复初始设置”, desc “全部设置恢复默认值,不影响视频和收藏”);
  `doAction` → `askResetSettings()`(tracks Panel 二次确认, sel=1 默认取消) → `resetSettings()`
  (settings.clear + Cfg.DEFAULTS + save; I18n.setLang / pal.apply / rescaleCb / speedIdx / setVolume /
  applySettingsToPlayer / keepScreenCb; hwdec 变了 release 播放器并 toast “重新选片生效”)。
- `I18n.kt` ANDROID_EN 补词条; release 编译通过(未安装、未重出包)。

### 2026-12-21 下午(设置选项返回保留滚动位置)

- 母体(h700/miyoo)的“候选页翻页后外层 page_no 不还原 → 光标错位” bug 安卓不存在
  (optSel 是全局序号)。但 `optPick` 返回 `setLevel = 1; resetScroll()` 会把滚动归零,
  选靠下的行时返回后光标可能在屏外 → 改为 `scrollToVisible(setSel, SET_ROW_H + SET_GAP, 1)`。
  release 已重新编译通过。

### 2026-12-21 下午(重装 v0.3.1 到 SM-F731B: 含音量修复/恢复初始设置/启动页英文/optPick 滚动)

- `adb install -r Dev/release/MuMuVideo-Android v0.3.1-release.apk`(53.2MB) 到 R5CW80TLWFX。
- 折叠状态验证:`input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; am start --display 1` 后外屏
  启动页/主界面正常(截图 refs/android_v031_splash.png / android_v031_main.png; 外屏当时在待机图,
  不先唤醒截到的是黑屏电量图)。
- 发布 zip(`MuMuVideo-Android v0.3.1.zip`)还是旧的, 待重打。

### 2026-12-21 下午(游戏手柄: NS 键位适配 + 手柄键位设置; 重装 APK)

- 原有: `Pad.kt` 标准映射(Xbox 布局: A/B/X/Y、L1/R1、L2/R2、SELECT/START、MODE/MENU;
  十字键 + 左摇杆 onStick(deadzone 0.55); L3/R3→MENU)。Xbox 手柄直接可用。
- NS(任天堂)布局: 系统按【物理位置】上报, A/B、X/Y 与字母相反 → 新增
  `Pad.isNintendoDevice(dev)`(vendor 0x057E 或名字含 nintendo/joy-con/switch pro) 与
  `Pad.swapFace`(A↔B、X↔Y); `MainActivity.dispatchKeyEvent` 逻辑键 = `app.padKeyName(name.name, ev.device)`。
- 设置→功能设置 新增 “手柄键位”(`pad_layout`: 0 自动/1 Xbox/2 Switch; `Cfg.PAD_LAYOUTS`+DEFAULTS,
  Settings.optCurrent/optPick 补 pad_layout, Settings.padSwap/padKeyName, ANDROID_EN 词条)。
  第三方 NS-layout 手柄名字认不出时可手动切 Switch。⚠ 未在实体手柄上实测。
- 已重编 release + `adb install -r` 到 SM-F731B, 外屏启动正常(refs/android_after_y_pad.png)。

### 2026-12-21 下午(设置→退出程序; 全屏左右滑 seek 方向修正)

- 退出: `Settings.kt` 功能设置加 `__exit_app` → `askExitApp()`(tracks 确认框, sel=1) → `exitApp()`
  (`quitRequested=true` + `exitCb?.invoke()`); `AppStateBase` 加 `var exitCb`; `MainActivity.hookCallbacks`
  `app.exitCb = { finish() }` → onDestroy 的 app.quit()。ANDROID_EN 加 3 条词条。
- 方向: `Host.kt` `horizontal()` 的 `-dx` 改 `dx`(右滑=快进, 左滑=快退); 之前是反的。
- release 已重编(含以上两项); 当时 adb 列表里只有 MIYOO, 手机未插 → 尚未安装。

### 2026-12-21 下午(退出移到设置最外层)

- 用户要求: 退出放设置最外层, 不要二级菜单; 直接部署不要测试。
- `settingGroups()` 末尾加 exit 伪分组(`key=__exit_app, name=退出程序, icon=power, rows=空`); feat 里删掉; 
  `renderSetHome` 点击与 `handleSettings` level0 A 遇 exit → `askExitApp()`;
  `setGroupCard` 无摘要时文字居中 + exit 不画箭头; `Icons.kt` 新增 "power"(arc 300/300 + 竖线);
  `SettingsPage.kt` 需 `import com.mumu.video.askExitApp`(漏了首编失败, 已补)。
- release 已重编; 手机仍未连 adb, 未安装。

### 2026-12-21 下午(装最新 + 重打发布 zip)

- 手机 R5CW80TLWFX 插上后 `adb install -r Dev/release/MuMuVideo-Android v0.3.1-release.apk` 成功
  (含退出移到设置最外层、右滑快进/左滑快退、手柄键位、恢复初始设置)。
- `make_release_android.ps1` 重打 `MuMuVideo-Android v0.3.1.zip`(3 条目 26.59MB,
  内 MuMuVideo.apk sha==app-release.apk; Readme 首行 v0.3.1 且含右滑快进); release 只剩 3 个 zip。
