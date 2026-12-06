# -*- coding: utf-8 -*-
"""打包：变异残留闸门 -> 生成 SHA256SUMS -> 打 zip。

两条硬要求：
1) 幂等：同一份源树连打两次，zip 的 sha256 必须相同（固定 date_time 与 external_attr）。
2) 闸门：源树里出现任何「被改坏的写法」就拒绝打包（rc=2 并报编号）。
   靠「记得还原」不可靠——进程死在被杀那一刻就会把坏代码留在包里。
   变异残留的判据统一为「old 不在 且 new 在」，且按【行块】比较：
   只做子串比较时，new 是 old 前缀会 100% 误报，old 是 new 前缀会 100% 漏报。
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(HERE, "dist")
NAME = "s5_gw_026_review_state_machine.zip"

INCLUDE = ["app", "tests", "tools", "data", "docs", "README.md", "ACCEPTANCE.md",
           "DATA_PROVENANCE.md", "requirements.txt", "pytest.ini", "verify.py",
           # spec.json 声明「哪些重生成产物按设计不进 SHA256SUMS」，
           # 必须随包交付，买家才能自己看懂为什么 docs/verify_*.log 不在校验和里。
           "spec.json"]

EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache",
                ".ruff_cache", "dist", "reports", ".git"}
EXCLUDE_FILES = {"SHA256SUMS", ".verify.lock", "_mut.log", "_smoke.py"}
# 下划线开头是临时脚本/日志，不是交付物。
# ★ 但 __init__.py 以下划线开头却是必需文件，必须例外（这个坑踩过两次）。
EXCLUDE_PREFIX = ("_",)
KEEP_ALWAYS = {"__init__.py", "__main__.py"}   # 本包暂无 __main__.py，加它是防复用后踩坑
EXCLUDE_SUFFIX = (".pyc", ".db", ".sqlite", ".sqlite3", ".zip", ".log")

FIXED_MTIME = (2026, 3, 2, 0, 0, 0)


INCLUDE_LOG_DIRS = {"docs"}


def rel_dir_ok(dirpath):
    """只有 docs/ 下的 verify_*.log 允许进包。"""
    return os.path.basename(dirpath) in INCLUDE_LOG_DIRS


def _variants():
    sys.path.insert(0, HERE)
    from tools.mutate import MUTATIONS
    return MUTATIONS


def block_in(text, pattern):
    plines = [l.rstrip() for l in pattern.splitlines() if l.strip()]
    if not plines:
        return False
    tl = [l.rstrip() for l in text.splitlines()]
    n = len(plines)
    for i in range(len(tl) - n + 1):
        if tl[i:i + n] == plines:
            return True
    return False


def check_no_mutation_residue(root=None):
    """返回 (ok, 残留列表, 锚点失效列表)。三种情况分开报，不能混。"""
    root = root or HERE
    residue, stale = [], []
    for name, rel, old, new, _files in _variants():
        p = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.isfile(p):
            stale.append((name, rel, "文件不存在"))
            continue
        src = open(p, encoding="utf-8").read()
        if block_in(src, old):
            continue
        if block_in(src, new):
            residue.append((name, rel))
        else:
            stale.append((name, rel, "old 与 new 都不在"))
    return (not residue), residue, stale


def walk_files():
    files = []
    for item in INCLUDE:
        p = os.path.join(HERE, item)
        if os.path.isfile(p):
            files.append(item)
            continue
        if not os.path.isdir(p):
            continue
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS)
            for f in sorted(filenames):
                if f in EXCLUDE_FILES or f.lower().endswith(EXCLUDE_SUFFIX):
                    # 双平台实跑日志要进包（买家要能看到 Ubuntu 也跑过），
                    # 但它跑一次就变，所以另由 make_sums 把它排除出校验和。
                    if not (rel_dir_ok(dirpath) and f.startswith("verify_") and f.endswith(".log")):
                        continue
                if f.startswith(EXCLUDE_PREFIX) and f not in KEEP_ALWAYS:
                    continue
                full = os.path.join(dirpath, f)
                files.append(os.path.relpath(full, HERE).replace(os.sep, "/"))
    return sorted(set(files))


def make_zip(files):
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, NAME)
    if os.path.exists(out):
        os.remove(out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files + ["SHA256SUMS"]:
            p = os.path.join(HERE, rel.replace("/", os.sep))
            zi = zipfile.ZipInfo(rel, date_time=FIXED_MTIME)
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(p, "rb").read())
    return out


def main(argv):
    ok, residue, stale = check_no_mutation_residue()
    if not ok:
        print("拒绝打包：源树里残留了变异体，打出去就是坏交付件")
        for name, rel in residue:
            print("  - %s  (%s)" % (name, rel))
        print("先还原这些文件再打包；不要靠「记得」还原，这正是闸门存在的理由。")
        return 2
    print("[闸门] 源树无变异残留  PASS（检查 %d 条变异体）" % len(_variants()))
    for name, rel, why in stale:
        print("[闸门][警告] 锚点失效：%s (%s) — %s" % (name, rel, why))

    files = walk_files()
    r = subprocess.run([sys.executable, os.path.join(HERE, "tools", "make_sums.py")],
                       cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print((r.stdout or "").strip())
    if r.returncode != 0:
        print("SHA256SUMS 生成失败：" + (r.stderr or "")[:300])
        return 3
    if "--check" in argv:
        print("[检查] 只跑闸门，未打包")
        return 0
    out = make_zip(files)
    print("[打包] %s  %d 字节（%d 个文件 + SHA256SUMS）"
          % (NAME, os.path.getsize(out), len(files)))
    print("[打包] zip sha256 = %s"
          % hashlib.sha256(open(out, "rb").read()).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
