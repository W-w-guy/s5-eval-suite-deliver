# -*- coding: utf-8 -*-
"""AC3：修复调用的 token 计入该功能用量（单元测试断言计数增加）。

要点：用量不能由被测实现自报「我加过了」，而要**外部可核**——
假模型每次返回固定的 usage，那么总用量必须等于 次数 x 单次值。
这样「有没有真加进去」是可算术验证的，不是看日志里写了什么。
"""
from __future__ import annotations

import json

import pytest

from gateway import repair as R
from gateway.types import GwError, Usage
from tests.conftest import ScriptedProvider

BAD = json.dumps({"type": "supply"}, ensure_ascii=False)


def good_json():
    from tests.test_ac1_first_fix import good_json as g
    return g()


def test_usage_accumulates_over_two_calls(base_messages):
    """首次不合格 + 修复合格 = 2 次调用，用量必须翻倍。"""
    prov = ScriptedProvider({"m-primary": [BAD, good_json()]},
                            usage_per_call=(100, 20))
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    out = pipe.run(base_messages)
    u = out["log"].usage
    assert u.prompt_tokens == 200, "prompt 应为 2x100，实际 %d" % u.prompt_tokens
    assert u.completion_tokens == 40
    assert u.total_tokens == 240
    assert u.estimated is False


def test_usage_accumulates_over_three_calls(base_messages):
    """三步全失败 = 3 次调用，用量必须三倍，且失败也要计入。"""
    prov = ScriptedProvider({"m-primary": [BAD], "m-backup": [BAD]},
                            usage_per_call=(100, 20))
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    u = ei.value.detail["usage"]
    assert u["prompt_tokens"] == 300, "失败路径的用量也必须累加，实际 %d" % u["prompt_tokens"]
    assert u["total_tokens"] == 360
    log = ei.value.detail["log"]
    assert log["usage"]["prompt_tokens"] == 300


def test_usage_single_call_when_valid_first_time(base_messages):
    """反证：首次合格时用量只有一份，不能凭空多算。"""
    prov = ScriptedProvider({"m-primary": [good_json()]}, usage_per_call=(100, 20))
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    out = pipe.run(base_messages)
    assert out["log"].usage.prompt_tokens == 100
    assert out["log"].usage.total_tokens == 120


def test_usage_is_not_shared_between_runs(base_messages):
    """两次独立运行的用量必须各自计算，不能累加到同一个对象上。"""
    prov = ScriptedProvider({"m-primary": [good_json()]}, usage_per_call=(100, 20))
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    out1 = pipe.run(base_messages)
    prov.calls.clear()
    prov.script["m-primary"] = [good_json()]
    out2 = pipe.run(base_messages)
    assert out1["log"].usage.prompt_tokens == 100
    assert out2["log"].usage.prompt_tokens == 100, (
        "第二次运行的用量被上一次污染了：%d" % out2["log"].usage.prompt_tokens)


def test_estimated_flag_propagates(base_messages):
    """任一轮是估算值，合计就必须标记为估算——不能把估算伪装成精确。"""
    class EstProvider(ScriptedProvider):
        def __call__(self, model, messages):
            text, _u, actual = super().__call__(model, messages)
            return text, Usage(prompt_tokens=10, completion_tokens=5,
                               total_tokens=15, estimated=True), actual

    prov = EstProvider({"m-primary": [BAD, good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    out = pipe.run(base_messages)
    assert out["log"].usage.estimated is True


def test_usage_add_is_correct():
    """Usage.add 本身的行为用具体数字钉住。"""
    a = Usage(prompt_tokens=10, completion_tokens=2, total_tokens=12, estimated=False)
    b = Usage(prompt_tokens=30, completion_tokens=6, total_tokens=36, estimated=True)
    a.add(b)
    assert (a.prompt_tokens, a.completion_tokens, a.total_tokens) == (40, 8, 48)
    assert a.estimated is True


def test_call_log_attempts_matches_observed_calls(base_messages):
    """日志里的 attempts 必须等于假模型实际被调用的次数。"""
    prov = ScriptedProvider({"m-primary": [BAD, good_json()]},
                            usage_per_call=(100, 20))
    pipe = R.RepairPipeline(prov, primary_model="m-primary")
    out = pipe.run(base_messages)
    assert out["log"].attempts == len(prov.calls) == 2
