# -*- coding: utf-8 -*-
"""PII 扫描器自测：每条模式各一条违规样例必须命中。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
import pii_scan  # noqa: E402

CASES = [
    ("mobile", "138" + "0" * 8),
    ("idcard", "310101" + "1990" + "0101" + "1234"),
    ("email", "someone" + "@" + "fict.example.invalid"),
    ("bankcard", "6" * 17),
]


def main():
    ok, bad = 0, []
    for name, sample in CASES:
        pat = dict(pii_scan.PATTERNS)[name]
        m = pat.search(sample)
        if m:
            ok += 1
            print("[PASS] %s 样例被命中：%s" % (name, m.group(0)[:4] + "****"))
        else:
            bad.append(name)
            print("[FAIL] %s 样例未被命中" % name)
    clean = ("stat_date=2026-11-01 feature_code=contract_extract adoption_bp=6316 "
             "edit_ratio_bp_mean=3152")
    fp = [n for n, p in pii_scan.PATTERNS if p.search(clean)]
    if fp:
        bad.append("false_positive:" + ",".join(fp))
        print("[FAIL] 正常输出文本被误报：%s" % fp)
    else:
        print("[PASS] 正常输出文本 0 命中")
    print("\nSELFTEST  %d/%d 命中 | 误报 %d | 结论 %s" % (
        ok, len(CASES), len(fp), "PASS" if not bad else "FAIL"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
