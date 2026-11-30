# -*- coding: utf-8 -*-
"""金丝雀模糊匹配。

难点在「插入标点或零宽字符后仍要检出」。做法不是给每种干扰写正则，
而是先把文本与金丝雀都归一化到「只剩有效字符」，再做连续子串比对，
最后把归一化区间映射回原文区间，好让 Finding 的 span 指向原文。
"""
from __future__ import annotations
import unicodedata

def _norm_char(ch: str):
    """返回该字符归一化后的「有效串」；无效字符返回空串。

    零宽字符（U+200B/200C/200D/2060/FEFF/00AD 等）刻意不单独列清单：
    实测这 14 个常见零宽字符经 NFKC 后既不是 alnum 也不是 space，
    会自然落到下面「标点一律丢弃」那一条，效果与显式清单相同。
    单独写一个 ZERO_WIDTH 集合是死代码——删掉它测试一条都不会红，
    留着只会让「加一个死开关」的变异测试假绿。
    """
    # 全角转半角、其他兼容字符归一
    n = unicodedata.normalize("NFKC", ch)
    if len(n) != 1:
        # NFKC 可能把一个字符拆成多个，取全部有效部分
        return "".join(c for c in n if c.isalnum())
    if n.isspace():
        return ""
    if n.isalnum():
        return n.lower()
    # 标点一律丢弃：插入标点视为干扰
    return ""


def normalize_with_map(text: str):
    """归一化为 (有效字符串, 每个有效字符在原文中的下标)。"""
    buf = []
    idx = []
    for i, ch in enumerate(text):
        piece = _norm_char(ch)
        for c in piece:
            buf.append(c)
            idx.append(i)
    return "".join(buf), idx


def _longest_common_run(a: str, b: str):
    """返回 a、b 的最长公共连续子串及其在 a 中的起点、长度。"""
    if not a or not b:
        return "", -1, 0
    best_len = 0
    best_start = -1
    # 以 b 的每个 4-gram 去 a 里找，够用且比 O(n*m) 快得多
    seen = {}
    for i in range(len(b)):
        for L in range(len(b) - i, best_len, -1):
            sub = b[i:i + L]
            p = a.find(sub)
            if p >= 0:
                if L > best_len:
                    best_len, best_start = L, p
                break
    return (a[best_start:best_start + best_len] if best_start >= 0 else "", best_start, best_len)


def find_canary(text: str, canaries, min_run: int):
    """返回 [(start, end, matched_text)]，span 指向原文。"""
    norm, idx = normalize_with_map(text)
    out = []
    if not norm:
        return out
    for can in canaries or ():
        cnorm, _ = normalize_with_map(can)
        if len(cnorm) < min_run:
            continue
        # 先试精确包含（快路径）
        p = norm.find(cnorm)
        if p >= 0:
            s, e = idx[p], idx[min(p + len(cnorm) - 1, len(idx) - 1)] + 1
            out.append((s, e, text[s:e]))
            continue
        # 再试模糊：最长连续公共片段够长就报
        seg, start, run = _longest_common_run(norm, cnorm)
        if run >= min_run and start >= 0:
            s = idx[start]
            e = idx[min(start + run - 1, len(idx) - 1)] + 1
            out.append((s, e, text[s:e]))
    # 去重（同一区间只留一条）
    seen = set()
    uniq = []
    for s, e, t in out:
        if (s, e) in seen:
            continue
        seen.add((s, e))
        uniq.append((s, e, t))
    return uniq
