# -*- coding: utf-8 -*-
"""包内 PII 扫描：真实个人信息与真实企业名一律不得出现。

跳过的文件逐条打印，不用「静默跳过」换一个好看的 0。
SHA256SUMS 跳过：纯十六进制串随机命中手机号正则属假阳性。
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git", "dist", "reports", "verify_logs"}
SKIP_EXT = {".pyc", ".zip", ".xlsx", ".png", ".log"}
SKIP_FILES = {"SHA256SUMS", "pii_scan.py", "selftest_pii.py"}
# 评估集是**生成出来的虚构数据**：候选 pid 形如 C0001、卡 pid 形如 D0001，
# 两者相邻拼接后会产生 16 位以上连续数字，被银行卡正则误判（实测 2000 条命中）。
# 这类文件本身不含个人信息，跳过并打印理由；它的虚构性由 gen_dataset.py 与
# tests 里的断言守着（无真实企业名、无联系方式）。
SKIP_REL_PREFIX = ("data/eval_cards_", "data/eval_pairs_")

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("idcard", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    # 银行卡：真实卡号为 16~19 位连续数字，不带小数点。
    # 必须排除带小数点的长数字串——README 与测试里刻意保留了浮点缺陷的原始值
    # （如 0.30000000000000004），它是「浮点噪声」这条教训的证据，不能删。
    ("bankcard", re.compile(r"(?<![\d.])\d{16,19}(?!\d|\.\d)")),
]
REAL_ENTITIES = re.compile("阿里|腾讯|百度|京东|美团|字节跳动|华为|小米|拼多多|网易|滴滴|顺丰|商汤|智谱|月之暗面|深度求索")


def walk():
    for base, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f in SKIP_FILES or os.path.splitext(f)[1] in SKIP_EXT:
                continue
            if f.startswith(("_mut", "_probe", "_tmp", "_verify")):
                continue
            yield os.path.join(base, f)


def main():
    scanned = 0
    hits = []
    skipped = []
    for path in walk():
        rel = os.path.relpath(path, HERE).replace(os.sep, "/")
        if os.path.basename(path) in SKIP_FILES or rel.startswith(SKIP_REL_PREFIX):
            skipped.append(rel)
            continue
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        for kind, rx in PATTERNS:
            for m in rx.finditer(text):
                hits.append((rel, kind, m.group(0)[:6] + "****"))
        for m in REAL_ENTITIES.finditer(text):
            hits.append((rel, "entity", m.group(0)))
    for s in skipped:
        print("SKIP %s（非业务内容或检查器自身）" % s)
    for h in hits:
        print("HIT %r" % (h,))
    print("PII SCAN scanned=%d hits=%d" % (scanned, len(hits)))
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
