# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。三条排除规则都是踩过坑之后加的。

  1. 不列 SHA256SUMS 自身（列了 sha256sum -c 恒有 1 条 FAILED）
  2. 不列 docs/perf.json —— 每次跑性能测试都会重写，列进去买家一跑就 mismatch
  3. 不列 __pycache__ / .pytest_cache 这类可再生目录
"""
from __future__ import annotations
import hashlib, os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv"}
SKIP_FILES = {"SHA256SUMS"}
SUMS_SKIP_EXT = {".xlsx"}
SKIP_REL_PREFIX = ("docs/perf.json",)


def walk():
    for root, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES:
                continue
            if os.path.splitext(f)[1].lower() in SUMS_SKIP_EXT:
                continue
            p = os.path.join(root, f)
            rel = os.path.relpath(p, HERE).replace(os.sep, "/")
            if rel.startswith(SKIP_REL_PREFIX):
                continue
            yield rel, p


def main():
    lines = []
    for rel, full in walk():
        h = hashlib.sha256()
        with open(full, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        lines.append("%s  %s" % (h.hexdigest(), rel))
    with open(os.path.join(HERE, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("SHA256SUMS: %d 个文件" % len(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
