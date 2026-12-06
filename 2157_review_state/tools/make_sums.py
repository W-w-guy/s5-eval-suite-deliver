# -*- coding: utf-8 -*-
"""生成 SHA256SUMS。

三条口径（都踩过）：
  · 不列自身（列了 sha256sum -c 恒有 1 条 FAILED）。
  · 不列运行产物（reports/、*.log、*.db、__pycache__），它们跑一次就变。
  · 换行统一 LF，否则 Windows 与 Ubuntu 两侧校验和对不上。
"""
from __future__ import annotations

import hashlib
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ 2026-12-06 实测：原来这里和 make_zip.py 各写一份 INCLUDE，我给 make_zip 加了
#   spec.json 却忘了这边，于是 spec.json 进了 zip 不进 SUMS，B02 直接判「互为子集」不成立。
#   现在改成从 make_zip 导入，单一真相源 —— 这类漂移不该靠人记得同步。
sys.path.insert(0, HERE)
from tools.make_zip import INCLUDE  # noqa: E402

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache",
             ".ruff_cache", "dist", "reports", ".git"}
SKIP_FILES = {"SHA256SUMS", ".verify.lock"}
# 运行期产物：跑一遍测试就会变，不能进校验和
SKIP_PREFIX = ("_",)
SKIP_SUFFIX = (".db", ".sqlite", ".sqlite3", ".pyc", ".log")
KEEP_ALWAYS = {"__init__.py"}
# 双平台实跑日志（docs/verify_*.log）进 zip 但不进校验和：它们跑一次就变
# （scanned= 会漂、耗时数字会变），进校验和会让买家跑完测试再 sha256sum -c
# 立刻 mismatch。排除它们的是上面的 SKIP_SUFFIX 里的 ".log"。
#
# ★ 这里原本还有一行 SUMS_SKIP_REL_PREFIX = ("docs/verify_",)，是死代码：
#   walk() 早在 SKIP_SUFFIX 那一步就把 .log 全排掉了，永远不会匹配到，
#   而它旁边的 print 还写着「跳过运行日志 N 个」恒为 0 —— 看起来像在工作。
#   已删除，避免以后有人以为它在生效。
#   zip 那边要不要收 log 由 make_zip 的 INCLUDE_LOG_DIRS 单独决定。


def walk():
    out = []
    for item in INCLUDE:
        p = os.path.join(HERE, item)
        if os.path.isfile(p):
            out.append(item)
            continue
        if not os.path.isdir(p):
            continue
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for f in sorted(filenames):
                if f in SKIP_FILES or f.lower().endswith(SKIP_SUFFIX):
                    continue
                if f.startswith(SKIP_PREFIX) and f not in KEEP_ALWAYS:
                    continue
                full = os.path.join(dirpath, f)
                out.append(os.path.relpath(full, HERE).replace(os.sep, "/"))
    return sorted(set(out))


def main():
    files = walk()
    lines = []
    for rel in files:
        h = hashlib.sha256(open(os.path.join(HERE, rel.replace("/", os.sep)), "rb").read()).hexdigest()
        lines.append("%s  %s" % (h, rel))
    with open(os.path.join(HERE, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("SHA256SUMS 写入 %d 条（.log 运行日志按 SKIP_SUFFIX 排除）" % len(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
