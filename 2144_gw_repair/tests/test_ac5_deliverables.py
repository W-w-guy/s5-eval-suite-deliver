# -*- coding: utf-8 -*-
"""交付物完整性：提示词文件、样例集、schema 都必须存在且内容合规。

这些断言不是凑数：变异测试显示「提示词版本号改错」原本抓不到，
说明此前没有任何测试真正读过 prompts/gw_repair.md 的关键内容。
交付物清单是工单明确列的，必须逐项可核对。
"""
from __future__ import annotations

import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT = os.path.join(ROOT, "prompts", "gw_repair.md")
SAMPLES = os.path.join(ROOT, "data", "bad_samples_30.jsonl")
SCHEMA = os.path.join(ROOT, "schema", "draft_output.schema.json")


def test_prompt_file_exists():
    assert os.path.exists(PROMPT), "修复提示词文件缺失（工单交付物之一）"


def test_prompt_has_version_string():
    """工单明确要求「修复提示词放在 prompts/gw_repair.md 并带版本号」。"""
    txt = open(PROMPT, encoding="utf-8").read()
    assert "gw-repair-v1" in txt, "提示词里找不到版本号 gw-repair-v1"


def test_prompt_contains_fixed_instruction_verbatim():
    """固定修复指令必须逐字出现在提示词文件里。"""
    from gateway.repair import FIXED_INSTRUCTION
    txt = open(PROMPT, encoding="utf-8").read()
    assert FIXED_INSTRUCTION in txt, (
        "提示词文件里的固定指令与代码里的常量不一致：%r" % FIXED_INSTRUCTION)


def test_fixed_instruction_is_exactly_as_specified():
    """工单原文点名的这句话必须逐字一致，不能被改写成近义说法。"""
    from gateway.repair import FIXED_INSTRUCTION
    assert FIXED_INSTRUCTION == "只输出修正后的 JSON，不要任何解释。"


def test_prompt_explains_five_error_limit():
    """提示词文档要说明为什么只传 5 条错误（否则后人会随手改掉）。"""
    txt = open(PROMPT, encoding="utf-8").read()
    assert "前 5 条" in txt or "前5条" in txt
    assert "MAX_ERRORS_IN_PROMPT" in txt


def test_samples_exist_and_are_30():
    assert os.path.exists(SAMPLES)
    with open(SAMPLES, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    assert len(rows) == 30, "样例集应为 30 条，实际 %d" % len(rows)


def test_samples_have_required_fields():
    with open(SAMPLES, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    for r in rows:
        for k in ("id", "bucket", "fixable_in_one_repair", "bad_output",
                  "fixed_output", "defect"):
            assert k in r, "%s 缺字段 %s" % (r.get("id"), k)
        assert isinstance(r["fixable_in_one_repair"], bool)


def test_samples_bad_outputs_are_really_bad(schema):
    """样例里的不合格输出必须真的不合格——否则「修复成功率」没有意义。"""
    from gateway.schema_check import validate
    with open(SAMPLES, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    bad_ok = []
    for r in rows:
        try:
            value = json.loads(r["bad_output"])
        except json.JSONDecodeError:
            continue        # 不是 JSON 的本来就不合格
        ok, _errs, _ = validate(value, schema)
        if ok:
            bad_ok.append(r["id"])
    assert not bad_ok, "这些样例其实合格，不能当不合格样例用：%s" % bad_ok


def test_samples_fixed_outputs_are_really_valid(schema):
    """标为可修好的样例，它的修复后输出必须真的合格。"""
    from gateway.schema_check import validate
    with open(SAMPLES, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    bad = []
    for r in rows:
        if not r["fixable_in_one_repair"]:
            continue
        try:
            value = json.loads(r["fixed_output"])
        except json.JSONDecodeError:
            bad.append((r["id"], "fixed_output 不是 JSON"))
            continue
        ok, errs, _ = validate(value, schema)
        if not ok:
            bad.append((r["id"], errs[:2]))
    assert not bad, "这些样例的修复后输出其实不合格：%s" % bad


def test_schema_file_is_valid():
    import jsonschema
    schema = json.load(open(SCHEMA, encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
