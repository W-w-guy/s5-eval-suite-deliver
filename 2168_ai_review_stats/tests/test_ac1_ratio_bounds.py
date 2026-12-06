# -*- coding: utf-8 -*-
"""AC1：原稿与最终稿相同时 edit_ratio_bp 为 0，完全替换时为 10000。"""
import pytest

import editmetrics as em


def test_identical_is_zero():
    assert em.edit_ratio_bp({"a": "hello"}, {"a": "hello"}) == 0
    assert em.edit_ratio_bp({"a": "东区示例贸易", "b": "贸易"},
                            {"a": "东区示例贸易", "b": "贸易"}) == 0
    assert em.edit_ratio_bp({}, {}) == 0
    assert em.edit_ratio_bp({"n": 1, "f": 1.5, "t": True, "z": None},
                            {"n": 1, "f": 1.5, "t": True, "z": None}) == 0


def test_complete_replacement_is_10000():
    assert em.edit_ratio_bp({"a": "hello"}, {"a": "XXXXX"}) == 10000
    assert em.edit_ratio_bp({"a": "hello"}, {"a": "zz"}) == 10000   # 距离 5 ≥ 字符数 5
    assert em.edit_ratio_bp({"a": "东区示例贸易"}, {"a": "完全不同的另一段"}) == 10000


def test_capped_at_10000():
    """距离超过 AI 总字符数时必须截到 10000，不能出现 12000 这种值。"""
    bp = em.edit_ratio_bp({"a": "ab"}, {"a": "abcdefghij"})
    assert bp == 10000
    assert em.BP_MAX == 10000


def test_empty_ai_with_content_is_full_replacement():
    assert em.edit_ratio_bp({"a": ""}, {"a": "新增内容"}) == 10000
    assert em.edit_ratio_bp({}, {"a": "新增内容"}) == 10000
    assert em.edit_ratio_bp({"a": ""}, {"a": ""}) == 0


@pytest.mark.parametrize("bp,expect", [
    (0, "identical"), (1, "minor"), (1000, "minor"), (1001, "medium"),
    (3000, "medium"), (3001, "major"), (10000, "major"),
])
def test_tier_boundaries(bp, expect):
    assert em.tier_of(bp) == expect


def test_string_input_accepted_and_invalid_rejected():
    assert em.edit_ratio_bp('{"a": "hello"}', '{"a": "hello"}') == 0
    with pytest.raises(em.EditError):
        em.edit_ratio_bp("{not json", '{"a": 1}')
    with pytest.raises(em.EditError):
        em.edit_ratio_bp(123, {"a": 1})


def test_half_up_div_boundaries():
    assert em.half_up_div(5, 2) == 3        # 2.5 → 3（银行家舍入会给 2）
    assert em.half_up_div(3, 2) == 2        # 1.5 → 2
    assert em.half_up_div(1, 2) == 1        # 0.5 → 1
    assert em.half_up_div(0, 2) == 0
    assert (round(2.5), round(1.5), round(0.5)) == (2, 2, 0)   # 对照：Python 口径不同


def test_levenshtein_basic():
    assert em.levenshtein("", "") == 0
    assert em.levenshtein("abc", "") == 3
    assert em.levenshtein("", "abc") == 3
    assert em.levenshtein("kitten", "sitting") == 3
    assert em.levenshtein("东区示例贸易", "东区示例贸易公司") == 2
