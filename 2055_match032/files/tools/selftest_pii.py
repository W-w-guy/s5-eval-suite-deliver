# -*- coding: utf-8 -*-
"""PII 扫描器自测：每条模式各有一条违规样例必须命中。

没有这一步，「hits=0」可能只是正则写错恒不命中（假绿）。
本文件不参与扫描（在 pii_scan.SKIP_FILES 里），否则样例自己会把 hits 顶上去。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import pii_scan  # noqa: E402

# 刻意拼接，避免本文件被当成真实号码扫描
CASES = [
    ("mobile", "138" + "0" * 8),
    ("idcard", "310101" + "1990" + "0101" + "1234"),
    ("email", "someone" + "@" + "fict.example.invalid"),
    ("bankcard", "6" * 17),
]


def main():
    ok = 0
    bad = []
    for name, sample in CASES:
        pat = dict(pii_scan.PATTERNS)[name]
        if pat.search(sample):
            ok += 1
            print("[PASS] %s 样例被命中：%s" % (name, pat.search(sample).group(0)[:4] + "****"))
        else:
            bad.append(name)
            print("[FAIL] %s 样例未被命中：%s" % (name, sample[:4] + "****"))
    # 反证：正常业务文本不得命中
    clean = "企业 ent-buyer-001 在 site-east 创建商机，阶段 follow_up → meeting"
    fp = [n for n, p in pii_scan.PATTERNS if p.search(clean)]
    if fp:
        bad.append("false_positive:" + ",".join(fp))
        print("[FAIL] 正常文本被误报：%s" % fp)
    else:
        print("[PASS] 正常业务文本 0 命中")
    print("\nSELFTEST  %d/%d 命中 | 误报 %d | 结论 %s" % (
        ok, len(CASES), len(fp), "PASS" if not bad else "FAIL"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
