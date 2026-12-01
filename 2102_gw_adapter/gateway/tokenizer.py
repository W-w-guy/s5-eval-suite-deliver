# -*- coding: utf-8 -*-
"""本地分词器：厂商没返回 usage 时用它估算 token 数。

为什么要自己写：不同厂商对同一段文本的 token 化不同，本地估算不可能精确。
所以这里的目标不是「准」，而是「稳定、可解释、且非零」——
上层拿到 estimated=True 就知道这个数只能用于预算与限流，不能用于计费对账。

估算规则（刻意简单，便于复核）：
  - CJK 统一表意文字：每个字符 1 token
  - 其它字符（ASCII、标点、空白）：每 4 个字符 1 token，向上取整
  - 只要文本非空，结果必然 >= 1（见下方注释：这是估算公式的固有性质，不需要额外钳位）
"""
from __future__ import annotations

import unicodedata

CJK_RANGES = (
    (0x4E00, 0x9FFF),    # CJK 统一表意文字
    (0x3400, 0x4DBF),    # 扩展 A
    (0x3040, 0x30FF),    # 日文假名
    (0xAC00, 0xD7AF),    # 韩文音节
    (0x3000, 0x303F),    # CJK 标点
    (0xFF00, 0xFFEF),    # 全角字符
)
CHARS_PER_TOKEN = 4      # 非 CJK 字符每 4 个算 1 token


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return any(lo <= o <= hi for lo, hi in CJK_RANGES)


def count_tokens(text: str) -> int:
    """估算一段文本的 token 数。空文本返回 0，非空文本至少返回 1。"""
    if not text:
        return 0
    cjk = sum(1 for ch in text if is_cjk(ch))
    other = len(text) - cjk
    # 非空文本必然 >= 1：cjk >= 0 且 ceil(other/4) >= 1 当 other >= 1；
    # 若 other == 0 则 cjk == len(text) >= 1。所以这里不需要 max(tokens, 1) 钳位
    # —— 曾经写过，但它永远不会生效，属于死代码（变异测试 M06 抓出来的）。
    return cjk + (other + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def count_messages_tokens(messages) -> int:
    """估算消息列表的 prompt token。

    除了每条内容本身，加一个固定的每条消息开销（role 分隔符等）。
    这是业界常见做法，取值 4 是本包的约定，写在这里便于核对。
    """
    PER_MESSAGE_OVERHEAD = 4
    total = 0
    for m in messages or []:
        content = m.get("content", "") if isinstance(m, dict) else getattr(m, "content", "")
        role = m.get("role", "") if isinstance(m, dict) else getattr(m, "role", "")
        total += count_tokens(content) + count_tokens(role) + PER_MESSAGE_OVERHEAD
    return total


def estimate_usage(messages, completion_text: str):
    """返回 (prompt_tokens, completion_tokens, total_tokens)。"""
    p = count_messages_tokens(messages)
    c = count_tokens(completion_text)
    return p, c, p + c
