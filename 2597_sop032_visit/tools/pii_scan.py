# -*- coding: utf-8 -*-
"""PII 与客户名称扫描 + 检测器自测（合规要求：不得出现真实个人信息/客户名称）。"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "report"}
SKIP_FILES = {"SHA256SUMS", "SHA256SUMS.txt", "pii_scan.py", "selftest_pii.py"}

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("idcard", re.compile(r"(?<!\d)\d{6}(19|20)\d{2}(0[1-9]|1[0-2])\d{2}\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")),
    ("bankcard", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
]
FORBIDDEN_TERMS = ["ClawHunt"]
VIRTUAL_MOBILE_TAIL = ("0000", "8888")
VIRTUAL_DOMAINS = {"example.com", "example.org", "example.net", "test.com",
                   "test.local", "example.cn"}


def _virtual(v, kind):
    if kind == "mobile":
        return v[-4:] in VIRTUAL_MOBILE_TAIL
    if kind == "email":
        return v.rsplit("@", 1)[-1].lower() in VIRTUAL_DOMAINS
    return False


def walk():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f in SKIP_FILES or f.endswith((".pyc", ".zip")):
                continue
            yield os.path.join(base, f)


def scan():
    scanned, hits = 0, []
    for path in walk():
        try:
            text = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        scanned += 1
        rel = os.path.relpath(path, ROOT)
        for name, pat in PATTERNS:
            for m in pat.finditer(text):
                if _virtual(m.group(0), name):
                    continue
                hits.append((rel, name, m.group(0)[:4] + "****"))
        for term in FORBIDDEN_TERMS:
            if term in text:
                hits.append((rel, "forbidden_term", term))
    return scanned, hits


def main():
    scanned, hits = scan()
    print("PII SCAN  scanned=%d  hits=%d" % (scanned, len(hits)))
    for h in hits[:20]:
        print("  HIT", h)
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
