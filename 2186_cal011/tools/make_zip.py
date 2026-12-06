# -*- coding: utf-8 -*-
"""打包：变异残留闸门 -> 生成 SHA256SUMS -> 打 zip（幂等）。

闸门读 tools/mutate.py 的 MUTATIONS：源树里出现任何「改坏后的写法」就拒绝打包（rc=2）。
靠「记得还原」不可靠 —— 进程死在变异中途时，坏代码就留在包里了。
幂等靠固定 date_time 与 external_attr，同一份源树连打两次 sha256 必须相同。
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from tools.mutate import MUTATIONS  # noqa: E402

NAME = "s6_cal_011_match_replay.zip"

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "report"}
# ★ 2026-12-06 修（真实缺陷）：原先这里写了 {"SHA256SUMS"}，把校验和清单
#   自己也排除出包 —— 买家解压后根本没有 SHA256SUMS 可校验（Ubuntu 实测
#   `sha256sum -c SHA256SUMS` 直接报 No such file or directory）。
#   make_sums 那边排自身是对的（生成清单不能列自身），但打包时必须把清单放进包。
SKIP_FILES = set()
SKIP_EXT = {".pyc", ".db", ".zip", ".parquet", ".bak"}
TMP_PREFIX = ("_",)
KEEP_NAMES = {"__init__.py", "__main__.py"}


def _lines(text):
    return [l.rstrip() for l in text.splitlines()]


def block_in(text, pattern):
    """按【行块】比较：只看子串会把另一处代码的前缀误判成残留。"""
    pl = [l.rstrip() for l in pattern.splitlines() if l.strip()]
    if not pl:
        return False
    tl = _lines(text)
    n = len(pl)
    return any(tl[i:i + n] == pl for i in range(len(tl) - n + 1))


def check_no_residue():
    bad, stale = [], []
    for item in MUTATIONS:
        name, rel, old, new = item[0], item[1], item[2], item[3]
        p = os.path.join(HERE, rel.replace("/", os.sep))
        if not os.path.isfile(p):
            stale.append((name, rel, "文件不存在"))
            continue
        src = open(p, encoding="utf-8").read()
        if block_in(src, old):
            continue
        if block_in(src, new):
            bad.append((name, rel))
        else:
            stale.append((name, rel, "old 与 new 都不在"))
    return bad, stale


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            if f.startswith(TMP_PREFIX) and f not in KEEP_NAMES:
                continue
            yield os.path.join(base, f)


def make():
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
    bad, stale = check_no_residue()
    if bad:
        print("[闸门] 发现变异残留，拒绝打包：%s" % [b[0] for b in bad])
        return 2
    if stale:
        print("[闸门] 有 %d 条变异的锚点失效（不影响打包，但变异自测会报 INVALID）：%s"
              % (len(stale), [s[0] for s in stale[:3]]))
    print("[闸门] 源树无变异残留  PASS（检查 %d 条变异体）" % len(MUTATIONS))
    if subprocess.run([sys.executable, os.path.join(HERE, "tools", "make_sums.py")]).returncode != 0:
        return 3
    out, n = make()
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("[打包] %s  %d 字节（%d 个文件）" % (os.path.basename(out), os.path.getsize(out), n))
    print("[打包] zip sha256 = %s" % sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
