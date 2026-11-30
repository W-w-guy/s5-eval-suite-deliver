# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。不列自身、不列运行产物与 dist/。"""
from __future__ import annotations

import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist"}
SKIP_FILES = {"SHA256SUMS"}
SKIP_EXT = {".pyc", ".log", ".db", ".zip"}


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def walk():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1] in SKIP_EXT:
                continue
            # 只排除已知临时前缀；不能用 f.startswith("_")，那会排掉 __init__.py
            if f.startswith(("_mut", "_probe", "_tmp", "_verify")):
                continue
            yield os.path.join(base, f)


def main():
    lines = []
    for path in walk():
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        lines.append("%s  %s" % (sha(path), rel))
    out = os.path.join(ROOT, "SHA256SUMS")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("SHA256SUMS 写入 %d 条" % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
