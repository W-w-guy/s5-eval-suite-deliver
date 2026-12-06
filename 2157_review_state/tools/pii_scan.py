# -*- coding: utf-8 -*-
"""扫描包内是否含真实个人信息与客户名称。

判据是 hits=0，scanned 只证明「真的扫了东西」，不是契约（它会随产物数量变化）。

★本文件自身必须被跳过：它包含用于自证的正则与样例串，不跳过就会
  「命中检查器自己」——那样 hits 永远不为 0，或者反过来要靠把样例删掉才为 0，
  两种都让这条检查失去意义。
"""
from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache",
             ".ruff_cache", "dist", ".git"}
SKIP_FILES = {"SHA256SUMS", "pii_scan.py"}
SKIP_SUFFIX = (".pyc", ".db", ".sqlite", ".zip")

TEXT_EXT = (".py", ".md", ".txt", ".json", ".csv", ".ini", ".yml", ".yaml")

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("idcard", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("bankcard", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
]

# 客户名称与真实标识（工单【数据与保密】：交付物中不出现客户名称）
FORBIDDEN_TERMS = ["会员空间", "bobo", "Bobo"]


def iter_files():
    for dirpath, dirnames, filenames in os.walk(HERE):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for f in sorted(filenames):
            if f in SKIP_FILES or f.lower().endswith(SKIP_SUFFIX):
                continue
            if not f.lower().endswith(TEXT_EXT):
                continue
            yield os.path.join(dirpath, f)


def main():
    scanned = 0
    hits = []
    for p in iter_files():
        rel = os.path.relpath(p, HERE).replace(os.sep, "/")
        try:
            text = open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        scanned += 1
        for name, pat in PATTERNS:
            for m in pat.finditer(text):
                hits.append((rel, name, m.group(0)[:6] + "..."))
        for term in FORBIDDEN_TERMS:
            if term in text:
                hits.append((rel, "forbidden_term", term))
    for h in hits[:20]:
        print("  HIT %s  %s  %s" % h)
    print("RESULT scanned=%d hits=%d" % (scanned, len(hits)))
    return 0 if not hits else 1


if __name__ == "__main__":
    raise SystemExit(main())
