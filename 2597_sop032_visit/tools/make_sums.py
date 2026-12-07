# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。不列自身、不列 dist/、report/ 与 .bak。"""
from __future__ import annotations
import hashlib, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import json as _json
# ★ 只进 zip、不进校验和的路径（目前是 report/）。声明在 spec.json 里，
#   make_sums.py 与 make_zip.py 都读同一份，避免两处各写一份规则后必然漂移
#   （#2055 实测：zip 34 条目 vs SUMS 30 条就是这么来的）。
_SPEC = _json.load(open(os.path.join(ROOT, "spec.json"), encoding="utf-8"))
SUMS_SKIP_PREFIX = tuple(_SPEC.get("sums_skip_prefix", ("report/",)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist"}
SKIP_FILES = {"SHA256SUMS"}
SKIP_EXT = {".pyc", ".db", ".zip", ".bak"}
# 下划线开头一律排除（列举式前缀必然漏掉 _proposal/_message 这类投标私有件），
# 双下划线文件用白名单保住（否则买家 python -m 报 No module）。
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def walk():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            if f.startswith(TMP_PREFIX) and f not in KEEP_NAMES:
                continue
            rel = os.path.relpath(os.path.join(base, f), ROOT).replace(os.sep, "/")
            if rel.startswith(SUMS_SKIP_PREFIX):
                continue
            yield os.path.join(base, f)


def main():
    lines = []
    for p in walk():
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        lines.append("%s  %s" % (sha(p), rel))
    with open(os.path.join(ROOT, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("SHA256SUMS 写入 %d 条" % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
