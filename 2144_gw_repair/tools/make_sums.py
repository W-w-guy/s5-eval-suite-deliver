# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。排除规则与 make_zip.py 共用同一份常量。"""
from __future__ import annotations
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "reports", "verify_logs"}
SKIP_EXT = {".pyc", ".db", ".zip", ".xlsx", ".png", ".log"}
SKIP_PREFIX = ("_mut", "_probe", "_tmp", "_verify", "_pull", "_bak")
# ★ 2026-12-06 审核器 B02 抓到的真缺陷：原先这里排除了 repair_report.md 与
# repair_results.csv，而 make_zip 会把它们打进包 —— 于是 zip 29 条、SUMS 26 条，
# 「zip 与 SUMS 互为子集」不成立。这两份是工单【交付物】点名的东西，
# 又由 tools/eval_repair.py 一次性写成（内容只依赖 30 条样例，不含时间戳），
# 重跑幂等，所以应该被校验和覆盖，而不是排除。
SKIP_REL = {"SHA256SUMS", "SHA256SUMS.txt"}


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and not d.startswith(SKIP_PREFIX))
        for f in sorted(files):
            if os.path.splitext(f)[1] in SKIP_EXT:
                continue
            if f.startswith(SKIP_PREFIX) and f != "__init__.py":
                continue
            rel = os.path.relpath(os.path.join(base, f), HERE).replace(os.sep, "/")
            if rel in SKIP_REL:
                continue
            yield rel


def main():
    lines = []
    for rel in sorted(walk()):
        h = hashlib.sha256(open(os.path.join(HERE, rel), "rb").read()).hexdigest()
        lines.append("%s  %s" % (h, rel))
    with open(os.path.join(HERE, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("SHA256SUMS 写入 %d 条" % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
