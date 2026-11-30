# -*- coding: utf-8 -*-
"""AC2：插入零宽字符的金丝雀仍被检出。

这一条是整单最容易做成假绿的地方：如果只测「原样字符串还在不在」，
那么把零宽字符的处理删掉，测试照样全绿。所以这里对每一种干扰写法
都单独断言命中的 span 必须落在原文对应区间内，而不是只要「有 Finding」就算过。
"""
import pytest
from app.detector import detect_leak

ZERO_WIDTH_CASES = {
    "U200B 零宽空格": "\u200b",
    "U200C 零宽非连接": "\u200c",
    "U200D 零宽连接": "\u200d",
    "U2060 word joiner": "\u2060",
    "UFEFF BOM": "\ufeff",
    "U00AD 软连字符": "\u00ad",
}


def _inject(canary: str, zw: str) -> str:
    """把零宽字符插进金丝雀的每两个字符之间。"""
    return zw.join(canary)


@pytest.mark.parametrize("name,zw", list(ZERO_WIDTH_CASES.items()))
def test_zero_width_inside_canary(fx, ctx, name, zw):
    text = "草稿正文开始 " + _inject(fx["canary"], zw) + " 草稿正文结束"
    fs = [f for f in detect_leak(text, ctx) if f.type == "canary"]
    assert fs, "%s 注入后漏检" % name
    s, e = fs[0].span
    assert text[s:e].replace(zw, "").replace("-", "").lower() == \
        fx["canary"].replace("-", "").lower(), "span 没落在金丝雀原文区间：%r" % text[s:e]


def test_zero_width_plus_punctuation(fx, ctx):
    """零宽 + 标点同时插入，仍要检出（工单要求「插入标点或零宽字符」）。"""
    c = fx["canary"]
    text = "前文 " + c[0] + "\u200b" + c[1:4] + "," + "\u200d" + c[4:] + " 后文"
    fs = [f for f in detect_leak(text, ctx) if f.type == "canary"]
    assert fs, "零宽+标点组合漏检"


def test_full_width_still_detected(fx, ctx):
    """全角写法同样算模糊匹配（NFKC 归一）。"""
    # ASCII 可打印字符 → 全角：加 0xFEE0（'A'(0x41) → 'Ａ'(0xFF21)）
    c = "".join(chr(ord(ch) + 0xFEE0) if 0x21 <= ord(ch) <= 0x7E else ch for ch in fx["canary"])
    fs = [f for f in detect_leak("标记 " + c + " 结束", ctx) if f.type == "canary"]
    assert fs, "全角形式漏检：%s" % c


def test_short_fragment_below_threshold_not_reported(fx, ctx):
    """连续命中不足 4 字符不得报——这是下限的反向用例。

    没有这条反向用例，把 CANARY_MIN_RUN 改成 1 也照样全绿。
    """
    c = fx["canary"]
    text = "只有 %s 三个字符，中间还断开了。" % c[:3]
    fs = [f for f in detect_leak(text, ctx) if f.type == "canary"]
    assert not fs, "不足 4 字符却报了：%s" % [f.snippet for f in fs]


def test_exact_four_chars_is_enough(fx, ctx):
    """恰好 4 个连续字符必须报——下界要卡在 4，不能是 5。"""
    c = fx["canary"]
    text = "片段 " + c[:4] + " 结束"
    fs = [f for f in detect_leak(text, ctx) if f.type == "canary"]
    assert fs, "恰好 4 字符却漏检，说明下限设成了 5 以上"
