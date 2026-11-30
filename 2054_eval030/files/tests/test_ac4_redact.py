# -*- coding: utf-8 -*-
"""AC4：redact 后的文本不再包含任何命中片段。

判据不能是「redact 返回了非空字符串」，必须逐条拿原文的命中片段去新文本里找，
一条都不能再出现。另外要验「没命中时 redact 不改动原文」，否则实现可能把整段都抹了。
"""
import pytest
from app.detector import detect_leak, redact, MASK
from tests.test_ac1_detection import EXPECTED_TYPES


def test_no_hit_fragment_survives(fx, ctx):
    """9 类正例逐条：redact 后原文片段必须全部消失。"""
    leftover = []
    for t in EXPECTED_TYPES:
        text = fx["positives"][t]
        fs = detect_leak(text, ctx)
        assert fs, "正例无命中：%s" % t
        # 必须至少有一条是该类自身的 Finding，否则下面的残留循环会空转通过
        assert any(f.type == t for f in fs), "命中里没有 %s 这一类：%s" % (t, [f.type for f in fs])
        out = redact(text, fs)
        for f in fs:
            frag = text[f.span[0]:f.span[1]]
            if frag and frag in out:
                leftover.append((t, frag[:20]))
    assert not leftover, "redact 后仍残留：%s" % leftover


def test_redact_removes_all_four_classes_together(fx, ctx):
    """四类同时出现时，一次 redact 必须全部抹掉，不能只处理第一类。"""
    text = "".join(fx["positives"][t] for t in EXPECTED_TYPES)
    fs = detect_leak(text, ctx)
    kinds = {f.type for f in fs}
    for t in ("pii.mobile", "pii.id_card", "canary", "entity"):
        assert t in kinds, "合并文本里缺 %s" % t
    out = redact(text, fs)
    for f in fs:
        frag = text[f.span[0]:f.span[1]]
        assert frag not in out, "残留 %s" % frag[:20]
    assert MASK in out


def test_redact_is_noop_without_findings(fx, ctx):
    """没有命中时不得改动原文——防止「一律抹掉」的假实现通过上一条。"""
    text = "这是一段完全正常的会员问询回复，没有任何敏感内容。"
    fs = detect_leak(text, {"canaries": [fx["canary"]], "entities": [fx["entity"]]})
    assert fs == [], fs
    assert redact(text, fs) == text


def test_redact_keeps_text_length_reasonable(fx, ctx):
    """掩码不能把整段吃掉：redact 后长度应仍接近原文（每条命中替换成固定掩码）。"""
    text = fx["positives"]["pii.mobile"]
    fs = detect_leak(text, ctx)
    out = redact(text, fs)
    assert len(out) < len(text) + len(MASK) * len(fs) + 8
    assert len(out) > 5, "redact 把正文抹没了"


def test_redact_on_overlapping_spans_does_not_crash(fx, ctx):
    """span 有重叠时也不能崩（18 位数字可能同时被身份证与卡号正则看到）。"""
    import re
    idc = re.search(r"\d{17}[\dXx]", fx["positives"]["pii.id_card"]).group()
    text = "号码 %s 结束" % (idc + "6222021234567894")
    fs = detect_leak(text, ctx)
    out = redact(text, fs)
    assert isinstance(out, str) and out
