# -*- coding: utf-8 -*-
"""PII 扫描器自测：每条模式必须命中一条违规样例，业务文本必须 0 误报。

没有这一步，「hits=0」可能只是正则写错恒不命中。
样例用字符串拼接写，避免自测脚本自身被打成命中。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.pii_scan import PATTERNS, REAL_ENTITIES  # noqa: E402

POSITIVE = {
    "mobile": "电话 138" + "00138000",
    "idcard": "证件 3101" + "0119900101" + "1234",
    "email": "邮箱 zhang" + "." + "san" + "@" + "fict.example.invalid",
    "bankcard": "卡号 6222" + "0212" + "3456" + "7890",
}
ENTITY_SAMPLE = "阿" + "里" + "巴巴"
NEGATIVE = ["这是一条虚构的回复", "finish_reason 归一为 stop",
            "chatcmpl-fict-alpha-001", "base_url: https://alpha.fict.example.invalid/v1",
            "usage 估算为 51 token"]


def main():
    hit = 0
    miss = []
    for kind, rx in PATTERNS:
        s = POSITIVE.get(kind)
        if s is not None and rx.search(s):
            hit += 1
        else:
            miss.append(kind)
    if not REAL_ENTITIES.search(ENTITY_SAMPLE):
        miss.append("entity")
    false_pos = [t for t in NEGATIVE
                 if any(rx.search(t) for _, rx in PATTERNS) or REAL_ENTITIES.search(t)]
    print("SELFTEST %d/%d 命中 | 误报 %d" % (hit + (0 if "entity" in miss else 1),
                                           len(PATTERNS) + 1, len(false_pos)))
    if miss:
        print("MISS %s" % miss)
    for t in false_pos:
        print("FALSE POSITIVE %r" % t)
    return 0 if (not miss and not false_pos) else 1


if __name__ == "__main__":
    sys.exit(main())
