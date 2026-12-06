# -*- coding: utf-8 -*-
"""AC2：嵌套 JSON 中只改一个字段时，幅度只按该字段距离计算。

判据不是「结果看着差不多」，而是：
  ① changed_paths 里只有那一个路径；② total_distance 恰等于该字段的编辑距离；
  ③ 分母恰等于 AI 原稿所有叶子字符数之和。
"""
import json

import pytest

import editmetrics as em

AI = {
    "basic": {"name": "东区示例贸易", "industry": "贸易"},
    "contact": {"phone": "139-0000-0001", "address": "示例路 1 号"},
    "tags": ["会员", "活跃"],
}


def test_flatten_paths():
    flat = em.flatten(AI)
    assert flat == {
        "basic.name": "东区示例贸易",
        "basic.industry": "贸易",
        "contact.phone": "139-0000-0001",
        "contact.address": "示例路 1 号",
        "tags[0]": "会员",
        "tags[1]": "活跃",
    }
    assert sum(len(v) for v in flat.values()) == 6 + 2 + 13 + 7 + 2 + 2   # 「示例路 1 号」7 字


def test_only_one_nested_field_changed():
    final = json.loads(json.dumps(AI, ensure_ascii=False))
    final["basic"]["name"] = "东区示例贸易公司"
    r = em.measure(AI, final)
    assert [d["path"] for d in r["changed_paths"]] == ["basic.name"]
    assert r["changed_paths"][0]["distance"] == 2
    assert r["total_distance"] == 2
    assert r["ai_chars"] == 32
    # 手算：2 / 32 × 10000 = 625.00 → 625
    assert r["edit_ratio_bp"] == 625
    assert r["tier"] == "minor"


def test_only_one_array_element_changed():
    final = json.loads(json.dumps(AI, ensure_ascii=False))
    final["tags"][1] = "沉默"
    r = em.measure(AI, final)
    assert [d["path"] for d in r["changed_paths"]] == ["tags[1]"]
    assert r["total_distance"] == 2          # 活跃 → 沉默，两个字都换


def test_no_cross_field_matching():
    """把一个字段里的字挪到另一个字段，不算「相同」。"""
    a = {"x": "abc", "y": "def"}
    f = {"x": "def", "y": "abc"}
    r = em.measure(a, f)
    assert r["total_distance"] == 6          # 两个字段各 3，不做跨字段匹配
    assert {d["path"] for d in r["changed_paths"]} == {"x", "y"}


def test_added_and_removed_fields_counted():
    a = {"a": "abc", "b": "de"}
    f = {"a": "abc", "c": "fg"}
    r = em.measure(a, f)
    paths = {d["path"] for d in r["changed_paths"]}
    assert paths == {"b", "c"}
    assert r["total_distance"] == 2 + 2      # 删除 de 计 2，新增 fg 计 2


def test_ai_chars_is_sum_of_leaf_lengths():
    r = em.measure(AI, AI)
    assert r["ai_chars"] == 32
    assert r["total_distance"] == 0
    assert r["edit_ratio_bp"] == 0


def test_nested_identical_returns_zero():
    assert em.edit_ratio_bp(AI, json.loads(json.dumps(AI))) == 0
