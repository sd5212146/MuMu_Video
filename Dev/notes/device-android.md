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
| 版本 | `0.3.3`(三端统一) |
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

### 4.1 画面层的四个坑(都踩过并修了,改动这块前必读)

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
4. **0×0 时绝不能调 `refreshSurfaces()`;而 `boxRev` 绝不能在绘制块里写**
   (真机两个症状:有声音没图像 / 连声音也没)。

   两个独立的机制叠在一起,分开说:
   - **libVLC 侧**:`VideoHelper.updateVideoSurfaces()` 在 `getWidth()==0` 时走的不是
     "暂不挂",而是 **`setVideoSurface(null, 0, 0)`** —— 把已有表面反过来清掉,日志就是
     `E LibVLC/VideoHelper: Invalid surface size`。vout 建不起来 → 媒体停在"已解析但
     没播"(`p.time` 返回 -1、`isPlaying()=false`,但 `p.length` 有值),**音频也不输出**。
     用户看到的就是"没声音 + 第一次播放很慢"(进全屏会改 box 再触发一次,所以有时又能活)。
   - **Compose 侧**:`boxRev` 原来是 `syncBox()` / `RootCanvas` 绘制块里 `++` 的。
     **在 draw 阶段写 snapshot state 不会让读它的其它控件重组** → `PlayerSurface` 永远
     停在首次组合时的 `size(0,0)`。而 Canvas 每帧按 `box` 画透明洞,洞位置是对的 ——
     于是屏幕上看到一块窗口底色(`mu_bg` 砖红)而不是视频,这就是"有声音没图像"。

   现在的正确分工(别改回去):
   - `AppState.publishBox()` 在 `Root` 的 `withFrameNanos` 回调里调(**帧的动画阶段**,
     在 composition/layout 之前)比对 box/m.scale/rot90/physW/physH 并 `boxRev++`;
     `boxRev` 是 `private set`。`syncBox()` 只改 `box` 字段,不再写状态。
   - `AppState.bindHost()`:**`attach()` 无条件做**(`attachViews` 的职责就是创建那个
     SurfaceView,不挂它画面层永远不存在 → 有声音没图像,我上一手就这么坏的);
     但 `host.width/height <= 0` 时**跳过 `refreshSurfaces()`**。
   - `onSizeChanged` 报的 w/h 与 `host.width` 不同步(回调时 view 还是 0),不要拿
     报值代替判断 —— 实测靠 libVLC 自己的 OnLayoutChangeListener 补上就行。
   - `playVideo`/`reloadCurrentAt` 里那句 `player?.refreshSurfaces()`(为了修"小窗切集
     有声无图"加的)必须包 `if (surfaceReady())`。
   - `onFrame` 里有两层兜底:`startPending`(装载时表面还没尺寸 → 尺寸到位后补
     `play()`)与起播看门狗(`!playing && pl.rawTime() < 0 && t - startAt > 1.5`)。
     ⚠ 看门狗的时间戳**必须用 `startAt` 而不是 `loadAt`**:`loadAt` 会被上面
     "起播后补探轨道"每 1.5s 重置,复用会让看门狗变成死代码(真机踩到)。

### 4.2 虚拟像素取整与"全屏右边一条红线"

真机反馈(拍屏照片):全屏播放时屏幕最右边有一条贯穿全高的细红线;
720×720@240dpi 这台复现不了。根因是**虚拟宽高 round 反推少 1px**:

- `Metrics.of` 原 `vw = round(wPx / scale)`;densityDpi ≥ 400 时 `extra=1.08`。
  例 720×720@480dpi → `scale=720/480*1.08=1.62`、`vw=round(720/1.62)=444`,
  `444*1.62=719.28` → Compose `roundToPx` 取 **719 < 720**。
- 整屏铺底 `rect(0,0,vw,vh)`、`bgHole`、全屏进度条都只画到 `vw*scale=719.28`,
  最右 1px 没被画 → 透明 → 露出窗口底色 `mu_bg #FFB02A2A`(启动页那层红),
  即"红线"。列表/设置/小窗页面同样有;全屏时 Canvas 不铺底(透视频),最明显。
  高 dpi 竖屏手机(宽 1080/2.43=444.44)必现;720×720@240 因 480×1.5=720 整除才看不到。
- 复现手法:`adb shell wm density 480`(不改 size)后重启 App,截图 `x=719` 整列
  是 `(176,42,42)`;测完 `adb shell wm density reset`。
- 修(两处,缺一不可):
  1. `Metrics.of` 的 `vw/vh` 改 **ceil**(含 simSize 分支)→ `vw*scale ≥ 物理宽`,
     多出来的被裁掉;
  2. `PlayerSurface`(Host.kt):全屏直接按 `physW/physH`(rot90 时交换)铺满,
     不再用 `box * scale`;小窗按 `floor(x*s) ~ ceil((x+w)*s)` 向外取整
     (多出的部分被 Canvas 不透明背景盖住)。
- 兜底(双保险):`MainActivity` 在**启动页结束时**(`splashDoneCb`,自动到点或被
  跳过都触发)把窗口底色从 `mu_bg` 红换成 `mu_black`(#05060A) —— 红色只留给
  冷启动首帧→启动页过渡。以后万一再漏缝(取整/挖孔/旋屏过渡)露的是黑,不再是
  一条红线。Activity 重建(旋屏/折叠屏换屏)时 `onCreate` 里
  `if (!app.splash) applyWindowBgBlack()` 补一次(新窗口背景又从主题回到红色)。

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
| 16:9 | 1280×720 / 854×480 | 854×480 | 小窗画面限高(totalH-112)给信息区保底;宫格 4 列 |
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

### 5.2 自动旋转(传感器跟随;系统优先,应用内兜底)

5.1 那套只在用户**按了「旋转」钮**之后才跑。现在播放中还跟着物理方向自动转,
`MainActivity` 里一组 `orient*` 字段 + `OrientationEventListener`:

- 开监听有三条前提:画布已量到尺寸(`app.physW/physH`,首帧才有,所以 onResume 里
  `post{}` + 1.5s 重试)、`Settings.System.ACCELEROMETER_ROTATION==1`(用户没锁
  系统方向)、`canDetectOrientation()`(设备有姿态传感器)。任一不满足就不注册,
  横屏掌机因此完全不受影响。
- **不主动请求系统旋转**:manifest 已是 `fullSensor`,系统能转就自己转到位。我们
  只做校验 —— 每 700ms 一跳,把传感器判定的物理方向与 `logicalLandscape()`
  (rot90 时取配置的反面)对比,稳定偏离 >1.2s 仍不一致才认定 `sysRotateBroken`,
  之后才动 `app.setRot90()`。阈值不是随手写的:RotationVector 平滑 + 系统转屏动画
  会短暂偏离,判太快会把正常手机误杀。
- 倾角分档带滞回(`classifyLand`:55~125/235~305=横,0~25/155~205/335~360=竖,
  中间地带维持上次),`ORIENTATION_UNKNOWN`(平放)直接丢。
- 只在**播放页 + 全屏**应用 rot90:换画面层要重载媒体,小窗那套排版是竖屏专用。
  进全屏后下一跳自己补正,不需要再转一次设备。
- 用户按「切换方向」= 手动钉死 → `orientAuto=false` 让路;`releaseOrientation()`
  (退出全屏/离开播放页)恢复自动。onPause `stopOrientWatch()` 断传感器。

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
- ⚠ **逐帧滚动的白名单要写全**:`gestures()` 里 `scrollPage` 原本只认视频库/设置
  两页,漏了播放页 → 小窗里拖播放列表时拖动过程中什么都不发生,松手才落到
  `vertical()` 的亮度/音量(竖屏机队列铺满整宽,表现就是"一拖就调亮度")。
  现在小窗播放页落在队列面板上的竖拖由 `dragQueue` 按帧接管。
- 播放列表原来没有独立滚动量(`topI` 由光标反推),所以光改手势没地方写。加了
  `AppState.queueTop`(-1=自动跟随当前集)+ `queueAutoTop/queueVisibleRows/
  queueItemCount`(renderQueuePanel 每帧回写,普通字段不是 state)。`beginQueueDrag()`
  在条目装不满一屏时返回 false → 不接管,松手仍按亮度/音量,掌机老习惯不拆。
  热区标签:整块面板 `"queue"`、行 `"q0"…`,`isQueueTag()` 两种都认。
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

### 8.1 落盘/日志一律挪出主线程(起播慢的根)

起播路径 `playVideo()` → `VlcPlayer.load()` 原本全程在主线程,三处白等闪存:

| 位置 | 原来 | 现在 |
| --- | --- | --- |
| `Vlc.load()` | `probeSize()` 在 `p.play()` **之前**同步跑 `MediaMetadataRetriever.setDataSource` —— 完整开一遍文件(大 MKV 几百 ms~几秒),还跟 VLC 抢同一文件的 I/O,而返回值只喂信息区那行分辨率标签 | 丢 `probeExec` 单线程池,`@Volatile loadGen` 防后台探完盖掉新片的尺寸 |
| `Log.log()` | 每条 `File(p).appendText()` = 开+写+关,在调用线程。起播一次十几条、touch down/up 各一条、长按快进每秒 8 条、心跳 3 秒一条 | `ConcurrentLinkedQueue` + 守护线程批量 `FileWriter(append)`;空转 2s 自收,下次写再拉起。logcat 仍同步打 |
| `Store.save*` | 同步写;`set("volume")` 每步整份重写 settings.json | `enqueue(tag, job)` 同 tag 只留最新一份 + 单线程池执行;`onPause`/`quit()` 里 `Store.flush()`/`Log.flush()` 同步落干净(断电丢设置是母体踩过的坑) |

坑:传进 `saveDb/saveSettings/saveFavs` 的都是**活跃集合**(settings 还会继续改,
缩略图后台线程也会改 `durs`),所以快照必须在调用线程同步做完再丢后台,否则
`ConcurrentModificationException`。`wlock` 罩住"写 tmp+改名",防 flush() 与后台线程
同时写同一个 `.tmp`。`SimpleDateFormat` 不是线程安全的,`stamp()` 里加了锁。

另:改成"启动不自动播"之后,`LibVLC(ctx,args)` + `MediaPlayer(libVLC)` 那笔
(≈dlopen 45MB 原生库,两三百 ms)被推迟到用户按播放那一刻 → 表现为"冷启后第一
部特别慢、后面正常"。现在 `onCreate` 末尾 `decorView.post { app.startPlayer() }`
趁启动页 1.6s 预热(`startPlayer` 自己有 `if (player != null) return`,空操作)。

还剩一条没动、需要真机判:续播时 `pendingSeek` 是在 `Playing` 事件里补一次
`setTime`,等于起播后再 seek 一趟;换成媒体级 `:start-time=<秒>` 可以一遍到位,但
libvlc_new 对认不出的参数是直接拒建实例的(见 6 节),得先确认这固件吃不吃。

## 9. 与母体的功能差异(有意为之)

| 母体 | 安卓 | 原因 |
| --- | --- | --- |
| 设置→屏幕比例(猜板型) | 设置→界面缩放(紧凑/标准/宽松) | 安卓直接拿真实屏幕,不需要猜 |
| 合盖关背光省电 / 霍尔开关 | 移除 | 安卓掌机没有霍尔节点,休眠交给系统 |
| 硬解 = TPlayer / 软解 = libmpv 两套后端 | 一个 libVLC,`hwdec` 切 `:avcodec-hw` | 平台没有对应物 |
| ffmpeg 子进程抽缩略图 | `MediaMetadataRetriever` | 系统硬件路径,零依赖 |
| 长按 MENU 退出 | 视频库首页连按两次 B / 返回键 | 安卓没有等价键 |
| 进度条拖拽(待办) | 已做(触摸必需) | 触摸端没有方向键长按那种手感 |

## 10. 大列表性能(视频多时卡顿的四个因)

实测过一组数字(HiBy M300,640×1280,20 次滑动视频库列表):

| | 帧数 | Jank | 50 分位 | Slow issue draw commands |
| --- | --- | --- | --- | --- |
| 修前 | 429 | 100% | 32ms | 429 |
| 修后 | 430 | 0% | 18ms | 0 |

⚠ **这组对比有混淆因素**:修前那次整屏缩略图都是占位图(磁盘缓存为空,后台 MMR
正在狂抽帧),修后那次缩略图已经生成好了。所以不能把全部提升归给下面的改动。
要定论得先 设置→清空缩略图缓存 再重测冷缓存路径。

四个因(按影响从大到小):

1. **每帧重建全量集合** —— `folderGroups()` 每帧建一个 N 条目的 HashSet,
   `videosOf("__fav__"/"__recent__")` 每帧建一个 N 条目的 HashMap,`videosOf("__all__")`
   每帧整表拷贝。改成版本号缓存(`ver` + `groupsCache` + `listCache` + `pathIdx`)。
2. **缩略图内存缓存"满 60 就 clear 整表"** —— 一屏+预读牵进 60 张后,下一帧把正在
   显示的全丢了 → 长列表滞动时逐帧重解码 JPEG。改 LRU(accessOrder + removeEldestEntry,
   上限 48 张 RGB_565 ≈ 5.4MB)。
3. **渲染路径每帧排缩略图生成任务** —— `videoRow/gridCell/queueRow` 缺图就调
   `library.queueOne(path)`,一屏十几行×60fps。抽一帧要几百 ms,把 CPU 吃光。改成
   `thumbWanted` 每帧收集、`settleThumbs()` 等可见集合稳定 300ms 才排一次队列。
4. **每帧 stat + MD5** —— `loadThumb` 开头 `Cfg.thumbDir.exists()`、`thumbFile` 算
   MD5,都是每行每帧一次。改成 `thumbDirReady()` 一次性 + `fileCache` 按 path+尺寸记。

⚠ `videosOf()` 现在返回**共享缓存列表**,调用处只能读不能改。已核对过全部调用点
(`playVideo` 的 `queue.clear(); queue.addAll(items)` 写的是 queue 不是 items);
但 `playVideo` 里那句 `if (items !== queue)` 的保护现在多了一层含义 —— 万一以后
有人把 `videosOf` 的返回值直接当 queue 用,会把库本身清掉。

另:Python 两端(h700/miyoo)的 `vlibrary.py` 同步加了 1/2/4 三项;第 3 项不需要——
母体本来就是 `_queue_thumbs()` 在光标/翻页时整替队列,而且 `_maybe_thumbs()` 在
播放中直接不抽帧。`_lock` 改成 RLock(`_reindex()` 是持锁被 `scan()` 调的);
自检脚本会直接改 `library.videos` 而不走 scan(),所以加了 `_ensure_idx()` 兜底。

## 11. 启动图标:为什么必须用自适应图标

安卓 8+ 的启动器对**非自适应图标**会先垫一块白色圆角底板再做遮罩(icon
normalization)。旧版 `make_android_icon.py` 刻意把四角做成真透明,那块白底板就
露出来了 —— 用户报的"图标有白框"就是这个。

现在 `make_android_icon.py` 产三套:传统 `ic_launcher.png`(**整幅不透明**,
安卓 8 以下与不吃 adaptive 的启动器兜底)、`ic_launcher_round.png`、以及
`drawable-*/ic_launcher_{background,foreground}.png` + `mipmap-anydpi-v26/*.xml`。

⚠ **两层要由 legacy 观感反推,不能各画各的**(2026-12-21 用户照片:同一 APK 在
安卓 12 那台图形顶满、安卓 13 HiBy M300 上小一圈且底板发脏 —— 前者走 legacy
整图,后者 Launcher3 走 adaptive)。启动器画 adaptive 时画布是 108dp 但**只露
居中 72dp**(overscan = 1.5),外围 1/3 永远被遮罩裁掉;legacy 则是"整张图 = 可见
区"。对齐公式:`zoom = overscan × (1 - 2×legacy留边) = 1.38` = 画布跨过的源图比例。
- 背景层 = 源图**抠掉白色图形后拟合的渐变**(归一化卷积:分 16×16 格求非图形区
  均色,再双三次铺回满幅),按 `zoom` 居中采样、边缘钳位。旧的 `corner_gradient`
  只取四角做双线性,底板与 legacy 背景区 MAE≈30(左下发灰发脏)→ 现在 ≈3.9。
  不能直接拿原图当背景:那样白色图形会在背景里留残影,与前景叠成重影。
- 前景层 = 白色图形缩到画布的 `span/side/zoom ≈ 0.578`,落到 72dp 窗口正好是
  legacy 那套 0.85 观感。旧的 `FG_FILL=0.58` 是拍脑袋值,合成出来只占可见区 0.68。
- 抠图两个坑:① `mark.getbbox()` 会被 `MUMUVIDEO.png` 圆角补色留下的白点带偏
  (包围盒从 0.787 撑到 0.895、中心下移 54px,图形因此被缩小)→ 要用"每行/列至少
  2% 点数"的稳健包围盒;② 必须先按 18% 圆角 mask 把外面那圈排除,补角白点才不会进图。
- 装机自检量法:截图量"圆环 bbox / 底板 bbox",legacy 基准 0.849,修前 0.678 → 修后 0.839。
  探针脚本 `Dev/_scratch/probe/{icon_metrics2,icon_sim_cmp,icon_verify}.py`。

⚠ **各家遮罩/缩放策略赌不完,所以桌面图标做成了可选项**(设置→界面设置→桌面图标:
大图形 / 小图形 / 整图)。机制是 `MAIN/LAUNCHER` 入口不挂在 `MainActivity` 上,而是
挂在三个 `activity-alias`(`LauncherIconFill/Compact/Flat`)上,各自 `android:icon` 指
一套资源,`core/IconStyle.kt` 用 `setComponentEnabledSetting(..., DONT_KILL_APP)` 启用
其中一个。改这块要记着:三个 alias 必须恰好有一个是启用的(否则桌面没入口),
开机 `MainActivity.onCreate` 会按 `settings.icon_style` 对齐一次。
资源侧 `make_android_icon.py` 的 `STYLES` 列了额外两套:`ic_style_compact`(adaptive 前景
只占窗口 0.70,共用 `ic_launcher_background`)、`ic_style_flat`(只出 PNG、不出
`mipmap-anydpi-v26` XML → 启动器当普通位图处理);两套都补了 `mipmap-*/<name>.png`
做 API<26 兜底(minSdk 24)。

⚠ **启动页的 logo 不能用 `R.mipmap.ic_launcher`**:加了 anydpi-v26 之后
`BitmapFactory.decodeResource` 对 adaptive XML 返回 null。
现在 `AppStateBase.splashLogo()` 用 `R.drawable.ic_splash` —— `make_android_icon.py`
另存的 **drawable-nodpi/ic_splash.png(512px)**。不要用 `mipmap/ic_brand`:它按
密度分桶,720×720@240dpi 这台只会拿到 hdpi 的 72px,启动页要画 200 虚拟像素
(=300px),放大 4 倍发糊(2026-12-21 换新图标时发现并改)。

## 12. 自动旋转只在竖屏窗口上生效

`startOrientWatch()`/`evalAutoOrient()` 开头都卡 `app.physW > app.physH` 直接退出。
除了排版考虑,更关键的是防误判:横屏掌机(OEM 把面板钉死在横屏)传感器一变
就会被当成"系统不跟随"而误置 `sysRotateBroken`,把后面手动按钮的行为带歪。

真机现场:HiBy M300 出厂 `accelerometer_rotation=0`(系统自动旋转是关的),
按需求这种情况下**不该自动转**,所以验这一项要先在系统设置里把开关打开。
打开后日志会出 `自动旋转监听已开启 系统开关=开 窗口=640x1280`(已验到这一条;
实际转动设备后的跟随效果尚未验)。

## 13. 真机验证进度(下次接手先看这里)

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

### 2026-12-21 晚十八(新版高清 LOGO + 版本 0.3.3a + 包内 APK 改名)

- 三端换用新高清源图后的安卓侧:`py -3 Dev/tools/make_android_icon.py` 重生成
  各密度 `mipmap-*/ic_launcher{,_round}.png`、`ic_brand.png`、`drawable-*/ic_launcher_{background,foreground}.png`
  与 `drawable-nodpi/ic_splash.png`(512²,启动页用)。方图源 `Dev/tools/MUMUVIDEO.png`
  由新脚本 `Dev/tools/make_logo.py` 从圆角透明图补角生成(不补角 → legacy 漏黑角、
  `corner_gradient` 采到全黑底)。
- 版本:`Cfg.kt` VERSION `0.3.3` → `0.3.3a`,`build.gradle.kts` versionCode 34→35 /
  versionName 0.3.3a。
- 包名:`make_release_android.ps1` 把 zip 内 APK 从 `MuMuVideo.apk` 改为
  `MuMuVideo-Android v<版本>.apk`(用户要求);首行版本同步正则加 `[A-Za-z]?`
  后缀,否则 `v0.3.3a` 会被替成 `v0.3.3aa`。`readme-android.txt` 安装步骤与根
  README 同步。
- 构建:`build_android.ps1 -Type release` BUILD SUCCESSFUL(35s)→
  `MuMuVideo-Android v0.3.3a.zip` 27.13MB(3 条,APK sha256 == `app-release.apk`)。
  APK 本体 53.7MB(arm64 单 ABI、`useLegacyPackaging=false` 所以 .so 存不压缩,
  进 zip 后压到 ~27MB —— 正常,不是回归)。
- 已随 `53af4d0` push 并发布到 GitHub Release `v0.3.3a`(三个 zip 已上传,包内
  APK 名 `MuMuVideo-Android.v0.3.3a.apk` —— GitHub 会把资产名里的空格转成点)。
- ⚠ 本轮未装机验证(安卓真机不在线,adb 只挂着 MIYOO)。
  H700/MIYOO 侧改动见 `video-h700.md` 同日记事。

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

### 2026-12-21 晚(竖屏安卓机:小窗拖列表 / 起播慢 / 自动旋转)

- 用户接了一台**竖屏**安卓机,报两个问题:① 小窗模式下播放列表拖不动,一拖就调亮度;
  ② 有时起播特别慢。追加需求③ 播放时跟传感器自动旋转(系统优先,不行用我们的强制旋转)。
- ① 根因:`Host.kt` `gestures()` 的 `scrollPage` 只列了 LIBRARY/SETTINGS,漏了播放页;
  加上 `renderQueuePanel` 的 `topI` 由光标反推、没有独立滞动量。改动:
  `AppState.queueTop/queueAutoTop/queueVisibleRows/queueItemCount` + `beginQueueDrag()/
  dragQueue()/focusQueue()`;`renderQueuePanel` 每帧回写这三项并登记整块面板热区
  `"queue"`(行 `"q$k"` 在后、优先级仍更高);`gestures()` 新增 `dragQueue` 逐帧接管,
  松手时 `if (dragQueue) Unit` 不再吃第二遍;`pickQueue/playVideo/focusQueue/各方向键
  改 queueSel` 处均复位 `queueTop=-1`。条目不满一屏时 `beginQueueDrag()` 返回 false,
  不接管 → 旧行为(亮度/音量)保留,掌机零回归。
- ② 根因三处主线程 I/O + 一处首次开销,全部改掉(详因见 8.1):
  `Vlc.kt` `probeSize` 进后台池、`Log.kt` 落盘改异步批量、`Store.kt` 写盘改
  同 tag 去重的后台队列、`MainActivity.onCreate` 末尾 post 一次 `startPlayer()` 预热。
  `onPause`/`quit()` 里补 `Store.flush()` + `Log.flush()`。
- ③ `MainActivity` 新增 `orientWatcher/orientAuto/physLand/offSince/orientTick` 与
  `startOrientWatch/stopOrientWatch/systemAutoRotate/classifyLand/logicalLandscape/
  evalAutoOrient`(详见 5.2)。只接竖屏窗口,横屏掌机不进这条路径。
- release 已重编通过(BUILD SUCCESSFUL,`Dev/release/MuMuVideo-Android v0.3.1-release.apk`
  50.7MB)。⚠ **尚未安装、三项均未真机验**:adb 列出一台 `unauthorized`,需要在设备上
  点"允许 USB 调试"后才能 `adb install -r`。验时先看 `adb logcat -s MuMuVideo` 里的
  "自动旋转监听已开启 / 系统未跟随 / 拖列表" 几条。

### 2026-12-21 晚二(用户验收通过 → 图标白框 / 大列表卡顿 / 版本统一 0.3.2)

- 用户反馈上一轮三项**实测没问题**。本轮三件事:桌面图标有白框、视频多时
  列表(视频库 + 播放页队列)非常卡、版本号统一 0.3.2(去掉上一轮加的 a)。
- 图标:根因是安卓 8+ 启动器给非自适应图标垫白色底板,而旧脚本刻意把四角
  做成真透明。重写 `Dev/tools/make_android_icon.py` 产三套资源 + 新增
  `res/mipmap-anydpi-v26/ic_launcher{,_round}.xml`、manifest 补 `roundIcon`。
  连带修了一个坑:启动页 `decodeResource(R.mipmap.ic_launcher)` 在 adaptive XML
  存在时返回 null → 改用同图另存的 `R.mipmap.ic_brand`(见第 11 节)。
- 性能:四个因全部改掉(见第 10 节)。三端同步 —— `VideoLibrary.kt` 与
  `h700/core/vlibrary.py`、`miyoo/core/vlibrary.py`(两文件前 258 行本来完全一致);
  Python 侧 `_lock` 改 RLock、`_ensure_idx()` 兜底自检脚本直接改 `library.videos` 的
  用法,`h700/miyoo ui/app.py` 四处 `library.videos` 线性扫换成 `library.find()`/`_path_idx`,
  rescan 伪操作补 `_reindex()`。`py_compile` 四个文件均通过。
- 版本:`h700/core/config.py`、`miyoo/core/config.py`、`Cfg.kt` 均 `0.3.2`,
  `build.gradle.kts` versionCode 31→32 / versionName `0.3.2`;`Updata.txt` 新增 v0.3.2
  条目;三份 readme 首行、`Dev/tools/README.md` 版本表同步。
- 真机(HiBy M300,安卓 13,640×1280):`v0.3.2 启动` ✓、`libVLC 就绪 0.3s`(预热生效)
  ✓、`自动旋转监听已开启 窗口=640x1280` ✓(前提是我把 `accelerometer_rotation` 置 1;
  这台机出厂是 0,已改,要还原得手动关)、无异常。列表滑动 gfxinfo 从 100% jank/32ms
  到 0% jank/18ms,但**有混淆因素**(修前缩略图缓存为空),详见第 10 节。
- 待做:`Dev/release/MuMuVideo-Android v0.3.1.zip` 还是旧的,本轮未重打发布 zip;
  h700 / miyoo 两端本轮**未部署未实测**。

### 2026-12-21 晚三(打包发布后用户报"没声音 + 没图像" → 画面层 0×0)

- 用户验收图标与列表后报两个问题:设备没声音(我改的)、第一次播放慢;跟进又报
  "没图像"。两个其实是同一个 bug 的两面,详见第 4.1 节第 4 条。
- 真机取证(不靠推断):heartbeat 里 `pos=-0.0 play=false load=true dur=有值`
  = libVLC 已解析媒体但从未进播放态;同时 logcat 有
  `E LibVLC/VideoHelper: Invalid surface size` 若干条;截图则显示画面框位置完全
  正确、但洞里透出来的是 `mu_bg` 砖红 → 表面根本没创建。
- 上一轮我把 `startPlayer()` 预热到 `onCreate`,使"表面还是 0×0"的窗口从 0 拉长
  到 2s,把一直存在的竞态变成必现。
- 我第一版修坏了:在 `bindHost` 里把 `attach()` 也一起挡在 0×0 外面 →
  `attachViews` 没执行 → SurfaceView 根本没被创建 → **有声音没图像**。
  正确边界:`attach()` 无条件做,只挡 `refreshSurfaces()`。
- 还修了一个真 bug:`boxRev` 原来在 Canvas 绘制块里 `++`,**draw 阶段写 snapshot
  state 不会触发其它控件重组** → `PlayerSurface` 永远停在 `size(0,0)`。新增
  `AppState.publishBox()`,改在 `Root` 的 `withFrameNanos` 回调(帧的动画阶段)里
  比对并发布;`boxRev` 改 `private set`;`syncBox()` 不再写状态。
- 看门狗时间戳从 `loadAt` 换成独立的 `startAt` —— `loadAt` 被"起播后补探轨道"
  每 1.5s 重置,复用会让看门狗彻底不触发(日志里一次都没出现)。
- 中途遇到 `mergeDexRelease FAILED` + `classes.dex` 乱码:前面被我取消的构建把
  dex 中间产物写断了。`gradlew :app:mergeDexRelease :app:packageRelease
  --rerun-tasks` 重跑即可(文件删不掉,DeleteFile 不进回收站)。
- 最终实测(HiBy M300):`画面层尺寸 613x345` ✓、`Invalid surface size` **0 次**
  ✓、点队列到 `play=true` 约 **0.7s** ✓、截图有真实视频帧与字幕 ✓。
  桌面截图也确认图标白框已消失。
- 发布包已重打:`MuMuVideo-Android v0.3.2.zip`(3 条目 26.82MB,内 APK 与
  `app-release.apk` SHA256 一致)。仍未提交、未推 GitHub、未建 release(用户选择
  "就停在打包");h700 / miyoo 本轮性能改动依旧**未部署未实测**。
- 设备侧改动:`accelerometer_rotation` 0→1(验自动旋转用)、媒体音量 0→8/15
  (上一轮我按调试规矩压到 0 就是"没声音"的另一半原因,已恢复)。

### 2026-12-21 晚四(全屏控件再点即收)

- 用户报:全屏播放时点屏唤出控件,再点应**立即消失**。原 `fsTap()` 每下都是
  `showCtrl()`(只重置 3.5s 计时),点不掉。
- 改为:控件显示中且正在播 → `hideCtrl()`(新增,`ctrlUntil=0.0` + `fsFocus=-2`);
  其余单击 `showCtrl()`;控件收起时 0.35s 内两下仍是暂停/继续(双击会用 -1.0
  sentinel 吃掉时间戳,免三连击再算双击)。暂停时控件恒显(`!playing || ctrlShown()`),
  不给单点收起 —— 否则暂停时用户就没有控件层可用了。
- 真机验(HiBy M300):日志 `hits=1 → fs-tap`(收起态)→ 再点 `hits=10 → fs-tap`
  (控件已注册 10 个热区),截图 fs_2_tap_show.png 有完整控件层、fs_3_tap_hide.png
  只剩视频+字幕。release 已重打。
- 启动页:**一律落在中间"播放"页 + 小窗 + 不自动播,等用户操作**(用户确认的期望,
  不是要改成视频库)。原来 `restoreState()` 按 `state.json` 的 page 恢复 —— 上次停在
  设置/视频库启动就跑那边去了。现在 `restoreState()` 里 `page = PAGE_PLAYER`
  写死、`fullscreen = false`,其余(队列/断点/分组)照旧恢复,进播放页就能看到
  上次那部片子的封面 + 播放钮。日志文字 `恢复页面=$page` → `启动进播放页`。
  ⚠ 验证时注意:按 HOME 后再 `am start` 只是把后台进程恢复,页面不会重置(正常);
  要验"启动"必须 `am force-stop` 先杀进程。
- 后续修:`fsTap()` 里双击判定必须写在"控件已显示就收起"**之前**。上一版先判
  收起,而双击的第一下已经把控件唤出来,第二下直接掉进收起分支 → 双击暂停失效
  (用户报的)。现在顺序:双击(0.35s) → 播放中且控件显示就收起 → 其余唤出。
  真机验:两下 tap 相隔 48ms → `暂停 @122.5`;隔 1.2s 的两下 → `hits=1→10`
  且 `play=true`(收起不误触双击)。
- **v0.3.2 已发布**:commit `9172ef6` 已推 `origin/main`;GitHub Release
  <https://github.com/sd5212146/MuMu_Video/releases/tag/v0.3.2> 已建(id=489977971,
  非 draft),三个附件上传完且在线 SHA256 与本地一致(`gh_release.ps1` 已改成 v0.3.2)。

### 2026-12-20 安卓五项按键/触摸修复

- ① 连续按 B 不退:手柄 B 走 `dispatchKeyEvent → handleKey → exitRequest()`,第二次只置
  `quitRequested=true`,而只有系统返回键的 `onBackKey()` 会 `finish()` → 提示了也退不掉。
  修:`exitRequest()` 第二次直接 `exitCb?.invoke()`(finish),`dispatchKeyEvent` 里 down 后
  再兜一道 `if (quitRequested) finish()`;顺手修设置首页(`setLevel==0`)按 B 被第一个 if
  直接 return 的问题(改为:库子层/设置深层先退一层,视频库根层/设置根层都走两次确认)。
- ② 小窗按左选不回播放框:`handlePlayer` 小窗分支里 `focusArea=="queue"` 时 ←→ 被拿去
  移动队列光标,没有回头路。按母体 `_nav_focus_win` 重写为 `navFocusWin()`:
  queue LEFT→video、UP 首项越界→video、↑↓ 列表内选片;meta ↑/←→video、右→queue;
  video 右→queue、下→meta、↑/← 提示先进全屏。删掉 WIN_AREAS/focusPrev/focusNext。
- ③ 手柄键位默认改 Switch:`Cfg.DEFAULTS["pad_layout"]=2`、`padSwap` 兜底默认 2;
  老安装的 settings.json 里已存旧默认 0 —— `Store.loadSettings()` 做一次性迁移
  (`pad_default_migrated` 标记,只迁一次,之后手动选回"自动"不再被改)。
- ④ 双击画面暂停难点出:`fsTap()` 里控件显示中第一下就 hideCtrl+清时间戳,双击永远
  凑不成;窗口 0.35s 也太短。改为双击窗口 `FS_DBL_WINDOW=0.55s`;控件显示中的单击
  挂起(fsTapPending)等窗口过期再由 `settleFsTap()`(onFrame 里调)执行收起;
  隐藏时长单击仍立即 showCtrl;双击成功清记录;进出全屏复位状态。
- ⑤ L2/R2 单击有时也切集:两处
  (a) `tapTwice` 双击成功后没清零 → 1s 内再按一下就成"又一次双击";按母体 `_ltrig`
  改成 `trigDouble()`:成功后 `trigAt[key]=0.0`,第一下 toast "双击才切集,再按一次 %s 确认";
  (b) `handleKey()` 把 `*_HOLD` 剥后缀当普通键分发(hold 参数压根没用) → 按住 L2 超 900ms
  松手补送 `L2_HOLD` 被当成又一次 L2 按下。现在 `_HOLD` 直接吃掉(安卓端没有长按动作)。
  另:Pad.onKey 对"已在 held 里又收到 repeatCount==0 的 DOWN"当 repeat(防驱动拆多次 DOWN),
  新增 `Pad.reset()` 在 `onPause` 清按住表。
- release 已构建并 `adb install -r` 到 ROTATE03475441 成功;五项待用户真机复验。

### 2026-12-20 晚(RG Rotate 复验:按两下 A 才播放 / 版本 0.3.2a)

- 用户报:选中视频按 A 无法播放(手点可以)→ 追踪成「需按两下 A 才播放」;还报 L1/R1 无法切页。
- 真机日志还原:小窗→A 进 `enterFullscreen()`(上次影片恢复、loaded=false → 全屏停在“未在播放”
  空页),第二下 A 在空全屏里 `togglePlay()` 才起播(`播放 … 续播=21.6s`)。而空全屏里
  L1/R1 本来就只提示“全屏中 · 按 B 出小窗” → 用户以为“LR 切不了页”。日志里 L1/R1 连续
  7 次切页(`设置→播放→视频库→播放→设置→…`)全成功,按键本体没问题。
- 修:`AppStateBase.handlePlayer` 小窗焦点在 video 按 A / START 改走 `winVideoAction()`:
  `!loaded && video!=null` 先起播(队列空则 playVideo(video),否则 togglePlay,与点缩略图一致);
  已起播再按才 enterFullscreen()。
- 按键实测证实 RG Rotate 是任天堂位序上报(物理 A 发 KEYCODE_BUTTON_B),所以 pad_layout
  默认 Switch(swap) 是对的,不能回退。
- 版本号安卓改 0.3.2a:`Cfg.VERSION`、build.gradle.kts versionName/versionCode 33、
  `Dev/tools/README.md` 与 `readme-android.txt`;产物 `Dev/release/MuMuVideo-Android v0.3.2a-release.apk`。
- 真机验:注入物理 A(KEYCODE_BUTTON_B→swap→A)一次 → heartbeat `page=1 mode=win play=true`,
  不再进空全屏。release 已 `adb install -r` 到 ROTATE03475441 并 force-stop 停在待重启状态。

### 2026-12-20 晚二(全屏播放中 Y = 唤出/收起控件层)

- 用户要求:全屏播放时按 Y 显示 UI,再按关闭,不按过一会自动关闭。
- `AppStateBase.handlePlayer` 全屏播放分支拆开 `A`/`Y`:`A` 仍是暂停/继续,`Y` 改走新增
  `toggleFsCtrl()`(ctrlShown → hideCtrl,否则 showCtrl;不暂停)。自动收起靠原有
  `CTRL_HIDE_AFTER=3.5s` 的 ctrlUntil,不用另加定时。暂停态 Y 仍同 A(执行/继续)。
- 提示条/说明页同步:全屏游戏手柄提示加 `Y 控件`,GuidePage 加 `全屏 Y → 显示 / 收起控件, 不暂停`,
  ANDROID_EN 补“控件 / 全屏 Y / 显示 / 收起控件, 不暂停”词条。
- 真机验:注入 A(起播) → A(全屏) → Y 日志 `全屏控件收起(Y)` → Y 日志 `全屏控件唤出(Y)`,
  heartbeat 全程 `mode=fs play=true`(不暂停)。已重编装 ROTATE03475441 并 force-stop。

### 2026-12-20 晚三(设置页二级/选项页 L1/R1 也切页)

- 用户报:设置页二级菜单按 L1/R1 不切页。母体 `_handle_set_rows`/`_handle_set_options`
  里 L1/R1 都 `_switch_page`,安卓移植时只在 setLevel==0 接了。补上 level 1/2 的
  `L1/R1 -> switchPage(±1)`(切页后 setLevel 保留,回来还在原子页)。
- 顺带修 setLevel==0 手柄提示条的假文案:`←→ 翻页` 改 `L1/R1 切页`(安卓 level0
  LEFT/RIGHT 本来就没实现页翻)。
- 真机验(注入):R1 进设置→A 进分组(level1)→L1 `切页→播放` →R1 `切页→设置`
  →A 进选项(level2)→L1 `切页→播放`,全部成功。已重编装并 force-stop。

### 2026-12-20 晚四(手柄布局与系统「XBOX/NS 风格手柄」开关联动)

- 用户报:掌机系统切到 SWITCH + 软件手柄键位也切 Switch,实际却按 Xbox 工作(双重交换)。
- 逆向固件(拉了 SystemUI.apk + dexdump):安伯尼克 SystemUI `com.ylm.main.module.input.InputMainActivity`
  把系统风格写 `Settings.System.joystick_mode`(0=NS/Switch, 1=XBOX)并经 `sendCMD` 写
  `/sys/bus/platform/devices/singleadc-joypad/remapkey_xbox_switch`(0=NS,1=XBOX,
  另 `remapkey_xbox_switch_bt_tr`/`remapkey_tr_mode` 是扳机类型);内置手柄是
  `singleadc-joypad`(name=retrogame_joypad, vendor=0x484b)。NS 模式下内核已把
  A/B、X/Y 按印字换好(物理 A→BUTTON_A),软件再 swapFace 就反成 Xbox 了。
- 修(Settings.kt + Pad.kt):`Pad.isBuiltinPad(dev)`(vendor 0x484b / 名字含 retrogame_joypad);
  `AppState.sysPadLayout()` 读 `Settings.System.getInt("joystick_mode",-1)`(普通 app 可读);
  `padSwap` 对内置手柄改为「系统风格已知时:只有系统风格≠本设置才补偿交换」:
  设置=Switch ↔ sys==1 才换;设置=Xbox ↔ sys==0 才换;设置=自动 ↔ sys==1(无系统设置时回退 isNintendoDevice)。
  外接蓝牙/USB 手柄不跑内核 remap,不走系统风格。设置项描述/ANDROID_EN 同步;padSwap 变化时打一条
  `手柄布局 dev=… 系统风格=… 设置=… 交换=…` 日志便于核对。
- 真机验:app 内读到 `joystick_mode=0`(日志 系统风格=0);系统 NS + 软件 Switch → 内置手柄不再交换。
  已重编装 ROTATE03475441 并 force-stop。

### 2026-12-20 晚五(手柄键位描述改短 + 安卓 v0.3.2a 打包发布)

- 手柄键位描述改短为“Switch/NS 手柄交换 A/B、X/Y”(ANDROID_EN 同步),重编装。
- 打包发布(用户开 VPN):`make_release_android.ps1` 重打 `MuMuVideo-Android v0.3.2a.zip`
  (3 条目 26.82MB,内 APK sha256 与 app-release.apk 一致);commit `a85e96a` 推 main。
- 同一 tag `v0.3.2a` 已存在(MIYOO):`git tag -f v0.3.2a a85e96a` + 强推 tag;
  `gh_release.ps1` 改成:复用旧 release 时 PATCH 标题/正文(标题→`MuMuVideo v0.3.2a (MIYOO + Android)`)、
  assetGlob→`MuMuVideo-* v0.3.2a.zip`、已存在同名同大小资产跳过/不同则删后重传
  (⚠ GitHub 资产名会把空格换成点:`MuMuVideo-Android.v0.3.2a.zip`,匹配时归一化)。
  Release id=490054464 更新完成:正文含安卓+MIYOO 更新说明与下载表,两附件均 uploaded。
  H700 仍 v0.3.2;Updata.txt 补安卓 v0.3.2a 条目。

### 2026-12-21 晚五(用户报"全屏右边一条红线":Metrics round 少 1px 露出 mu_bg)

- 用户转来拍屏照片:全屏播放时屏幕最右有一条贯穿全高的细红线;本机 720×720@240
  复现不了。根因与修法见 4.2。
- 复现:设备 `wm density 480`(不改 size)重启 App → 起播进全屏,截图最右列 `x=719`
  705 个像素为 `(176,42,42)`=mu_bg;小窗页同样(右列 `(194,98,99)` 抗锯齿混色)。
- 修:
  - `Metrics.kt` `vw/vh` 由 `roundToInt` 改 `ceil`(含 simSize 分支);
  - `Host.kt` `PlayerSurface`:全屏用 `physW/physH`(rot90 交换)精铺,小窗 floor/ceil 外扩。
- 修后验证(720×720@480dpi):小窗/全屏/设置页右列与底行均无红色像素
  (小窗右列=bg `#EFF1F5`,全屏右列=视频黑,底行=进度条轨道 `#1A1D24`+accent);
  `wm density reset` 回 240 回归:画面层 720x720、起播/全屏正常。
- 截图与日志在 `Dev/_scratch/redline/`;设备端测试视频/截图已删、恢复原 density。
- ⚠ 版本号仍 0.3.2a(未升版、未重打发布 zip);新 release APK 已重编并装到 ROTATE03475441。

### 2026-12-21 晚六(全屏露底改黑兜底 + H700/MIYOO 移植健壮性)

- 用户要求:全屏时覆盖不到的部分也应是黑色(不是红);并检查 H700/MIYOO
  以后移植到其他设备时的同类隐患(详见 4.2 与 video-h700.md 会话记录 晚六)。
- 安卓:`AppStateBase` 加 `splashDoneCb`(`skipSplash()` / `onFrame` 到点两处触发一次);
  `MainActivity` hookCallbacks 挂 `applyWindowBgBlack()`(window.setBackgroundDrawable
  ColorDrawable #05060A,幂等 bgBlacked),`onCreate` 里 `if (!app.splash)` 也补一次
  (Activity 重建);colors.xml 注释同步。
- 验证(ROTATE03475441,240dpi):用 `sim_size.txt=480x854` 造一块露底区——启动页
  期间该区 (176,42,42)=mu_bg 红(冷启动过渡照旧),启动页结束后 (5,6,10)=黑 ✓;
  删 sim_size 回归正常;480dpi 全屏回归右列/底行无红色像素;设备已恢复 density 240、
  清理临时文件。截图 `Dev/_scratch/redline/rl_black_*.png` / `rl_final480_fs.png`。
- H700/MIYOO:`_present` 底色本就是 RenderClear 黑;修了 H700 `_present()` stretch
  分支视频层 to_win scale=1 不跟 UI 拉伸的错位;`detect_resolution` 未知板型/兜底改读
  fb(modes 优先、virtual_size 带 0.6~3.2 比例过滤),H700/MIYOO 统一成 `_fb_resolution()`。
  py_compile 通过、无真机回归。
- ⚠ 仍未升版/未重打发布 zip。

### 2026-12-21 晚七(新图标三端上线 + 版本 0.3.3)

- 用户给了新图标源图 `Dev/tools/MUMUVIDEO.png`(1536×1536 RGBA,alpha 全 255;
  红色渐变底 + 白圆环 + "MuMu" 带播放三角),三端换图标并统一版本 0.3.3。
- 图标产物(从源图 LANCZOS 缩):
  - `h700/logo.png` / `miyoo/logo.png` 256×256 RGB(app 内 splash/关于);
  - `Dev/tools/imgs/MuMuVideo.png` 128×128 RGB(H700 启动器图标,与 .sh 同名);
  - `miyoo/icon.png` 72×72 RGBA(MIYOO 启动器,config.json 的 icon/iconsel);
  - Android:`make_android_icon.py` 从 h700/logo.png 重生成 mipmap/drawable/ic_brand;
    新增 **drawable-nodpi/ic_splash.png 512px**(见第 11 节),`splashLogo()` 改读它。
- 版本:`Cfg.kt`、h700/miyoo `config.py`、`build.gradle.kts`(versionCode 34 /
  versionName 0.3.3)均 0.3.3;三 readme 首行、tools/README.md 版本表、Updata.txt
  加 v0.3.3 条、gh_release.ps1(tag v0.3.3 / 三端 title)。
- 真机验证(ROTATE03475441,240dpi):装 `MuMuVideo-Android v0.3.3-release.apk` →
  桌面图标已是新图、启动页新 logo 清晰+v0.3.3、设置页右上 `v0.3.3` ✓。截图
  `Dev/_scratch/redline/v33_splash2.png` / `v33_set.png` / `v33_home.png`。
- 重打三个 zip(均校验 Readme 首行/Updata/图标 sha 与本地一致):
  Android 26.97MB、H700 2.34MB(24条)、MIYOO 38.33MB(20条)。
- ⚠ 未提交、未推 GitHub、未建 release;H700/MIYOO 未部署。

### 2026-12-21 晚八(启动页四周收 2 物理像素黑边 —— 用户定稿)

- 用户提议启动页红色全屏页四周画黑边;1px 试做后用户定 **2px**。
- 安卓 `GuidePage.renderSplash`:渐变后按**物理像素**贴边画四条 `Color.BLACK`
  (`e = 2f/scale`;右/下用 `physW/scale` 定位,不对着 ceil 过的 `vw` 画)。
  真机截图:外圈 2 行/2 列全是 `(0,0,0)`,里侧第 3 行起是渐变红。
- H700/MIYOO 同步:`ui.rect([0, 0, w - 1, h - 1], outline="#000000", width=2)`
  (py_compile 通过,未部署)。
- 三个发布 zip 已按 2px 版重打(Android zip 内 APK == app-release.apk;H700/MIYOO
  zip 内 app.py 含 width=2 已校验;Updata 补了黑边条目)。
  截图 `Dev/_scratch/redline/v33_border2_splash.png`。
- ⚠ 仍未提交、未推 GitHub;H700/MIYOO 未部署。

### 2026-12-21 晚十(LOGO/预览图改圆角矩形 —— 安卓侧)

- 用户要求预览图和 LOGO 做圆角矩形;三端 logo 统一 18% 圆角(透明角)。
  H700 黑屏排查与 H700/MIYOO 侧改动见 `video-h700.md` 晚十。
- `h700/logo.png` / `miyoo/logo.png` 1024 RGBA 圆角(890KB);
  `Dev/tools/imgs/MuMuVideo.png` 128、`miyoo/icon.png` 72 同改圆角 RGBA。
- `make_android_icon.py` 改:`h700/logo.png` 变圆角 RGBA 后不能给
  legacy/background/white_mark 用(四角采样会变透明黑、legacy 漏透明角)→ 新增
  `SQUARE_SRC = Dev/tools/MUMUVIDEO.png`(1536 方图) 给这三层;`ic_splash` 改用
  h700/logo.png(RGBA) resize 512 → 安卓启动页 logo 自动变圆角矩形(透明角透出启动页红渐变)。
  验证 `ic_splash` 角 (0,0,0,0)、`ic_launcher_background` 角 (252,18,16) 红、legacy 不透明。
- 重编 release(51.2MB) + 重打三个 zip(Android 27.06 / H700 3.13 / MIYOO 39.12MB);
  RG Rotate 本轮不在线 → 安卓未安装(APK 已在 zip 里);H700/MIYOO 已部署+md5 校验。

### 2026-12-21 晚十一(安卓缩略图提速:OPTION_CLOSEST_SYNC)

- 用户报"视频多了生成缩略图很慢"(H700 实测单张 1-2s、MIYOO libmpv ~1s;一页 6 张要 6~16s)。
- `VideoLibrary.grabFrame`:`getScaledFrameAtTime/getFrameAtTime` 的 `OPTION_CLOSEST`
  (精确帧:长视频要从上一关键帧解码到目标时间,秒级) → `OPTION_CLOSEST_SYNC`(最近
  关键帧,缩略图够用,预期快一个数量级)。
- ⚠ RG Rotate 未连 adb → **未装机验证**;APK 已重编并进 zip(Android 27.06MB)。
  H700/MIYOO 侧的并发 2 路/预取下一页/keyframes 改动见 video-h700.md 晚十一。

### 2026-12-21 晚十二(视频库顶栏中间「获取缩略图 X/Y」)

- `Widgets.kt topbar` 末尾加 `center: String = ""` 参数 → `textCentered(vw/2, y, center,
  17f, pal.textSub)`(字体同 right)；`LibraryPage.renderLibFolder` 算 center：
  `library.isWorking()` 且目录有缺图时 `tr("获取缩略图 %d/%d", have, rows.size)`。
- `VideoLibrary` 新增 `hasThumb(v)`(只查 thumbFile 存在) 与 `isWorking()`
  (`working.get() || pending 非空`)。
- i18n `ANDROID_EN` 加 `"获取缩略图 %d/%d" → "Loading thumbnails %d/%d"`。
- 已重编 release；RG Rotate 未在线未装(APK 已在 zip 里)。
  H700/MIYOO 侧及验证见 video-h700.md 晚十三。
  （晚十四修订）用户要求只放视频库最外层：进度改到 `renderLibRoot`（全库 have/n），
  `renderLibFolder` 去掉；root 不在生成时把全库缺图塞 `thumbWanted` 驱动后台生成。

### 2026-12-21 晚十三(安卓显示名改 "MuMu Video" + 两台机器图标不一致修好)

- 用户两张照片:左边安卓 12 图标图形顶满、右边安卓 13 图形小一圈。用户明确表态
  **喜欢左边那个** → 以 legacy 整图观感为基准把 adaptive 两层拉齐。
- 测试机(本轮 adb 在线):HiBy **M300**,Android 13 / SDK 33,640×1280 @ 240dpi,
  启动器 `com.android.launcher3/.uioverrides.QuickstepLauncher`(走 adaptive)。
  左边那台安卓 12 未连 adb,只从照片判定它吃的是 legacy 整图。
- 实测定位(截图量"圆环/底板"):Launcher3 渲染出 0.678,本地模拟 adaptive
  (取中心 72/108) 0.677,legacy 整图 0.849 → 确认差异全在两层资源本身。
- `Dev/tools/make_android_icon.py` 重写两层生成(推导与坑见第 11 节):新增
  `rounded_mask / mark_coverage / robust_bbox / plate_fit / sample_zoom`,
  删掉 `corner_gradient`、`white_mark`、`scaled_into`、`FG_FILL`;
  legacy 三套 PNG 字节不变(git 里没 diff),只动 `drawable-*/ic_launcher_{background,foreground}.png`。
- 改名(本轮用户要求**只改安卓**,H700/MIYOO 已回退):`res/values/strings.xml`
  `app_name`、`Cfg.kt APP_NAME`、`I18n.kt` 退出文案 → "MuMu Video"。
  包名 `com.mumu.video`、logcat tag `MuMuVideo`、APK/zip 文件名**不动**(技术标识,
  且 `adb logcat -s MuMuVideo` 这类用法在工具脚本里已写死)。
- 验证:`build_android.ps1 -Type release`(51.3MB) + `adb install -r` → 桌面截图
  ring/plate 0.839(基准 0.849),启动页标题已是 "MuMu Video"。
  对比图 `Dev/_scratch/probe/icon_a13_before_after.png`、
  截图 `scr_a13_home.png`(改前)/`scr_a13_new.png`(改后)/`scr_a13_splash.png`。
- ⚠ 副作用:640 宽四列下 Launcher3 会把标签截成 "MuMu Vi..."(有空格后更早截断),
  启动器行为、应用侧无法干预。
- 用户追加两项(并说“后续测试我来”):
  ① **关于页顶部改成真 LOGO** —— `GuidePage.renderAbout` 原来画的是 `s.icon("film")`
    占位图标,改成 `splashLogo()` + `s.fit(logo, cx-36, y0+22, cx+36, y0+94)`
    (72 虚拟像素,与母体 `_about` 的 `paste(logo,(cx-36,y0+22))` 对齐),解码失败才退回占位图标。
  ② **设置→界面设置→桌面图标** 三选一(大图形/小图形/整图),不再赌兼容。
    实现:桌面入口 MAIN/LAUNCHER 从 `MainActivity` 移到三个 `activity-alias`
    (`LauncherIconFill/Compact/Flat`,各自 `android:icon`),新文件
    `core/IconStyle.kt` 用 `setComponentEnabledSetting(..., DONT_KILL_APP)` 启用一个禁用其余;
    `isEnabled()` 先查有效状态(清单里 enabled=false 时系统返回 DEFAULT,不能直接比),
    已是目标态就不调,避免桌面闪。
    资源:`make_android_icon.py` 新增 `STYLES`,`ic_style_compact` = adaptive 前景缩到
    窗口 0.70(共用 `ic_launcher_background`),`ic_style_flat` = 只出 PNG 不出 anydpi XML
    (启动器当普通位图);两者都补了 `mipmap-*/<name>.png` 做 API<26 兜底(minSdk 24)。
    开机 `MainActivity.onCreate` 调 `app.applyIconStyle()` 对齐一次(APK 升级后 alias
    会回到清单默认)。i18n 条目进 `I18n.kt` 的 `ANDROID_EN`(安卓特有,不动 h700 表)。
- 已重编 release(51.5MB) + `adb install -r`;`pm dump` 能看到三个 alias 都注册了
  MAIN/LAUNCHER,monkey 拉起后 `mCurrentFocus=.../.LauncherIconFill` ✓。其余由用户测。
- 发布:已提交并推 origin/main(`2c93cff` 代码 + `52599fe` README);tag `v0.3.3a`
  **已 force-move** 到 `2c93cff`(上一轮遗留的“Source code 归档不含修复”因此消掉);
  `make_release_android.ps1` 重打安卓包 27.36MB,`gh_release.ps1` 的 `$assetGlob` 改指
  安卓包后重跑 → 旧附件已替换(API 核对:Android 27.36 / H700 3.70 / MIYOO 39.40 MB,
  后两个未动),release 标题与正文(`Dev/_scratch/release_body.md`)一并同步。
  H700 / MIYOO 本轮无改动 → 未重部署、未重打包。
