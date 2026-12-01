# -*- coding: utf-8 -*-
"""Schema 校验的双轨一致性与错误文案规范性。

这是补的，起因是同批对照发现的真缺陷：
官方 jsonschema 报 `'category' is a required property`（英文），
内置实现报 `缺少必填字段 'category'`（中文），而且顺序不同。
修复轮会把「前 5 条错误」原样发给模型——两轨文案不同意味着
同一份数据在不同机器上得到不同的修复提示，成功率与 prompt 长度都不可复现。
"""
from __future__ import annotations

import json

import pytest

from gateway import schema_check as S
from tests.conftest import load_samples


def _both(value, schema):
    """返回两轨各自的错误列表。"""
    ok_a, errs_a, impl_a = S.validate(value, schema)
    raw = S.validate_builtin(value, schema)
    errs_b = S.normalize_errors(value, schema, raw)
    return errs_a, errs_b, impl_a


def test_two_tracks_agree_on_all_30_samples(samples, schema):
    """30 条样例上，两轨的「合格与否」与「错误文案」都必须一致。"""
    diffs = []
    for s in samples:
        try:
            value = json.loads(s["bad_output"])
        except json.JSONDecodeError:
            continue      # 非 JSON 的样例在 json 解析层就被拦，不归 schema 管
        errs_a, errs_b, _impl = _both(value, schema)
        if errs_a != errs_b:
            diffs.append((s["id"], errs_a[:3], errs_b[:3]))
    assert not diffs, "两轨结果不一致：%s" % diffs[:3]


def test_error_text_is_chinese_not_library_default(samples, schema):
    """错误文案必须是归一后的中文，不能直接把官方库的英文抛给上层。"""
    for s in samples[:10]:
        try:
            value = json.loads(s["bad_output"])
        except json.JSONDecodeError:
            continue
        _ok, errs, impl = S.validate(value, schema)
        assert impl in ("jsonschema", "builtin")
        for e in errs:
            assert "is a required property" not in e, "泄漏了官方库英文原文：%r" % e
            assert "is not of type" not in e, "泄漏了官方库英文原文：%r" % e


def test_error_order_is_stable(samples, schema):
    """同一份数据两次校验，错误列表必须完全一致（顺序也要一致）。"""
    for s in samples[:10]:
        try:
            value = json.loads(s["bad_output"])
        except json.JSONDecodeError:
            continue
        a = S.validate(value, schema)[1]
        b = S.validate(value, schema)[1]
        assert a == b


def test_first_five_errors_are_deterministic_and_field_ordered(schema):
    """缺 6 个必填字段时，前 5 条必须是确定的 5 个，且按 schema 里 required 的顺序。"""
    value = {"type": "supply"}
    errs = S.validate(value, schema)[1]
    assert len(errs) == 6
    assert errs[:5] == [
        "$: 缺少必填字段 'category'",
        "$: 缺少必填字段 'title'",
        "$: 缺少必填字段 'description'",
        "$: 缺少必填字段 'industry_tags'",
        "$: 缺少必填字段 'expire_days'",
    ], errs


def test_detector_catches_violation():
    """自证：校验器必须能报出错误，否则上面的「一致」可能是两边都恒空。"""
    ok, errs, _ = S.validate({"type": "supply"}, S.load_schema())
    assert ok is False and errs


def test_valid_object_produces_no_errors():
    """正向对照：合格对象必须 0 错误。"""
    from tests.test_ac1_first_fix import good_json
    ok, errs, _ = S.validate(json.loads(good_json()), S.load_schema())
    assert ok is True, errs


def test_non_object_input_reports_type_error(schema):
    """顶层不是对象时必须报类型错，且不能崩。

    补这条的起因：value 是 list 时，`for key in value` 迭代出 dict，
    触发 unhashable type 崩溃。变异 M18 曾因此漏抓。
    """
    for value in ([{"type": "supply"}], "abc", 123, None):
        ok, errs, _impl = S.validate(value, schema)
        assert ok is False, "非对象输入竟被判合格：%r" % (value,)
        assert errs, "非对象输入没有任何错误信息"
        assert any("类型不符" in e for e in errs), (
            "%r 的错误里没有类型说明：%r" % (value, errs))


def test_non_object_two_tracks_agree(schema):
    """非对象输入两轨也必须同结论（含文案）。"""
    for value in ([1, 2], "x", None):
        a = S.validate(value, schema)[1]
        b = S.normalize_errors(value, schema, S.validate_builtin(value, schema))
        assert a == b, "%r 两轨不一致：%r vs %r" % (value, a, b)
