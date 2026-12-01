# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。排除规则与 make_zip.py 共用同一份常量。

三个必须排除的：
  1. SHA256SUMS 自身（列了会恒有 1 条 FAILED）
  2. 运行产物 docs/eval_report.md、docs/eval_results.csv（每次跑评测都变）
  3. dist/ 与缓存目录
"""
from __future__ import annotations

import hashlib
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# verify_logs 不进包：里面是双平台日志与 CROSS_PLATFORM.md，后者要写 zip 自身 sha256，
# 若打进 zip 就变成「包内文档写自身哈希」——重新打包后必然自相矛盾。
# 日志随仓库交付（GitHub 上可见），不进 zip。
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "reports", "verify_logs"}
SKIP_EXT = {".pyc", ".db", ".zip", ".xlsx", ".png", ".log"}
SKIP_PREFIX = ("_mut", "_probe", "_tmp", "_verify", "_pull", "_bak")
# 评测报告与逐条 CSV 是确定性产物（replay 数据源固定，连跑两次 sha256 相同），
# 所以它们既进 zip 也进校验和——买家改坏一个字节就能被发现。
# 只有 SHA256SUMS 自身不能列进去（列了恒有 1 条 FAILED）。
SKIP_REL = {"SHA256SUMS"}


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
