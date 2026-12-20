#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按键输入:后台线程读 MIYOO Player1 (evdev),归一化后供主循环消费。
MIYOO Flip 355 手柄映射为 Xbox 360 Controller (Vendor=045e Product=028e):
  - 面键 EV_KEY(MIYOO 实测 event5 日志确认: 内核按 Xbox 位置发码, 外壳标 Nintendo 位置):
      A=305(BTN_B) B=304(BTN_A) X=308(BTN_Y) Y=307(BTN_X)
  - 上标肩键数字: LB(L1)=310 RB(R1)=311
  - 下标扳机 L2/R2 为模拟轴(EV_ABS): ABS_Z(2)=LT, ABS_RZ(5)=RT。
    同时保留 BTN_TL2=312 / BTN_TR2=313 作数字回退。
  - 功能键: SELECT=314 START=315 GUIDE(MENU)=316
  - 方向键: EV_ABS code16=HAT_X, code17=HAT_Y, 值 -1/0/+1
  - 摇杆轴 code 0/1/3/4 忽略
  - 盒盖: EV_SW bit1(同设备上报,见 app 中的 hallkey)
注意 value 必须按有符号 __s32 解析(否则 -1 变 4294967295)。"""
import os
import glob
import struct
import threading
import time
import queue

EVENT_FORMAT = 'llHHi'          # 有符号 value
EVENT_SIZE = struct.calcsize(EVENT_FORMAT)  # 24

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3

# EV_KEY 码 -> 逻辑名 (MIYOO Flip event5 实测日志确认)
# Linux 标准码位: BTN_A=304 BTN_B=305 BTN_C=306 BTN_X=307 BTN_Y=308 BTN_Z=309
# 内核按 Xbox 位置发码(下=A 右=B 左=X 上=Y), MIYOO 外壳标 Nintendo 位置(下=B 右=A 上=X 左=Y)
CODE_NAME = {
    305: "A", 304: "B", 308: "X", 307: "Y",
    310: "L1", 311: "R1",
    312: "L2", 313: "R2",
    314: "SELECT", 315: "START", 316: "MENU",
    114: "VOL_DOWN", 115: "VOL_UP",
}
DEBUG_UNKNOWN_KEYS = False    # 开为 True 时打印未映射的 EV_KEY 供探测

HAT_X, HAT_Y = 16, 17
# HAT_Y: +1=下, -1=上 ; HAT_X: +1=右, -1=左
DY = {1: "DOWN", -1: "UP"}
DX = {1: "RIGHT", -1: "LEFT"}

# MIYOO Flip 的 L2/R2 为模拟扳机:ABS_Z(2)/ABS_RZ(5), 无按下时=0, 按下=~255
ABS_L2, ABS_R2 = 2, 5
TRIG_THRESH = 100     # 0-255 域上 >~40% 行程算按下


def find_device():
    """查找 MIYOO 手柄设备(event),通过设备名中 "MIYOO" 识别。"""
    for ev in sorted(glob.glob("/dev/input/event*")):
        p = "/sys/class/input/%s/device/name" % os.path.basename(ev)
        try:
            name = open(p).read().strip().upper()
            if "MIYOO" in name or "XBOX" in name:
                return ev
        except Exception:
            continue
    # 回退: 找支持 EV_KEY+EV_ABS 且有 HAT 的设备
    for ev in sorted(glob.glob("/dev/input/event*")):
        try:
            cap_dir = "/sys/class/input/%s/device/capabilities" % os.path.basename(ev)
            if os.path.exists(os.path.join(cap_dir, "abs")):
                abs_bits = open(os.path.join(cap_dir, "abs")).read().strip()
                # HAT_X=16, HAT_Y=17 需要在位
                if int(abs_bits, 16) & (3 << 16):
                    return ev
        except Exception:
            continue
    return None


def find_vol_device():
    """找带 KEY_VOLUMEUP(115)/VOLUMEDOWN(114) 的设备。MIYOO 的音量键
    不在游戏手柄 event5 上,而在 gpio-keys-polled / adc-keys。capabilities/key
    是多段 64bit 十六进制位图(空格分隔,高位段在前)。
    ⚠ 必须返回 /dev/input/eventN(evdev 字符节点):glob 的是 /sys/class/input/
    event*,直接返回它的话 _run_vol 会 os.open 到 sysfs 目录(读报 EISDIR)
    死循环,播放时按音量键无提示、设置页数值也不同步(2026-12-20 实机定位)。"""
    for d in sorted(glob.glob("/sys/class/input/event*")):
        p = "%s/device/capabilities/key" % d
        try:
            raw = open(p).read().strip()
        except OSError:
            continue
        words = [w for w in raw.split() if w.strip()]
        bits = 0
        for i, w in enumerate(words):
            try:
                bits |= int(w, 16) << (64 * (len(words) - 1 - i))
            except ValueError:
                bits = 0
                break
        if (bits >> 114) & 1 or (bits >> 115) & 1:
            return "/dev/input/" + os.path.basename(d)
    return None


class InputManager:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.q = queue.Queue()
        self.down = set()
        self.device_path = find_device() if enabled else None
        self.vol_path = find_vol_device() if enabled else None
        self._stop = False
        self._thread = None
        self._vol_thread = None
        self.last_raw = None
        self._hat_x = 0
        self._hat_y = 0
        self._trig = {"L2": False, "R2": False}   # 模拟扳机上一个帧是否处于按下
        self.down_at = {}          # 按键 -> 按下时刻(用于长按)
        self.hold_ms = 900         # 超过此值视为长按,抬起时额外发 *_HOLD
        if enabled and not self.device_path:
            print("[input] MIYOO Player1 not found")
        elif enabled:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            # 音量键在另一个设备:单独起线程读(不影响手柄主循环)
            if self.vol_path and self.vol_path != self.device_path:
                self._vol_thread = threading.Thread(target=self._run_vol,
                                                    daemon=True)
                self._vol_thread.start()

    def _run(self):
        while not self._stop:
            fd = None
            try:
                fd = os.open(self.device_path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
                while not self._stop:
                    try:
                        data = os.read(fd, EVENT_SIZE * 128)
                    except BlockingIOError:
                        time.sleep(0.004)
                        continue
                    except OSError:
                        break
                    if not data:
                        time.sleep(0.004)
                        continue
                    n = len(data) - (len(data) % EVENT_SIZE)
                    for i in range(0, n, EVENT_SIZE):
                        try:
                            self._handle(data[i:i + EVENT_SIZE])
                        except Exception:
                            continue
            except Exception as e:
                print("[input] thread recover:", e)
            finally:
                if fd is not None:
                    try:
                        os.close(fd)
                    except Exception:
                        pass
            time.sleep(0.05)

    def _run_vol(self):
        """专读音量键设备(gpio-keys-polled / adc-keys)。它们不在手柄
        event5 上,不单独读就“调了没反应”。只关心 EV_KEY 114/115 的按下。"""
        while not self._stop:
            fd = None
            try:
                fd = os.open(self.vol_path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
                while not self._stop:
                    try:
                        data = os.read(fd, EVENT_SIZE * 64)
                    except BlockingIOError:
                        time.sleep(0.01)
                        continue
                    except OSError:
                        break
                    if not data:
                        time.sleep(0.01)
                        continue
                    n = len(data) - (len(data) % EVENT_SIZE)
                    for i in range(0, n, EVENT_SIZE):
                        try:
                            _s, _u, etype, code, value = struct.unpack(
                                EVENT_FORMAT, data[i:i + EVENT_SIZE])
                        except struct.error:
                            continue
                        if etype == EV_KEY and value == 1:
                            if code == 115:
                                self.q.put("VOL_UP")
                            elif code == 114:
                                self.q.put("VOL_DOWN")
            except Exception as e:
                print("[input] vol thread recover:", e)
            finally:
                if fd is not None:
                    try:
                        os.close(fd)
                    except Exception:
                        pass
            time.sleep(0.05)

    def _handle(self, event):
        try:
            _s, _u, etype, code, value = struct.unpack(EVENT_FORMAT, event)
        except struct.error:
            return
        self.last_raw = (etype, code, value)
        if etype == EV_KEY:
            name = CODE_NAME.get(code)
            if not name:
                if DEBUG_UNKNOWN_KEYS and value in (1, 0):
                    print("[input] unmapped EV_KEY code=%d value=%d" % (code, value))
                return
            if value == 1:            # 按下(忽略 0 抬起 / 2 重复)
                self.down.add(name)
                self.down_at[name] = time.time()
                self.q.put(name)
            elif value == 0:
                self.down.discard(name)
                t0 = self.down_at.pop(name, None)
                if t0 is not None and (time.time() - t0) * 1000 >= self.hold_ms:
                    self.q.put(name + "_HOLD")
        elif etype == EV_ABS:
            if code == HAT_Y:
                if value == self._hat_y:
                    return
                self._hat_y = value
                d = DY.get(value)
                if d:
                    self.q.put(d)
            elif code == HAT_X:
                if value == self._hat_x:
                    return
                self._hat_x = value
                d = DX.get(value)
                if d:
                    self.q.put(d)
            elif code in (ABS_L2, ABS_R2):
                # MIYOO L2/R2 为模拟轴 → 上升沿发一次同名事件
                name = "L2" if code == ABS_L2 else "R2"
                pressed = value >= TRIG_THRESH
                if pressed and not self._trig[name]:
                    self._trig[name] = True
                    self.down.add(name)
                    self.down_at[name] = time.time()
                    self.q.put(name)
                elif not pressed and self._trig[name]:
                    self._trig[name] = False
                    self.down.discard(name)
                    t0 = self.down_at.pop(name, None)
                    if t0 is not None and (time.time() - t0) * 1000 >= self.hold_ms:
                        self.q.put(name + "_HOLD")
            # 摇杆 code 0/1/3/4 忽略

    def drain(self):
        events = []
        try:
            while True:
                events.append(self.q.get_nowait())
                if len(events) > 48:
                    break
        except queue.Empty:
            pass
        return events

    def is_down(self, name):
        return name in self.down

    def held_dir(self):
        """当前按住的十字键方向("LEFT"/"RIGHT"/"UP"/"DOWN")或 None。
        方向键是 HAT,只在变化时发一次事件,回中不发 → 主循环靠
        这个轮询判断是否仍按住(长按加速快进用)。优先左右轴。"""
        if self._hat_x == 1:
            return "RIGHT"
        if self._hat_x == -1:
            return "LEFT"
        if self._hat_y == 1:
            return "DOWN"
        if self._hat_y == -1:
            return "UP"
        return None

    def stop(self):
        self._stop = True
