#!/usr/bin/env python3
"""Audit Switch i18n coverage: list Chinese literals in main.c missing from i18n.c.

main.c stores Chinese as \\uXXXX escapes inside string literals. This script
decodes them, collects every literal that contains CJK characters, and checks
whether it exists as a key in i18n.c. Missing keys are printed (with line
numbers) so they can be added to gen_switch_i18n.py EXTRA.

Usage: C:\\python-3.13.3\\python.exe Dev/tools/audit_switch_i18n.py
"""
import io
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MAIN = os.path.join(ROOT, "switch", "source", "main.c")
I18N = os.path.join(ROOT, "switch", "source", "i18n.c")

lit_re = re.compile(r'"((?:\\.|[^"\\])*)"')
u_re = re.compile(r'\\u([0-9a-fA-F]{4})')


def decode(s):
    out = []
    i = 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s):
            c = s[i + 1]
            if c == 'u' and i + 5 < len(s):
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            if c == 'U' and i + 9 < len(s):
                out.append(chr(int(s[i + 2:i + 10], 16)))
                i += 10
                continue
            if c == 'n':
                out.append('\n'); i += 2; continue
            if c == 't':
                out.append('\t'); i += 2; continue
            if c in '\\"':
                out.append(c); i += 2; continue
            if c == 'x':
                j = i + 2
                hx = ''
                while j < len(s) and len(hx) < 2 and s[j] in '0123456789abcdefABCDEF':
                    hx += s[j]; j += 1
                out.append(chr(int(hx, 16)))
                i = j
                continue
        out.append(s[i])
        i += 1
    return ''.join(out)


def has_cjk(s):
    for ch in s:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF:
            return True
    return False


def main():
    keys = set()
    src = io.open(I18N, encoding="utf-8").read()
    for m in lit_re.finditer(src):
        keys.add(decode(m.group(1)))
    lines = io.open(MAIN, encoding="utf-8").read().split('\n')
    missing = {}
    for ln, line in enumerate(lines, 1):
        code = line.split('//')[0]
        for m in lit_re.finditer(code):
            t = decode(m.group(1))
            if not has_cjk(t):
                continue
            if t not in keys:
                missing.setdefault(t, []).append(ln)
    print("table keys: %d, missing literals: %d" % (len(keys), len(missing)))
    for t, lns in sorted(missing.items(), key=lambda kv: kv[1][0]):
        print("%5d  %s" % (lns[0], t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
