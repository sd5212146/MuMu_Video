# TIPS：MIYOO 版「音量 0 档插耳机有电流声」修法（照这份自己改）

> 来源：MuMuPlayer-Open（音乐版）2026-12-22 全流程排查 + 真机验证后的成品方案。
> 结论、踩过的坑、可直接粘贴的代码都在下面；改完自测方法见最后一节。
> 不要把这个文件放进 `miyoo/` 目录（`deploy_video_miyoo.ps1` 会把 `miyoo/` 顶层东西全推到设备）。

---

## 0. 一句话

MIYOO 上按到 0 档时，系统守护进程 **keymon 不是把音量压到 0，而是执行 `amixer cset numid=2 0`
把 `Playback Path` 整个切成 OFF**。通道一断，耳机线浮空 → 吱吱的电流声。
**修法：插着耳机时发现通路是 OFF，就先让播放器静音、再把通路写回 HP(3)；
没插耳机（外放）时什么都别动——外放本来就没这毛病。**
耳机在不在靠读一个 GPIO（`gpio150`，0=插着）判断，不走内核标准接口。

---

## 1. 为什么只有耳机有、外放没有（设备实测，6 组 A/B，人耳判定）

| 状态                                         | 耳机里有噪声？                                              |
| -------------------------------------------- | ----------------------------------------------------------- |
| Playback Path = OFF + 播放器静音（无数据流） | **有**                                                |
| Playback Path = OFF + 关 Headphone Switch    | **有**                                                |
| Playback Path = OFF + 喇叭/耳机两个开关全断  | **有**                                                |
| Playback Path = HP(3) + SPK Volume=0         | **无（干净）**                                        |
| Playback Path = SPK(2) + SPK Volume=0        | 无（但**外放其实还在很轻地放歌**，说明 0 增益≠静音） |

= 噪声跟「有没有声音、开关通不通」无关，**就是通道被切掉（OFF）这个状态本身**。
外放接的也是 SPK 路，但外放听不见这个噪声 → 所以外放侧保持 keymon 原样（OFF=真静音）是对的，
**千万别对外放也去「保持通路开着」**（会变成 0 档漏音，用户实测表现为音量往上跳一下）。

---

## 2. 本机硬件/系统事实（照抄，不用再探）

```
ALSA card0 = rockchip-rk817（amixer contents 全部控制）：
  numid=2  Playback Path   ENUM  0=OFF 1=RCV 2=SPK 3=HP 4=HP_NO_MIC 5=BT 6=SPK_HP 7~10=RING_*
  numid=5  SPK Volume      INT   0-100（唯一音量控制，没有独立耳机音量）
  numid=6  Headphone Switch BOOL      numid=7  Speaker Switch BOOL
  numid=3 Capture MIC Path / numid=8 Main Mic Switch / numid=9 Headset Mic Switch
  numid=1 I2STDM Digital Loopback    / numid=4 Resume Path
```

- `amixer cset name='Playback Path' 3` **按控制名写可行**（不必写死 numid）。
- ⚠ 越界值会被 amixer **静默截断**成最大项：`cset name='Playback Path' 99` → 变成 10（RING_SPK_HP）。
  只传已知合法档位（2 / 3 / 0）。
- ⚠ `amixer contents` 里 ENUMERATED 控制的 `: values=N` **不在控制头下面三行内**
  （`Playback Path` 要跨过 11 行 `; Item #n '...'`）。按 INTEGER 那种「看后三行」的解析永远拿不到值。
- keymon 在 0 档：`amixer cset numid=5 0` + `amixer cset numid=2 0` + `touch /tmp/volume_zero`；
  非 0 档它会写 `numid=2 3`（耳机）或 `numid=2 2`（喇叭）。
- **耳机插入检测（重要）**：内核那套（extcon/input 开关事件）在这台机器上是空跑的
  —— 插拔时 extcon 恒 0、6 个 `/dev/input/event*` 一个事件都没有。
  真正信号是已经 exported 的 GPIO：**`/sys/class/gpio/gpio150/value`，0=耳机插着、1=拔出**。
  来源：dts `pinctrl/headphone/hp-det/rockchip,pins` = 大端 u32 `<bank=4, pin=22, func=0, cfg>`，
  本 SoC 每组 gpio base=bank*32 → 4*32+22 = 150。
  ⚠ 第二项是**裸的 pin 号(22)**，不是 `(pin<<8)|func`；别用 `od -tu4` 看（会按小端误读）。
  厂商的 MainUI/keymon 就是自己轮询这个脚、然后 `amixer cset numid=2 ...` 改通路的。

---

## 3. 要改的文件只有两个

### 3.1 `miyoo/core/vplayer.py`：给 LibmpvPlayer 加一个带返回值的静音接口

在 `set_volume` 附近加（`_set()` 用的是 `mpv_set_property_string`，flag 属性接受 "yes"/"no"，
返回值 `>=0` 表示写成功）：

```python
    def set_mute(self, val):
        """静音开关（与 volume 独立）。返回是否真的写进去 —— 调用方要拿它决定
        能不能接着去开 ALSA 通路（写失败还开通路 = 漏音）。"""
        return self._set("mute", "yes" if val else "no") >= 0
```

### 3.2 `miyoo/ui/app.py`

**(a) 模块级小工具**（放 `App` 类外面、靠近文件顶部其它 helper 都行）：

```python
# ---- 0 档耳机电流声对策（MIYOO 实测，详见 Dev/notes/tips-miyoo-0档耳机电流声.md）----
HP_DET_PINS = "/sys/firmware/devicetree/base/pinctrl/headphone/hp-det/rockchip,pins"


def _amixer_block_value(lines, start):
    """取 lines[start]（`numid=` 控制头行）所属那一段的 `: values=N`。
    要跨过 ENUMERATED 的一串 `; Item #n '...'`，扫到下一个 numid= 为止。"""
    for s in lines[start + 1:]:
        st = s.strip()
        if st.startswith("numid="):
            break
        if st.startswith(": values="):
            try:
                return int(st[len(": values="):].split(",")[0])
            except ValueError:
                return None
    return None


def _find_hp_det_node():
    """找耳机检测脚的 sysfs 读数节点（本机 = /sys/class/gpio/gpio150/value），找不到 None。
    只读已经 export 好的节点，不自己写 export（免留副作用）。"""
    try:
        with open(HP_DET_PINS, "rb") as f:
            raw = f.read()
        if len(raw) < 8:
            return None
        base = int.from_bytes(raw[0:4], "big") * 32      # bank
        second = int.from_bytes(raw[4:8], "big")         # pin（本机=22）
        for cand in (second, second >> 8):
            node = "/sys/class/gpio/gpio%d/value" % (base + cand)
            if cand and os.path.exists(node):
                return node
    except OSError:
        pass
    return None


def _hp_det_in(node):
    """读检测脚：True=耳机插着 False=没插 None=读不到。极性：电平 0 才代表插着。"""
    try:
        with open(node) as f:
            v = f.read().strip()
    except OSError:
        return None
    return True if v == "0" else (False if v == "1" else None)
```

**(b) `App.__init__`**（挨着 `self._state_t = 0.0` 那一片加）：

```python
        # 0 档耳机电流声对策状态
        self._hpdet_node = _find_hp_det_node()
        self._zero_fix = False       # 正在用「播放器静音 + 通路保持」替代系统的关通道
        self._path_t = 0.0           # 上次核对通路的时刻
        self._path_due = 0.0         # 按键后要求提前核对一次的时刻
```

创建播放器那段（`ok, info = self.player.start(audio=True)`，成功分支里）补一句：

```python
            else:
                self._apply_zero_mute()
```

**(c) `App` 里加这几个方法**（放在 `change_volume` 附近即可）：

```python
    # ---- 0 档耳机电流声对策（MIYOO；外放不动）----
    PATH_CTRL_NAME = "Playback Path"
    PATH_OFF = 0
    PATH_SPEAKER = 2
    PATH_HEADPHONE = 3
    PATH_POLL_T = 2.0

    def _amixer_set(self, name, value):
        """按控制名写 ALSA（本机 root 可写）。只允许传已知合法档位。"""
        try:
            import subprocess
            r = subprocess.run(["amixer", "cset", "name='%s'" % name, str(value)],
                               capture_output=True, text=True, timeout=3)
            return r.returncode == 0
        except Exception as e:
            logger.error("写 ALSA 控制失败", e)
            return False

    def _read_playback_path(self):
        """读 ALSA 的 Playback Path（0=OFF 2=喇叭 3=耳机）。读不到 None。"""
        try:
            import subprocess
            out = subprocess.run(["amixer", "contents"], capture_output=True,
                                 text=True, timeout=3).stdout
        except Exception as e:
            logger.error("读 ALSA 通路失败", e)
            return None
        lines = out.splitlines()
        for i, ln in enumerate(lines):
            if not ln.startswith("numid="):
                continue
            if self.PATH_CTRL_NAME in ln or ln.startswith("numid=2,"):
                return _amixer_block_value(lines, i)
        return None

    def _apply_zero_mute(self):
        """libmpv 是新进程时（启动 / 待机唤醒重建）把静音状态补回去。"""
        if self._zero_fix and self.player:
            self.player.set_mute(True)

    def _fix_zero_output(self, path):
        """发现「耳机插着 + 通路被 keymon 关成 OFF」就接管：
        先让播放器静音、再把通路写回 HP（3）。其它情况什么都不动（外放交给系统）。
        顺序不能反 —— 「通路开着 + SPK Volume=0」并不静音，先开通路会漏出一小下声音。"""
        if path is None or not self.use_player or config.OFFSCREEN:
            return
        in_hp = _hp_det_in(self._hpdet_node) if self._hpdet_node else None
        if path != self.PATH_OFF:
            if self._zero_fix:                 # 通路已被系统恢复 → 解除我们的静音
                self._zero_fix = False
                if self.player:
                    self.player.set_mute(False)
                logger.log("通路恢复 → 解除静音")
            return
        if in_hp is False:                     # 没插耳机：外放本来没毛病，别接管
            if self._zero_fix:                 # 之前接管过（比如刚拔了耳机）→ 交回系统真静音
                _ = self._amixer_set(self.PATH_CTRL_NAME, self.PATH_OFF)
                self._zero_fix = False
                if self.player:
                    self.player.set_mute(False)
                logger.log("0 档且没插耳机 → 交回系统静音")
            return
        if in_hp is None:                      # 检测脚读不到：不敢乱开，保持系统原样
            if not self._hpdet_warned:
                self._hpdet_warned = True
                logger.log("找不到耳机检测脚，0 档电流声对策跳过")
            return
        # 插着耳机 + 通路 OFF：先静音，再开通路
        if not self._zero_fix:
            if self.player and not self.player.set_mute(True):
                logger.log("0 档:静音没写进去，本轮不动通路（否则会漏音）")
                return
            self._zero_fix = True
            logger.log("0 档 → 播放器静音 + 通路保持（消电流声）")
        if self._amixer_set(self.PATH_CTRL_NAME, self.PATH_HEADPHONE):
            logger.log("通路被系统关成 OFF(0 档) → 恢复为 HP(3)")

    def _watch_output(self, now):
        """定期核对通路。不能只在音量键后读：启动器里改音量、待机前后重置、漏收按键
        都会让 0 档出现而不经过 change_volume。"""
        if not self.use_player or config.OFFSCREEN:
            return
        due = bool(self._path_due) and now >= self._path_due
        if not due and now - self._path_t < self.PATH_POLL_T:
            return
        self._path_due = 0.0
        self._path_t = now
        self._fix_zero_output(self._read_playback_path())
```

> `_hpdet_warned` 这个「只提示一次」的小字段自己记得在 `__init__` 里初始化为 `False`。

**(d) 挂接点（4 处，缺一不可）**

| 位置                                                        | 加什么                                  | 为什么                                                                              |
| ----------------------------------------------------------- | --------------------------------------- | ----------------------------------------------------------------------------------- |
| `change_volume()` 末尾                                    | `self._path_due = time.time() + 0.25` | 按键后 0.25s 复读一次（给 keymon 写完的时间）；**不要按键瞬间就写**（见坑 2） |
| `_tick()` 里（任意位置，如帧率统计那段下面）              | `self._watch_output(now)`             | 每 2 秒兜底核对一次                                                                 |
| `_after_standby()` 里 `player.start(audio=True)` 成功后 | `self._apply_zero_mute()`             | 唤醒重建 libmpv 后它忘了自己的 mute                                                 |
| `_SHIFT_T` 元组                                           | 加 `"_path_t", "_path_due"`           | 待机醒来后墙钟字段要整体后移，不然会被当成过期/没过期乱读                           |

---

## 4. 三个真机踩过的坑（照着抄就别再踩）

1. **顺序：先静音，再开通路。** 反过来会漏出「一小下声音」（本质是「通路开 + 增益 0」并不静音），
   用户听到的是「从 4% 按到 0% 音量往上跳一下」。另外 `set_mute()` 返回 False 时**不要**去开通路。
2. **别在按键瞬间抢写通路。** keymon 收到同一个音量键也会写一次 `numid=2 0`；
   两次「关→开」切换 = 两声「刺啦」。只做 0.25s 后的核对 + 2s 轮询就够。
3. **外放一律别管。** 只有「耳机插着」才接管；否则要恢复、甚至要把之前留下的「通路开着」写回 OFF。
   用户原话：「外放原本是正常的，你就不用管他太多」。

（外加 2 条解析/写入的坑见上面第 2 节：ENUM 值跨 Item 行、越界被截断。）

---

## 5. 视频版和音乐版的一个差别（别照错条件）

- 音乐版是「机身音量键只跟随系统 ALSA（App 自己不动 mpv 音量）」，所以触发条件写成「ALSA 音量为 0」。
- 视频版是 **App 自己用 `change_volume()` 改 mpv 音量（界面只显示 0–100 百分比，
  内部映射到 0–130，步进 5；换算见 `core/config.py` 的 `vol_to_engine()`）**，
  同时 keymon 也在改 ALSA（它有自己的阶梯）——**两套阶梯各走各的**。
  所以视频版的触发条件直接看 **`Playback Path == OFF`** 就行（= keymon 的档位到 0 了），
  不要拿 App 显示的 `settings["volume"]` 当依据。
- 顺带说明（不是这次要改的）：视频版 0 档时 `settings["volume"]==0` 时 mpv 本来就是静音，
  但 keymon 可能更早或更晚到它自己的 0；本 TIPS 只负责「通路 OFF 就接住 + 静音」。

---

## 6. 自测建议（可选，但推荐）

设备上手动验证：

1. 耳机插着 → 播放 → 音量按到 0 档（按到系统通路被关的那一档）→ 应无持续电流声；
   按一下回去 → 声音正常回来。
2. 拔掉耳机 → 按到 0 档 → 应与改前完全一样（真静音，没有漏音、不往上跳）。

自检脚本 `Dev/tools/check_video_miyoo.sh` 里可加（模仿音乐版 check_miyoo.sh 的写法）：

- 临时文件冒充 gpio 值（`/tmp/mu_test_hpval` 写 `"0\n"` / `"1\n"`），
  monkeypatch `app._amixer_set` 记录写入、`app.player` 用假对象记 `mute`；
- 断言：
  - 插着(`"0"`) + path=OFF → 写 `(Playback Path, 3)` 且 mute=True；
  - 没插(`"1"`) + path=OFF → 什么都不写、不静音；
  - 没插但上一轮遗留 `_zero_fix=True` → 写 `(Playback Path, 0)` 且解除静音；
  - `set_mute` 返回 False 时不得写通路；
  - 真机事实断言：`_find_hp_det_node()` 非空且 `_hp_det_in(node) in (True, False)`。
- ⚠ 离屏自检时 `config.OFFSCREEN` 为真，上面 `_watch_output/_fix_zero_output` 会早退；
  断言里直接把 `app._zero_fix` / `app._hpdet_node` 置好、并绕开 `OFFSCREEN` 判断（如临时把
  `appmod.config.OFFSCREEN=False` 或不要在该函数里判断 `OFFSCREEN`，改由 `use_player` 的门控）。

版本号：改完记得按约定把 `miyoo/core/config.py` 的 `VERSION` 加字母后缀（如 `0.3.2a`）并部署自检。

---

## 7. 对照参考（都在 `e:\Program\MuMuPlayer-Open`）

| 内容               | 位置                                                                                                                                                                                                                      |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 最终实现的代码     | `miyoo/ui/app.py` 的 `_amixer_block_value / _find_hp_det_node / _hp_det_in / _read_mixer / _amixer_set / _zero_target_path / _fix_zero_output / _apply_zero_mute / _watch_output`、`miyoo/core/player.py: set_mute` |
| 设备事实与实测记录 | `Dev/notes/device-miyoo.md` 「音频输出通路 / 耳机（2026-12-22 实测）」                                                                                                                                                  |
| 整个过程与坑 42~46 | `Dev/notes/music-miyoo.md` 「2026-12-22(0 档耳机电流声 …)」                                                                                                                                                            |
| 自检断言写法       | `Dev/tools/check_miyoo.sh` 里「0 档通路对策」「耳机检测脚 OK」两段                                                                                                                                                      |


## 8. 视频版已落地（2026-12-22，`e:\Program\MuMuVideo-Open\miyoo\`，已部署）

- `miyoo/core/vplayer.py`：`set_mute(val)` 按本文件 3.1 照抄。
- 读通路改用 `amixer cget name='Playback Path'`（不是 `contents`）：两者耗时相同（实测 11.5 / 11.8 ms），但 `contents` 首行是 BOOL 控制（`: values=on`），简单解析会读错；cget 只印一个控制，`: values=` 就是结果。
- `_fix_zero_output` 多一道门：播放器不在（`not player.alive()`）时不动通路——静音无从保证，开通路只会漏音。
- 自检：`Dev/tools/check_video_miyoo.sh` 的 `== 5b) 0 档通路对策 ==`（6 组断言 + 真机检测脚/读数 + 挂接点源码校 + `_amixer_set` 打桩，不写设备）。整支自检 VERDICT: PASS。
- 机器实况（2026-12-22）：`/sys/class/gpio/gpio150/value` = 0（耳机插着），`Playback Path` = 3(HP)，`SPK Volume` = 28。
