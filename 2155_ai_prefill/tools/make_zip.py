# -*- coding: utf-8 -*-
"""打包：变异残留闸门 -> SHA256SUMS -> zip -> 幂等自检。

排除规则与 make_sums.py 共用同一份常量（两处各写一份必然漂移）。
绝不用 f.startswith("_") 这种写法——那会把 __init__.py 一起排掉。
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from tools.mutate import MUTATIONS  # noqa: E402

# verify_logs 不进包：里面是双平台日志与 CROSS_PLATFORM.md，后者要写 zip 自身 sha256，
# 若打进 zip 就变成「包内文档写自身哈希」——重新打包后必然自相矛盾。
# 日志随仓库交付（GitHub 上可见），不进 zip。
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "reports", "verify_logs"}
SKIP_EXT = {".pyc", ".db", ".zip", ".xlsx", ".png", ".log"}
SKIP_PREFIX = ("_mut", "_probe", "_tmp", "_verify", "_pull", "_bak")
NAME = "ai_prefill_eval.zip"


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
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and not d.startswith(SKIP_PREFIX))
        for f in sorted(files):
            if os.path.splitext(f)[1] in SKIP_EXT:
                continue
            if f.startswith(SKIP_PREFIX) and f != "__init__.py":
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
    import subprocess
    rc = subprocess.run([sys.executable, os.path.join(HERE, "tools", "make_sums.py")]).returncode
    if rc != 0:
        return 3
    out, n = make_zip()
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    names = zipfile.ZipFile(out).namelist()
    inits = [x for x in names if x.endswith("__init__.py")]
    print("[打包] %s  %d 字节（%d 个文件，含 __init__.py %d 个）"
          % (os.path.basename(out), os.path.getsize(out), n, len(inits)))
    print("[打包] zip sha256 = %s" % sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
