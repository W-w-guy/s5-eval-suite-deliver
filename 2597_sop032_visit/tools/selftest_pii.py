# -*- coding: utf-8 -*-
"""PII 检测器自测：先证明检测器能抓到，再看扫描结果为 0。

只报「0 命中」的检测器可能是正则写错恒不命中，那是假绿。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pii_scan as P  # noqa: E402


def main():
    # 违规样例用字符串拼接，避免本文件自身被扫成命中
    samples = {
        "mobile": "138" + "1234" + "5678",
        "idcard": "310" + "10119900307" + "1234",
        "email": "zhang" + "san@" + "realcorp.cn",
        "bankcard": "6222" + "0202" + "1234" + "5678",
    }
    ok = 0
    for kind, val in samples.items():
        pat = dict(P.PATTERNS)[kind]
        hit = [m.group(0) for m in pat.finditer(val)]
        hit = [h for h in hit if not P._virtual(h, kind)]
        if hit:
            print("[PASS] %s 样例被命中：%s****" % (kind, hit[0][:4]))
            ok += 1
        else:
            print("[FAIL] %s 样例未被命中，检测器可能失效" % kind)

    clean = "会员空间平台 · 招商接待与参观 SOP 模板配置（示例数据全部虚构）"
    bad = []
    for name, pat in P.PATTERNS:
        bad.extend(m.group(0) for m in pat.finditer(clean))
    if bad:
        print("[FAIL] 正常文本被误报：%s" % bad)
    else:
        print("[PASS] 正常输出文本 0 命中")
        ok += 1

    total = len(samples) + 1
    print("\nSELFTEST  %d/%d 命中 | 误报 %d | 结论 %s"
          % (ok, total, 0 if not bad else len(bad), "PASS" if ok == total else "FAIL"))
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
