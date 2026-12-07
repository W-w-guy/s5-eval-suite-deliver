# -*- coding: utf-8 -*-
"""打包：先跑自检闸门 -> 生成 SHA256SUMS -> 打 zip（幂等）。

闸门两条：
  ① 工单点名路径 sop/templates/visit.json 必须存在；
  ② 它与顶层副本 templates/visit.json 必须逐字节一致（防两份漂移）。
幂等靠固定 date_time 与 external_attr：同一份源树连打两次 sha256 必须相同。

★ 2026-12-06 记：SKIP_FILES 里绝不能放 SHA256SUMS 自身——
  #2186 踩过，清单被排除出包后买家解压无法自校验，而「zip 与 SUMS 互为子集」
  照样成立，预检查不出来。
"""
from __future__ import annotations
import hashlib, os, subprocess, sys, zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import json as _json
# 与 make_sums.py 共用同一份声明：只进 zip、不进校验和的路径前缀。
_SPEC = _json.load(open(os.path.join(HERE, "spec.json"), encoding="utf-8"))
SUMS_SKIP_PREFIX = tuple(_SPEC.get("sums_skip_prefix", ("report/",)))
NAME = "s3_sop_032_visit.zip"
SPEC = os.path.join(HERE, "sop", "templates", "visit.json")
ALT = os.path.join(HERE, "templates", "visit.json")

# ★ report/ 只从**校验和**里排除，不从 zip 里排除：它是双平台实跑日志，
#   买家要能打开看（B08 要两侧日志）；但每次跑测试内容都变，进 SUMS 会让
#   买家跑一遍就 mismatch。#2654 已按这个口径落地，此处对齐。
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist"}
SKIP_FILES = set()          # 见文件头：清单必须进包
SKIP_EXT = {".pyc", ".db", ".zip", ".bak"}
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}


def gate():
    if not os.path.exists(SPEC):
        print("[闸门] 工单点名路径不存在：sop/templates/visit.json")
        return False
    if os.path.exists(ALT):
        a = open(SPEC, "rb").read()
        b = open(ALT, "rb").read()
        if a != b:
            print("[闸门] 顶层副本与工单路径正本不一致（两份漂移）")
            return False
    print("[闸门] 工单路径存在且与副本一致  PASS")
    # 交付证据类文件必须在包内：ACCEPTANCE（逐条 AC 四元组）、双平台日志。
    # 少任何一件都不许打包——这几件正是买家验收与复核时要看的东西。
    need = [("ACCEPTANCE.md", os.path.join(HERE, "ACCEPTANCE.md")),
            ("report/verify_win.log", os.path.join(HERE, "report", "verify_win.log")),
            ("report/verify_ubuntu.log", os.path.join(HERE, "report", "verify_ubuntu.log"))]
    miss = [n for n, fp in need if not os.path.exists(fp) or os.path.getsize(fp) == 0]
    if miss:
        print("[闸门] 交付证据缺失或为空：%s" % miss)
        return False
    print("[闸门] ACCEPTANCE 与双平台日志齐备  PASS")
    return True


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            if f.startswith(TMP_PREFIX) and f not in KEEP_NAMES:
                continue
            yield os.path.join(base, f)


def main():
    if not gate():
        return 2
    rc = subprocess.run([sys.executable, os.path.join(HERE, "tools", "make_sums.py")]).returncode
    if rc != 0:
        return 3
    out_dir = os.path.join(HERE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, NAME)
    files = sorted(walk())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            rel = os.path.relpath(p, HERE).replace(os.sep, "/")
            info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, open(p, "rb").read())
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("[打包] %s  %d 字节（%d 个文件）" % (NAME, os.path.getsize(out), len(files)))
    print("[打包] zip sha256 = %s" % sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
