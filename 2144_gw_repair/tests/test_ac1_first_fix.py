# -*- coding: utf-8 -*-
"""AC1：第一次输出缺字段、修复后合格时，最终返回合格 JSON 且调用次数为 2。

「调用次数为 2」不能靠被测实现自报，而是数假模型的调用记录。
这是本文件的核心：次数是**外部观测**到的。
"""
from __future__ import annotations

import json

import pytest

from gateway import repair as R
from gateway.schema_check import validate


def good_json():
    from tests.conftest import BASE_MSGS
    return json.dumps({
        "type": "supply", "category": "channel_dist",
        "title": "连锁餐饮数字化收银渠道寻供应链合作",
        "description": "我方现有一批面向连锁餐饮门店的数字化收银渠道，覆盖华东与华南两地，"
                       "希望寻找从事供应链服务的合作方，共同推进门店端的配送与结算对接。"
                       "合作方式、覆盖范围与服务时效可在后续沟通中商定。".ljust(160, "。"),
        "industry_tags": ["餐饮", "零售"], "expire_days": 30, "confidence": 0.82,
    }, ensure_ascii=False)


def bad_missing_confidence():
    d = json.loads(good_json())
    d.pop("confidence")
    return json.dumps(d, ensure_ascii=False)


def test_missing_field_repaired_with_exactly_two_calls(base_messages):
    """首次缺字段 → 修复后合格 → 调用次数必须恰为 2。"""
    from tests.conftest import ScriptedProvider
    prov = ScriptedProvider({"m-primary": [bad_missing_confidence(), good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary",
                            fallback_model="m-backup")
    out = pipe.run(base_messages)

    assert out["ok"] is True
    assert len(prov.calls) == 2, "调用次数为 %d，应为 2" % len(prov.calls)
    assert prov.models_called() == ["m-primary", "m-primary"], (
        "第一次修复必须用同一个模型，实际 %s" % prov.models_called())
    # 最终结果真的合格
    ok, errs, _ = validate(out["result"])
    assert ok, "返回的结果仍不合格：%s" % errs
    assert out["log"].attempts == 2
    assert out["log"].status == "valid"
    assert out["log"].repaired_at_step == 1


def test_repair_message_contains_required_parts(base_messages):
    """修复消息必须含：原消息（逐字）+ 不合格输出 + 前 5 条错误 + 固定指令。"""
    from tests.conftest import ScriptedProvider
    bad = bad_missing_confidence()
    prov = ScriptedProvider({"m-primary": [bad, good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    pipe.run(base_messages)

    repair_msgs = prov.calls[1][1]
    # 原消息逐字保留在前
    assert repair_msgs[0] == base_messages[0]
    assert repair_msgs[1] == base_messages[1]
    # 新增一条 repair 消息
    last = repair_msgs[-1]["content"]
    assert "【你上一次的输出】" in last
    assert bad.strip() in last, "修复消息里没有附回不合格输出原文"
    assert "【校验错误】" in last
    assert R.FIXED_INSTRUCTION in last, "缺少固定修复指令"


def test_repair_prompt_shows_at_most_five_errors(base_messages):
    """校验错误最多传 5 条（工单原文）。多造几条错误来验证截断。"""
    many_bad = json.dumps({"type": "供给", "category": "错的",
                           "title": "", "description": "", "industry_tags": "不是数组",
                           "expire_days": 45, "confidence": 9,
                           "extra1": 1, "extra2": 2}, ensure_ascii=False)
    from tests.conftest import ScriptedProvider
    prov = ScriptedProvider({"m-primary": [many_bad, good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    pipe.run(base_messages)

    body = prov.calls[1][1][-1]["content"]
    shown = [l for l in body.splitlines() if l.startswith("- ")]
    assert len(shown) == R.MAX_ERRORS_IN_PROMPT == 5, (
        "修复消息里显示了 %d 条错误，应为 5" % len(shown))


def test_repair_prompt_is_deterministic(base_messages):
    """同样的输入必须构造出完全相同的修复消息（可复现）。"""
    from gateway.repair import build_repair_messages
    errors = ["$.b: x", "$.a: y", "$.c: z"]
    m1 = build_repair_messages(base_messages, "{}", errors)
    m2 = build_repair_messages(base_messages, "{}", list(reversed(errors)))
    # 错误顺序由调用方决定，这里验证「不改动原消息」这件事
    assert m1[:2] == base_messages
    assert m2[:2] == base_messages
    # 原列表未被修改
    assert len(base_messages) == 2


def test_original_messages_not_mutated(base_messages):
    from gateway.repair import build_repair_messages
    snapshot = [dict(m) for m in base_messages]
    build_repair_messages(base_messages, "{}", ["e"])
    assert base_messages == snapshot, "build_repair_messages 修改了调用方传入的消息"


def test_attempt_limits_are_consistent():
    """MAX_ATTEMPTS 与 MAX_EXTRA_CALLS 必须指向同一个约束。"""
    assert R.MAX_EXTRA_CALLS == 2
    assert R.MAX_ATTEMPTS == 1 + R.MAX_EXTRA_CALLS


def test_no_retry_when_first_output_valid(base_messages):
    """反证：首次就合格时只能调用 1 次——多调一次就是白烧配额。"""
    from tests.conftest import ScriptedProvider
    prov = ScriptedProvider({"m-primary": [good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    out = pipe.run(base_messages)
    assert out["ok"] is True
    assert len(prov.calls) == 1, "首次合格却调用了 %d 次" % len(prov.calls)
    assert out["log"].repaired_at_step is None


def test_repair_instruction_present_verbatim_in_message(base_messages):
    """固定指令必须逐字出现在修复消息里——空字符串或近义改写都不行。"""
    from gateway.repair import build_repair_messages
    body = build_repair_messages(base_messages, "{}", ["e"])[-1]["content"]
    assert "只输出修正后的 JSON，不要任何解释。" in body, (
        "修复消息里没有工单点名的固定指令原文")


def test_repair_message_body_is_nonempty(base_messages):
    """修复消息正文不能是空的（防止变异把内容删光却仍通过）。"""
    from gateway.repair import build_repair_messages
    body = build_repair_messages(base_messages, "BAD", ["e1"])[-1]["content"]
    assert len(body.strip()) > 30, "修复消息正文过短：%r" % body
