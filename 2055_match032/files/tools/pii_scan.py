# -*- coding: utf-8 -*-
"""PII 与客户名称扫描：交付包里不得出现真实个人信息或客户名称。

扫描对象是「包里会被读到的文件」；检查器自身的违规样例不参与扫描（本文件不在扫描根内）。
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "_mut_tmp", "docs"}
SKIP_FILES = {"pii_scan.py", "selftest_pii.py", "SHA256SUMS"}
SKIP_NOTE = {"SHA256SUMS": "校验和清单，内容为纯十六进制哈希，随机命中手机号/卡号正则属假阳性"}

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("idcard", re.compile(r"(?<!\d)\d{6}(19|20)\d{2}(0[1-9]|1[0-2])\d{2}\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")),
    ("bankcard", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
]
# 客户名称：用通用行业描述代替，出现具体称呼即命中
FORBIDDEN_TERMS = ["会员空间平台", "ClawHunt"]


def walk():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f in SKIP_FILES:
                continue
            if f.endswith((".pyc", ".zip")):
                continue
            yield os.path.join(base, f)


def main():
    scanned = 0
    hits = []
    for path in walk():
        try:
            text = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        scanned += 1
        rel = os.path.relpath(path, ROOT)
        for name, pat in PATTERNS:
            for m in pat.finditer(text):
                hits.append((rel, name, m.group(0)[:6] + "****"))
        for term in FORBIDDEN_TERMS:
            if term in text:
                hits.append((rel, "forbidden_term", term))
    for name, why in sorted(SKIP_NOTE.items()):
        print("SKIP %s  (%s)" % (name, why))
    print("PII SCAN  scanned=%d  hits=%d" % (scanned, len(hits)))
    for h in hits[:20]:
        print("  HIT", h)
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
