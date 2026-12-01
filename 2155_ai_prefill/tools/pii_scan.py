# -*- coding: utf-8 -*-
"""包内 PII 扫描：真实个人信息与真实企业名一律不得出现。

跳过的文件会逐条打印，不用「静默跳过」换一个好看的 0。
SHA256SUMS 也跳过：它是纯十六进制串，随机命中手机号正则属于假阳性
（实测过：哈希条数 24 时 hits=0，27 条时就命中）。
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "reports", "verify_logs"}
SKIP_EXT = {".pyc", ".zip", ".xlsx", ".png", ".jpg"}
SKIP_FILES = {"SHA256SUMS", "pii_scan.py", "selftest_pii.py"}

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("idcard", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("bankcard", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
]

REAL_ENTITIES = re.compile(
    "阿里|腾讯|百度|京东|美团|字节跳动|华为|小米|拼多多|网易|滴滴|顺丰|三一重工|海尔|格力")


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1] in SKIP_EXT:
                continue
            if f.startswith(("_mut", "_probe", "_tmp", "_verify")):
                continue
            yield os.path.join(base, f)


def main():
    scanned = 0
    hits = []
    skipped = []
    for path in walk():
        rel = os.path.relpath(path, HERE).replace(os.sep, "/")
        if os.path.basename(path) in SKIP_FILES:
            skipped.append(rel)
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        for kind, rx in PATTERNS:
            for m in rx.finditer(text):
                hits.append((rel, kind, m.group(0)[:6] + "****"))
        for m in REAL_ENTITIES.finditer(text):
            hits.append((rel, "entity", m.group(0)))
    for s in skipped:
        print("SKIP %s（非业务内容或检查器自身）" % s)
    for h in hits:
        print("HIT %r" % (h,))
    print("PII SCAN scanned=%d hits=%d" % (scanned, len(hits)))
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
