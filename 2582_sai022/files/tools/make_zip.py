# -*- coding: utf-8 -*-
"""打包 + 生成 SHA256SUMS。

四条跨平台/可复现的硬约束：
  1) 文本一律 newline="\n" 写入，避免 Windows CRLF 让两侧字节不同；
  2) SHA256SUMS 不列自身（列了 sha256sum -c 恒有一条 FAIL）；
  3) 会随运行变化的东西不进校验和：reports/ 里的 avg_latency_ms 每次跑都不同 ——
     报告仍然打进 zip（买家要读），但不参与 sha256sum -c，否则买家跑一遍就 mismatch；
  4) zip 条目固定 date_time / create_system / STORED，同平台连打两次字节相同。
"""
import hashlib
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", ".hypothesis", ".mypy_cache"}
SKIP_EXT = {".pyc", ".zip"}
SKIP_FILES = {"SHA256SUMS.txt"}
# 运行产物：内容随每次执行变化（avg_latency_ms），不进校验和，但仍打进 zip
SKIP_SUMS_PREFIX = ("app/modules/sai/eval/reports/", "verify_logs/")
FIXED_DT = (2026, 1, 1, 0, 0, 0)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def walk(root):
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS)
        for fn in sorted(fns):
            if fn in SKIP_FILES or os.path.splitext(fn)[1].lower() in SKIP_EXT:
                continue
            p = os.path.join(dp, fn)
            yield p, os.path.relpath(p, root).replace(os.sep, "/")


def write_sums(root, items):
    rows = [(sha(p), rel) for p, rel in items if not rel.startswith(SKIP_SUMS_PREFIX)]
    out = os.path.join(root, "SHA256SUMS.txt")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for h, rel in rows:
            f.write("%s  %s\n" % (h, rel))
        f.write("# 本文件不列出自身；reports/ 与 verify_logs/ 为运行产物（含实测耗时），不参与校验。\n")
    return out, len(rows)


def build(root, zip_path):
    items = list(walk(root))
    non_ascii = [rel for _, rel in items if not rel.isascii()]
    if non_ascii:
        print("NON-ASCII FILENAME", non_ascii)
        return 2
    sums, n = write_sums(root, items)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for p, rel in items + [(sums, "SHA256SUMS.txt")]:
            zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
            zi.create_system = 0
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o600 << 16
            z.writestr(zi, open(p, "rb").read())
    print("FILES %d  SHA256SUMS %d  ZIP %d bytes  sha256 %s"
          % (len(items) + 1, n, os.path.getsize(zip_path), sha(zip_path)))
    return 0


def verify_sums(root):
    path = os.path.join(root, "SHA256SUMS.txt")
    n, bad = 0, []
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        n += 1
        h, _, rel = ln.partition("  ")
        p = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.exists(p) or sha(p) != h:
            bad.append(rel)
    return n, bad


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(ROOT), os.path.basename(ROOT) + ".zip")
    sys.exit(build(ROOT, out))
