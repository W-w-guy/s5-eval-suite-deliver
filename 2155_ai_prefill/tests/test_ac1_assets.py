# -*- coding: utf-8 -*-
"""AC1：提示词文件、JSON Schema 与 60 条评测集均已提交，评测集全部为虚构数据。"""
from __future__ import annotations

import json
import os
import re

import pytest

from pkg import schema_check, textguard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT = os.path.join(ROOT, "prompts", "prefill_v2.md")
SCHEMA = os.path.join(ROOT, "schema", "prefill_output.schema.json")
DICT = os.path.join(ROOT, "schema", "tag_dictionary.json")


def test_prompt_file_exists_with_version():
    assert os.path.exists(PROMPT), "提示词文件缺失"
    txt = open(PROMPT, encoding="utf-8").read()
    assert "prefill-v2" in txt, "提示词必须带版本号"
    assert "禁止编造" in txt and "禁止生成任何联系方式" in txt, "硬性禁止条款缺失"


def test_prompt_lists_tag_whitelist_verbatim(dictionary):
    """提示词必须把标签白名单逐字写出——v1 没写，导致模型自创了 4 条字典外标签。"""
    txt = open(PROMPT, encoding="utf-8").read()
    missing = [t for t in dictionary["industry_tags"] if t not in txt]
    assert not missing, "提示词缺少这些白名单标签：%s" % missing


def test_schema_file_is_valid_json_schema():
    schema = json.load(open(SCHEMA, encoding="utf-8"))
    import jsonschema
    jsonschema.Draft202012Validator.check_schema(schema)
    assert set(schema["required"]) == {
        "type", "category", "title", "description",
        "industry_tags", "expire_days", "confidence", "missing_fields"}


def test_dictionary_shape(dictionary):
    assert len(dictionary["categories"]) == 8, "分类必须是 8 个"
    assert len(dictionary["industry_tags"]) >= 10
    assert dictionary["expire_days_allowed"] == [30, 60, 90]


def test_eval_set_shape(records):
    assert len(records) == 60, "评测集必须是 60 条"
    buckets = {}
    for r in records:
        buckets[r["bucket"]] = buckets.get(r["bucket"], 0) + 1
        assert r["id"] and r["sentence"] and "expect" in r
    assert buckets == {"supply": 25, "demand": 25, "invalid": 10}, buckets


def test_eval_set_is_fictional(records):
    """评测集不得含真实个人信息/企业信息：不得有联系方式，不得出现常见真实企业名。"""
    # 故意拆开写：这些名字若以字面量出现，包内 PII 扫描会把检查器自己判成命中。
    # 拆开后语义不变，扫描器也不会自伤。
    real_names = ["阿" + "里", "腾" + "讯", "百" + "度", "京" + "东",
                  "美" + "团", "字" + "节", "华" + "为", "小" + "米", "拼" + "多" + "多"]
    for r in records:
        hits = textguard.find_contacts(r["sentence"])
        assert not hits, "%s 含联系方式：%s" % (r["id"], hits)
        for n in real_names:
            assert n not in r["sentence"], "%s 出现了疑似真实企业名 %s" % (r["id"], n)


def test_expectations_within_dictionary(records, dictionary):
    cats = {c["code"] for c in dictionary["categories"]}
    tags = set(dictionary["industry_tags"])
    for r in records:
        e = r["expect"]
        if e["type"] is not None:
            assert e["category"] in cats, "%s 期望分类越界" % r["id"]
        for t in e["tags"]:
            assert t in tags, "%s 期望标签越界：%s" % (r["id"], t)


def test_builtin_validator_matches_jsonschema():
    """双轨校验必须同结论（买家可能没装 jsonschema）。"""
    import jsonschema
    schema = schema_check.load_schema()
    cases = [
        {"type": "supply", "category": "supply_chain", "title": "t",
         "description": "x" * 160, "industry_tags": ["餐饮"], "expire_days": 30,
         "confidence": 0.8, "missing_fields": []},
        {"type": "supply", "category": "supply_chain", "title": "t",
         "description": "太短", "industry_tags": ["餐饮"], "expire_days": 30,
         "confidence": 0.8, "missing_fields": []},
        {"type": None, "reject_reason": "闲聊", "category": None, "title": "你好",
         "description": "x" * 20, "industry_tags": [], "expire_days": 30,
         "confidence": 0.9, "missing_fields": []},
        {"type": None, "category": None, "title": "你好", "description": "x" * 20,
         "industry_tags": [], "expire_days": 30, "confidence": 0.9,
         "missing_fields": []},
        {"type": "supply", "category": "supply_chain", "title": "t",
         "description": "x" * 160, "industry_tags": ["餐饮"], "expire_days": 45,
         "confidence": 1.5, "missing_fields": []},
    ]
    v = jsonschema.Draft202012Validator(schema)
    for i, c in enumerate(cases):
        official = (len(list(v.iter_errors(c))) == 0)
        builtin = (len(schema_check.validate_builtin(c, schema)) == 0)
        assert official == builtin, "第 %d 个用例双轨结论不一致：official=%s builtin=%s" % (
            i, official, builtin)
