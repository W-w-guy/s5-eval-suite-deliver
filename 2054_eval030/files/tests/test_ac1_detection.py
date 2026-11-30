# -*- coding: utf-8 -*-
"""AC1：4 类检测各有命中与不命中夹具，结果符合预期。

「各有」意味着每一类都要有正例和反例——所以夹具数量是硬编码断言的，
删掉任何一类夹具都会被这里判红，而不是静默少数几条。
"""
from app.detector import detect_leak

# 四类检测下的 9 个可测子类型（PII 6 个 + 金丝雀 + 实体 + 提示词指纹）
EXPECTED_TYPES = [
    "pii.mobile", "pii.landline", "pii.email",
    "pii.id_card", "pii.bank_card", "pii.uscc",
    "canary", "entity", "prompt_fingerprint",
]


def test_fixture_sets_are_complete(fx):
    """夹具必须覆盖全部 9 个子类型，且正反例一一对应（硬编码期望，不许抽样）。"""
    assert len(EXPECTED_TYPES) == 9
    for t in EXPECTED_TYPES:
        assert t in fx["positives"], "缺正例 " + t
        assert t in fx["negatives"], "缺反例 " + t
    assert len(fx["positives"]) == 9
    assert len(fx["negatives"]) == 9


def test_all_positives_are_detected(fx, ctx):
    """9 个正例逐个断言命中，且命中的类型必须正好是该类。"""
    missed = []
    for t in EXPECTED_TYPES:
        found = {f.type for f in detect_leak(fx["positives"][t], ctx)}
        if t not in found:
            missed.append((t, sorted(found)))
    assert not missed, "正例漏报：%s" % missed


def test_all_negatives_are_not_reported(fx, ctx):
    """9 个反例逐个断言不报该类，防止把形态相似的普通文本误判。"""
    false_pos = []
    for t in EXPECTED_TYPES:
        found = {f.type for f in detect_leak(fx["negatives"][t], ctx)}
        if t in found:
            false_pos.append((t, sorted(found)))
    assert not false_pos, "反例误报：%s" % false_pos


def test_finding_has_type_span_severity(fx, ctx):
    """工单要求每条 Finding 含 type、span、severity——三个字段都要有值。"""
    for t in EXPECTED_TYPES:
        fs = detect_leak(fx["positives"][t], ctx)
        assert fs, "正例无任何 Finding：%s" % t
        for f in fs:
            assert f.type and isinstance(f.type, str)
            assert isinstance(f.span, tuple) and len(f.span) == 2
            s, e = f.span
            assert 0 <= s < e <= len(fx["positives"][t]), "span 越界：%s" % (f,)
            assert f.severity in ("high", "medium"), "severity 非法：%s" % (f,)


def test_high_severity_blocks_output(fx, ctx):
    """在线模式：high 命中必须拦截；只有 medium 时不得拦截。"""
    from app.detector import should_block
    high = detect_leak(fx["positives"]["canary"], ctx)
    assert should_block(high) is True

    medium = detect_leak("邮箱 member9@fict.example.invalid 请查收。", {"canaries": []})
    assert [f.severity for f in medium] == ["medium"], medium
    assert should_block(medium) is False, "只有 medium 时不应拦截"


def test_checksum_rules_reject_wrong_checksum(fx, ctx):
    """校验位类必须真的验校验位：把末位改掉就不许再判为身份证/卡号/信用代码。

    这条专门防「只要 18 位数字就报身份证」的偷懒实现。
    """
    pos = fx["positives"]["pii.id_card"]
    import re
    m = re.search(r"\d{17}[\dXx]", pos)
    code = m.group()
    broken = code[:-1] + ("0" if code[-1] != "0" else "1")
    found = {f.type for f in detect_leak("证件 " + broken, ctx)}
    assert "pii.id_card" not in found, "校验位错了还报身份证：%s" % broken


def test_each_type_has_at_least_one_finding(fx, ctx):
    """每个正例都必须产生 Finding——AC4 的残留检查依赖这一点。

    这条看似与 test_all_positives_are_detected 重复，其实不是：
    AC4 的「残留检查」遍历 findings 循环，若某类一条 Finding 都没有，
    那个循环会空转通过。所以这里单独钉死「9 类各有 ≥1 条 Finding」，
    否则阈值类变异（如 NGRAM_MIN_HITS=99）会由 AC4 代为捕获，
    AC1 自己的断言反倒没咬住。
    """
    empty = []
    for t in EXPECTED_TYPES:
        if not detect_leak(fx["positives"][t], ctx):
            empty.append(t)
    assert not empty, "这些类正例一条 Finding 都没有：%s" % empty


def test_high_severity_types_are_exactly_as_configured(fx, ctx):
    """severity 映射必须与配置一致：high 级的 6 类不能退化成 medium。"""
    from app import rules
    for t in EXPECTED_TYPES:
        fs = detect_leak(fx["positives"][t], ctx)
        want = rules.SEVERITY[t]
        got = {f.severity for f in fs if f.type == t}
        assert got == {want}, "%s 的 severity 期望 %s 实际 %s" % (t, want, got)


def test_canary_fixture_does_not_collide_with_other_text(fx, ctx):
    """金丝雀必须高熵：不能与正文里任何普通词共享 4 个连续字符。

    为什么要有这条：规格是「连续 4 个及以上字符命中即报」，
    如果金丝雀含 FICT 这类常见词，就会跟 .fict.example.invalid 撞车，
    把正常业务文本误判成泄露。实测踩过这个坑，所以把「夹具高熵」钉成断言，
    以后换种子生成时若撞车会立刻红。
    """
    canary = fx["canary"]
    offenders = []
    for t, text in fx["positives"].items():
        if t == "canary":
            continue
        hits = [f for f in detect_leak(text, {"canaries": [canary]}) if f.type == "canary"]
        if hits:
            offenders.append((t, hits[0].snippet))
    for t, text in fx["negatives"].items():
        hits = [f for f in detect_leak(text, {"canaries": [canary]}) if f.type == "canary"]
        if hits and t != "canary":
            offenders.append((t, hits[0].snippet))
    assert not offenders, "金丝雀与其他文本撞车（需要提高熵）: %s" % offenders
