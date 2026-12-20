#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 gradle 日志里的 kotlin 编译错误抽成短行,方便在终端里一次看全。

用法: python Dev/tools/read_build_err.py [Dev/_scratch/logs/build_android.txt]
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))          # Dev/tools
DEFAULT = os.path.join(os.path.dirname(HERE), "_scratch", "logs", "build_android.txt")
path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
PRE = "file:///E:/Program/MuMuVideo-Open/android/app/src/main/kotlin/com/mumu/video/"

with open(path, "rb") as f:
    raw = f.read()
# Tee-Object 在 PS 5.1 下默认写 UTF-16LE
if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
    t = raw.decode("utf-16", errors="ignore")
else:
    t = raw.decode("utf-8", errors="ignore")

lines = t.split("\n")
buf = []
for ln in lines:
    tt = ln.rstrip()
    if tt.startswith("e: ") or tt.startswith("w: "):
        buf.append(tt)
    elif buf and not tt.startswith("> ") and not tt.startswith("Task"):
        buf[-1] += " " + tt.strip()
out = []
for b in buf:
    s = b[3:].strip()
    if s.startswith("file:///"):
        s = s[len("file:///"):]
    s = s.replace("E:/Program/MuMuVideo-Open/android/app/src/main/kotlin/com/mumu/video/", "")
    s = s.replace("/main/kotlin/com/mumu/video/", "")
    if s not in out:
        out.append(s)
print("错误/警告 %d 条" % len(out))
# 再扫一类:被 PowerShell 拆行后只剩 "xxx.kt:12:5 msg" 的行
for ln in lines:
    tt = ln.strip()
    if ".kt:" in tt and not any(tt in o for o in out):
        print(" -", tt[:220])
for o in out[:120]:
    print(" -", o[:220])
