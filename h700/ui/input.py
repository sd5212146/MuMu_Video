#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按键输入:后台线程读 ANBERNIC-keys(evdev),归一化后供主循环消费。
实测 RG34xxSP:
  - 面键/肩键为 EV_KEY(type=1): A304 B305 Y306 X307 L1 308 R1 310? 见 CODE_NAME
  - 方向键为 EV_ABS(type=3): code16=HAT_X, code17=HAT_Y, 值 -1/0/+1
  - 摇杆为 EV_ABS code 0..5,忽略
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

# EV_KEY 码 -> 逻辑名(采用系统内 img_browser 已验证的映射)
# 音量键以 Linux input-event-codes 为准: 114=KEY_VOLUMEDOWN, 115=KEY_VOLUMEUP
CODE_NAME = {
    304: "A", 305: "B", 306: "Y", 307: "X",
    308: "L1", 309: "R1",
    314: "L2", 315: "R2",
    310: "SELECT", 311: "START", 312: "MENU",
    114: "VOL_DOWN", 115: "VOL_UP",
}

HAT_X, HAT_Y = 16, 17
# HAT_Y: +1=下, -1=上 ; HAT_X: +1=右, -1=左
DY = {1: "DOWN", -1: "UP"}
DX = {1: "RIGHT", -1: "LEFT"}


def find_device():
    for ev in sorted(glob.glob("/dev/input/event*")):
        p = "/sys/class/input/%s/device/name" % os.path.basename(ev)
        try:
            if "ANBERNIC" in open(p).read().strip().upper():
                return ev
        except Exception:
            continue
    return None


class InputManager:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.q = queue.Queue()
        self.down = set()
        self.device_path = find_device() if enabled else None
        self._stop = False
        self._thread = None
        self.last_raw = None
        self._hat_x = 0
        self._hat_y = 0
        self.down_at = {}          # 按键 -> 按下时刻(用于长按)
        self.hold_ms = 900         # 超过此值视为长按,抬起时额外发 *_HOLD
        if enabled and not self.device_path:
            print("[input] ANBERNIC-keys not found")
        elif enabled:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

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

    def _handle(self, event):
        try:
            _s, _u, etype, code, value = struct.unpack(EVENT_FORMAT, event)
        except struct.error:
            return
        self.last_raw = (etype, code, value)
        if etype == EV_KEY:
            name = CODE_NAME.get(code)
            if not name:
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
            # 摇杆 code 0..5 忽略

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
