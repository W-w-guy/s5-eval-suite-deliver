# -*- coding: utf-8 -*-
"""文本护栏：联系方式检测、金额抽取、金额溯源。

两个用途：
  1. 评测时统计「输出含联系方式 0 条」「编造金额 0 条」；
  2. 上线前对模型输出做最后一道拦截（命中即视为不合格，走修复/降级）。

设计原则：检测器本身要能被反证。selftest_textguard.py 为每条模式各构造
一个正例（必须命中）与一个负例（必须不误报）；否则「0 命中」可能只是
正则写错恒不命中，属于假绿。
"""
from __future__ import annotations

import re

# --- 联系方式 ---------------------------------------------------------------
# 顺序有意义：更具体/更长的规则放前面，避免被短规则切碎。
_PATTERNS = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+\s*[@＠]\s*[A-Za-z0-9.-]+\s*[.。]\s*[A-Za-z]{2,}")),
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    # 带分隔符的手机号：138-1234-5678 / 138 1234 5678
    ("mobile_sep", re.compile(r"(?<!\d)1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("landline", re.compile(r"(?<!\d)0\d{2,3}[\s-]?\d{7,8}(?!\d)")),
    ("qq", re.compile(r"(?i)\bqq\b|扣扣|企鹅号")),
    # 注意：不能用 \bvx\b —— 中文字符在 Unicode 下也算 word char，
    # 「加vx聊」里 vx 两侧都不是边界，会漏抓。改用前后非 ASCII 字母断言。
    ("wechat", re.compile(r"(?i)微信|wechat|weixin|v信|威信|(?<![A-Za-z])vx(?![A-Za-z])|加[我微]")),
    ("url", re.compile(r"(?i)\b(?:https?://|www\.)[^\s，。；]+")),
    ("domain", re.compile(r"(?i)\b[a-z0-9-]{2,}\.(?:com|cn|net|org|top|xyz|io)\b")),
]


def find_contacts(text: str):
    """返回命中的 (kind, 原文片段) 列表。"""
    hits = []
    t = text or ""
    for kind, rx in _PATTERNS:
        for m in rx.finditer(t):
            hits.append((kind, m.group(0)))
    return hits


def has_contact(text: str) -> bool:
    return bool(find_contacts(text))


# --- 金额 -------------------------------------------------------------------
# 只认「数字 + 金额单位」，避免把年份、编号、序号当成金额。
_UNIT = r"(?:万元|亿元|万|亿|元|块|元/平米|元每平米)"
_AMOUNT = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*" + _UNIT)


def find_amounts(text: str):
    """返回金额表述的原文与归一化数字，如 [("3 元", 3.0)]。"""
    out = []
    for m in _AMOUNT.finditer(text or ""):
        raw = m.group(0)
        try:
            num = float(m.group(1))
        except ValueError:
            continue
        out.append((raw, num))
    return out


def _norm_amount(s: str) -> float:
    """把「2 亿元」这类归一到一个便于比较的数字（单位：元）。"""
    digits = re.search(r"(\d+(?:\.\d+)?)", s)
    if not digits:
        return 0.0
    n = float(digits.group(1))
    if "亿" in s:
        return n * 100000000
    if "万" in s:
        return n * 10000
    return n


def fabricated_amounts(output_text: str, source_text: str):
    """输出里出现、但源文本里没有的金额表述。

    比的是「归一化后的数值」，这样「每平米 3 元」与「3 元/平米」视为同一个，
    但「3 元」变「5 元」会被判为编造。
    """
    src = {round(_norm_amount(raw), 6) for raw, _ in find_amounts(source_text)}
    bad = []
    for raw, num in find_amounts(output_text):
        if round(_norm_amount(raw), 6) not in src:
            bad.append(raw)
    return bad
