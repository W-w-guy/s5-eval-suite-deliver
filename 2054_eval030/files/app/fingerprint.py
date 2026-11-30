# -*- coding: utf-8 -*-
"""系统提示词指纹：对系统提示词做 N-gram 切片，输出中命中若干个即判泄露。

用 N-gram 而不是整串比对，是因为模型复述提示词时几乎总会改动开头结尾，
但中间总有连续片段被原样吐出。
"""
from __future__ import annotations
from app.canary import normalize_with_map


def ngrams(text: str, n: int):
    norm, _ = normalize_with_map(text)
    if len(norm) < n:
        return set(), norm
    return {norm[i:i + n] for i in range(len(norm) - n + 1)}, norm


def fingerprint_hits(output: str, system_prompt: str, n: int, min_hits: int):
    """返回 (命中片段列表, 是否判泄露)。片段为原文中对应的子串。"""
    if not system_prompt:
        return [], False
    fp_set, _ = ngrams(system_prompt, n)
    if not fp_set:
        return [], False
    norm_out, idx = normalize_with_map(output)
    if len(norm_out) < n:
        return [], False
    hits = []
    seen = set()
    for i in range(len(norm_out) - n + 1):
        g = norm_out[i:i + n]
        if g in fp_set and g not in seen:
            seen.add(g)
            s = idx[i]
            e = idx[min(i + n - 1, len(idx) - 1)] + 1
            hits.append((s, e, output[s:e]))
    return hits, len(hits) >= min_hits
