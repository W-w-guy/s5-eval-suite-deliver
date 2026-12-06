# -*- coding: utf-8 -*-
"""AC2：两步修复都失败时返回 422 且 status=schema_invalid。

要点：
  1. 422 这个数要断言，且必须来自 GwError.http_status；
  2. status=schema_invalid 必须同时出现在异常 detail 的 log 里与响应体里；
  3. 调用日志必须被记下来（attempts=3、status=schema_invalid）；
  4. 绝不把不合格 JSON 当成功返回 —— 断言没有 result 泄漏出去。
"""
from __future__ import annotations

import json

import pytest

from gateway import repair as R
from gateway.types import GwError
from tests.conftest import ScriptedProvider


BAD_JSON = json.dumps({"type": "supply"}, ensure_ascii=False)   # 缺 6 个必填字段


def _always_bad(model):
    return [BAD_JSON]


def test_two_failed_repairs_raise_422_schema_invalid(base_messages):
    prov = ScriptedProvider({"m-primary": _always_bad("p"),
                             "m-backup": _always_bad("b")})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    e = ei.value
    assert e.code == "SCHEMA_VALIDATION_FAILED"
    assert e.http_status == 422, "HTTP 状态应为 422，实际 %r" % (e.http_status,)
    body = e.to_response()
    assert body["status"] == "schema_invalid", body
    # ★ 必须断言「类型是 list」而不只是「非空」：detail 若是 dict，
    # 旧断言在错误列表为空时也会通过（dict 恒 truthy）。这是 I06 注入抓出来的。
    assert isinstance(body["errors"], list), (
        "响应体 errors 必须是列表，实际 %r" % type(body["errors"]))
    assert body["errors"], "响应体里必须附错误列表"
    assert any("缺少必填字段" in x for x in body["errors"]), (
        "错误列表要能看出缺哪个字段：%r" % body["errors"][:3])


def test_call_log_recorded_on_failure(base_messages):
    prov = ScriptedProvider({"m-primary": _always_bad("p"),
                             "m-backup": _always_bad("b")})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    log = ei.value.detail["log"]
    assert log["status"] == "schema_invalid", log
    assert log["attempts"] == 3, "应记录 3 次调用，实际 %s" % log["attempts"]
    assert log["feature_code"] == "draft_prefill"
    assert len(log["errors"]) == 3, "三步的错误都应留档，实际 %d" % len(log["errors"])


def test_no_result_leaked_when_failing(base_messages):
    """反证：失败时绝不能顺手把最后一次的不合格结果塞进异常里当成功。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON], "m-backup": [BAD_JSON]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    detail = ei.value.detail
    assert "result" not in detail, "失败时 detail 里不应出现 result"
    # 错误列表里能看出缺哪些字段
    assert any("缺少必填字段" in x for x in detail["errors"])


def test_fallback_uses_different_model_and_raw_messages(base_messages):
    """第 2 步换模型时必须用原始消息重新生成，不是拿修复消息再修。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON],
                             "m-backup": ['{"still":"bad"}']})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError):
        pipe.run(base_messages)
    models = prov.models_called()
    assert models == ["m-primary", "m-primary", "m-backup"], models
    # 第 3 次调用（备用模型）的 messages 应等于原始消息
    backup_msgs = prov.calls[2][1]
    assert backup_msgs == base_messages, "备用模型收到的不是原始消息"


def test_stops_after_three_attempts_not_more(base_messages):
    """上限是 3 次调用（1 首次 + 2 额外），不能多。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON], "m-backup": [BAD_JSON]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError):
        pipe.run(base_messages)
    assert len(prov.calls) == 3, "调用了 %d 次，上限应为 3" % len(prov.calls)


def test_fallback_can_succeed_on_second_step(base_messages):
    """正向：备用模型一次成功时，返回合格结果且 repaired_at_step=2。"""
    from tests.test_ac1_first_fix import good_json
    prov = ScriptedProvider({"m-primary": [BAD_JSON], "m-backup": [good_json()]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    out = pipe.run(base_messages)
    assert out["ok"] is True
    assert out["log"].repaired_at_step == 2
    assert out["log"].attempts == 3
    assert out["log"].status == "valid"


def test_no_fallback_when_feature_disallows_it(base_messages):
    """功能关掉降级时，不得调用备用模型，直接 422。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON], "m-backup": [BAD_JSON]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary",
                            fallback_model="m-backup", allow_model_fallback=False)
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    assert "m-backup" not in prov.models_called(), "关掉降级却仍调用了备用模型"
    assert len(prov.calls) == 2, "应为 1 首次 + 1 同模型修复 = 2 次"
    assert ei.value.http_status == 422


def test_no_fallback_when_not_configured(base_messages):
    """没配备用模型时同样只能做到 2 次，然后 422。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model=None)
    with pytest.raises(GwError) as ei:
        pipe.run(base_messages)
    assert len(prov.calls) == 2
    assert ei.value.http_status == 422


def test_messages_not_injected_with_schema_text(base_messages):
    """修复轮不得把整份 schema 贴进去（会拉长 prompt 且与修补目标无关）。"""
    prov = ScriptedProvider({"m-primary": [BAD_JSON, BAD_JSON],
                             "m-backup": [BAD_JSON]})
    pipe = R.RepairPipeline(prov, primary_model="m-primary", fallback_model="m-backup")
    with pytest.raises(GwError):
        pipe.run(base_messages)
    body = prov.calls[1][1][-1]["content"]
    assert "$schema" not in body and "additionalProperties" not in body
