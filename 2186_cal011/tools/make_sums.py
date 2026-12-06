# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。不列自身、不列 dist/、report/、运行产物与 .bak。"""
from __future__ import annotations

import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "report"}
SKIP_FILES = {"SHA256SUMS"}
SKIP_EXT = {".pyc", ".db", ".zip", ".parquet", ".bak"}
# ★ 下划线开头一律排除（列举式前缀必然漏掉 _proposal/_message 这类投标私有件），
#   但双下划线文件是必需的包文件，用白名单保住（否则买家 python -m 报 No module）。
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}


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
            if f in SKIP_FILES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            if f.startswith(TMP_PREFIX) and f not in KEEP_NAMES:
                continue
            yield os.path.join(base, f)


def main():
    lines = []
    for path in walk():
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        lines.append("%s  %s" % (sha(path), rel))
    with open(os.path.join(ROOT, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("SHA256SUMS 写入 %d 条" % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
