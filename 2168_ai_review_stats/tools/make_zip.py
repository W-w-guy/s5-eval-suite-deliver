# -*- coding: utf-8 -*-
"""打包：变异残留闸门 -> 生成 SHA256SUMS -> 打 zip。"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from tools.mutate import MUTATIONS  # noqa: E402

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "report"}
SKIP_FILES = set()
SKIP_EXT = {".pyc", ".db", ".zip", ".bak"}
# ★ 2026-12-06 修：列举式前缀必然漏（本次漏 _proposal.txt 含报价策略、_message.txt）。
#   改成「下划线开头一律排除」+ 显式白名单保住双下划线文件（否则买家 python -m 报
#   No module named，板上 #1998/#2055/#2153/#2582 各踩一次）。
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}
NAME = "s5_gw_030_ai_review_stats.zip"


def check_no_residue():
    bad = []
    for name, rel, old, new in MUTATIONS:
        path = os.path.join(HERE, rel)
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        if new and new in text and old not in text:
            bad.append((name, rel))
    return bad


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1] in SKIP_EXT:
                continue
            if f.startswith(TMP_PREFIX) and f not in KEEP_NAMES:

                continue
            yield os.path.join(base, f)


def make_zip():
    out_dir = os.path.join(HERE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, NAME)
    files = sorted(walk())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            rel = os.path.relpath(path, HERE).replace(os.sep, "/")
            info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, open(path, "rb").read())
    return out, len(files)


def main():
    bad = check_no_residue()
    if bad:
        print("[闸门] 发现变异残留，拒绝打包：%s" % bad)
        return 2
    print("[闸门] 源树无变异残留  PASS（检查 %d 条变异体）" % len(MUTATIONS))
    if subprocess.run([sys.executable, os.path.join(HERE, "tools", "make_sums.py")]).returncode != 0:
        return 3
    out, n = make_zip()
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("[打包] %s  %d 字节（%d 个文件）" % (os.path.basename(out), os.path.getsize(out), n))
    print("[打包] zip sha256 = %s" % sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
