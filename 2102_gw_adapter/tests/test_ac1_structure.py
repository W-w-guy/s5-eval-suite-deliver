# -*- coding: utf-8 -*-
"""AC1：3 套厂商 fixture 经适配器归一后输出结构一致，结构比对测试通过。

「结构一致」的判据要说清：不是「字段都存在」，而是
  1. 三家的 to_dict() 键集合完全相同（一个不多一个不少）；
  2. 归一后每个字段的类型相同；
  3. 同一场景下三家的归一 finish_reason 相同（正文内容可以不同，那是厂商输出）。

只断言「都有 text 字段」是不够的——那样某家多出 vendor_finish_reason_2
这种字段也不会被发现，而结构漂移恰恰会打挂上游。
"""
from __future__ import annotations

import httpx
import pytest

from gateway.quirks import load
from gateway.types import GwError, GwRequest

from tests.conftest import CASES, VENDORS, make_adapter, run

EXPECTED_KEYS = {"text", "finish_reason", "usage", "model", "vendor",
                 "vendor_finish_reason"}
EXPECTED_USAGE_KEYS = {"prompt_tokens", "completion_tokens", "total_tokens", "estimated"}


def test_all_vendors_normalize_to_identical_key_set(quirks_map, simple_request):
    """三家正常响应的归一结果，键集合必须完全一致。"""
    seen = {}
    for v in VENDORS:
        adapter = make_adapter(quirks_map, v, None)  # 占位，下面重设
        from tests.conftest import load_fixture
        body = load_fixture(v, "normal")
        adapter = make_adapter(quirks_map, v, body)
        resp = run(adapter.chat(simple_request))
        seen[v] = resp.to_dict()
    key_sets = {v: set(d.keys()) for v, d in seen.items()}
    for v, ks in key_sets.items():
        assert ks == EXPECTED_KEYS, "%s 的键集合不对：多 %s 缺 %s" % (
            v, ks - EXPECTED_KEYS, EXPECTED_KEYS - ks)
    assert len({frozenset(ks) for ks in key_sets.values()}) == 1, (
        "三家键集合不一致：%s" % key_sets)


def test_field_types_identical_across_vendors(quirks_map, simple_request):
    from tests.conftest import load_fixture
    samples = {}
    for v in VENDORS:
        resp = run(make_adapter(quirks_map, v, load_fixture(v, "normal")).chat(simple_request))
        d = resp.to_dict()
        samples[v] = {
            "text": type(d["text"]).__name__,
            "finish_reason": type(d["finish_reason"]).__name__,
            "usage": type(d["usage"]).__name__,
            "model": type(d["model"]).__name__,
            "usage.estimated": type(d["usage"]["estimated"]).__name__,
            "usage.total_tokens": type(d["usage"]["total_tokens"]).__name__,
        }
    for field in samples[VENDORS[0]]:
        vals = {v: samples[v][field] for v in VENDORS}
        assert len(set(vals.values())) == 1, "字段 %s 的类型三家不一致：%s" % (field, vals)


def test_usage_keys_identical(quirks_map, simple_request):
    from tests.conftest import load_fixture
    for v in VENDORS:
        d = run(make_adapter(quirks_map, v, load_fixture(v, "normal"))
                .chat(simple_request)).to_dict()
        assert set(d["usage"].keys()) == EXPECTED_USAGE_KEYS, (
            "%s 的 usage 键集合不对：%s" % (v, d["usage"].keys()))


def test_same_case_gives_same_normalized_finish_reason(quirks_map, simple_request):
    """同一场景，三家原始取值完全不同，归一后必须相同。"""
    from tests.conftest import load_fixture
    expect = {"normal": "stop", "truncated": "length", "tool_calls": "tool_calls"}
    for case, want in expect.items():
        got = {}
        for v in VENDORS:
            resp = run(make_adapter(quirks_map, v, load_fixture(v, case)).chat(simple_request))
            got[v] = resp.finish_reason
        assert set(got.values()) == {want}, "%s 场景归一结果不一致：%s" % (case, got)


def test_vendor_finish_reason_is_preserved(quirks_map, simple_request):
    """归一不能丢信息：厂商原值必须留在 vendor_finish_reason 里。"""
    from tests.conftest import load_fixture
    raw = {"alpha": "length", "beta": "max_tokens", "gamma": "max_length"}
    for v in VENDORS:
        resp = run(make_adapter(quirks_map, v, load_fixture(v, "truncated")).chat(simple_request))
        assert resp.finish_reason == "length"
        assert resp.vendor_finish_reason == raw[v], (
            "%s 的原始 finish_reason 丢了：%r != %r" % (v, resp.vendor_finish_reason, raw[v]))


def test_content_filtered_normalized_across_vendors(quirks_map, simple_request):
    """三家用不同的状态码与错误码表示内容拦截，归一后必须是同一个错误码。"""
    from tests.conftest import load_fixture
    status = {"alpha": 400, "beta": 403, "gamma": 200}   # gamma 用 200 + success:false
    for v in VENDORS:
        adapter = make_adapter(quirks_map, v, load_fixture(v, "filtered"), status[v])
        with pytest.raises(GwError) as ei:
            run(adapter.chat(simple_request))
        assert ei.value.code == "CONTENT_FILTERED", "%s 归一成了 %s" % (v, ei.value.code)
        assert ei.value.vendor_code, "%s 丢了厂商原始错误码" % v


def test_upstream_error_normalized_across_vendors(quirks_map, simple_request):
    from tests.conftest import load_fixture
    for v in VENDORS:
        adapter = make_adapter(quirks_map, v, load_fixture(v, "upstream_error"), 429)
        with pytest.raises(GwError) as ei:
            run(adapter.chat(simple_request))
        assert ei.value.code == "RATE_LIMITED", "%s 归一成了 %s" % (v, ei.value.code)


# --- response_format 降级链 -------------------------------------------------
def test_response_format_degrade_chain(quirks_map, simple_request):
    """json_schema → json_object → 仅提示词，三家分别落在不同档。"""
    simple_request.response_format = "json_schema"
    simple_request.json_schema = {"type": "object", "properties": {}}
    got = {}
    for v in VENDORS:
        a = make_adapter(quirks_map, v, {})
        got[v] = a.decide_response_format(simple_request)
    assert got["alpha"] == ("json_schema", False), got["alpha"]
    assert got["beta"] == ("json_object", True), got["beta"]
    assert got["gamma"] == (None, True), got["gamma"]


def test_degrade_injects_schema_into_system(quirks_map, simple_request):
    """降级时必须把 schema 注入 system 提示，否则模型不知道要输出什么结构。"""
    simple_request.response_format = "json_schema"
    simple_request.json_schema = {"type": "object", "required": ["type"]}
    for v in ("beta", "gamma"):
        body = make_adapter(quirks_map, v, {}).build_body(simple_request)
        sys_msg = [m for m in body["messages"] if m["role"] == "system"]
        assert sys_msg, "%s 降级后没有 system 消息" % v
        assert '"type":"object"' in sys_msg[0]["content"], (
            "%s 的 system 提示里没有注入 schema" % v)


def test_no_injection_when_native_json_schema(quirks_map, simple_request):
    """原生支持时不该多此一举注入，否则提示词膨胀且与 response_format 重复。"""
    simple_request.response_format = "json_schema"
    simple_request.json_schema = {"type": "object"}
    body = make_adapter(quirks_map, "alpha", {}).build_body(simple_request)
    sys_msg = [m for m in body["messages"] if m["role"] == "system"][0]
    assert "must" not in sys_msg["content"] and "JSON Schema" not in sys_msg["content"]
    assert body["response_format"]["type"] == "json_schema"


def test_native_json_schema_body_shape(quirks_map, simple_request):
    simple_request.response_format = "json_schema"
    simple_request.json_schema = {"type": "object", "required": ["a"]}
    body = make_adapter(quirks_map, "alpha", {}).build_body(simple_request)
    assert body["response_format"] == {"type": "json_schema",
                                       "json_schema": simple_request.json_schema}


# --- 流式 -------------------------------------------------------------------
def _sse(chunks):
    lines = []
    for c in chunks:
        lines.append("data: " + c)
        lines.append("")
    lines.append("data: [DONE]")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def test_stream_normalized_across_vendors(quirks_map, simple_request):
    """流式也要归一：三家分片结构不同，产出的 GwChunk 必须同形。"""
    payloads = {
        "alpha": ['{"choices":[{"delta":{"content":"你"}}]}',
                  '{"choices":[{"delta":{"content":"好"},"finish_reason":"stop"}]}'],
        "beta": ['{"choices":[{"delta":{"content":"你"}}]}',
                 '{"choices":[{"delta":{"content":"好"},"finish_reason":"stop"}]}'],
        # gamma 的分片在 result 下，且结束原因叫 end_turn
        "gamma": ['{"result":{"delta":"你"}}',
                  '{"result":{"delta":"好","stop":"end_turn"}}'],
    }
    for v in VENDORS:
        raw = _sse(payloads[v])

        def handler(request, _raw=raw):
            return httpx.Response(200, content=_raw,
                                  headers={"content-type": "text/event-stream"})
        adapter = make_adapter(quirks_map, v, {})
        adapter._transport = httpx.MockTransport(handler)
        adapter._client = None

        async def collect(a=adapter, r=simple_request):
            out = []
            async for ch in a.stream(r):
                out.append(ch)
            return out

        chunks = run(collect())
        text = "".join(c.delta for c in chunks)
        assert text == "你好", "%s 流式拼接结果不对：%r" % (v, text)
        assert chunks[-1].finish_reason == "stop", (
            "%s 流式结束原因未归一：%r" % (v, chunks[-1].finish_reason))
        assert [c.index for c in chunks] == list(range(len(chunks)))


def test_stream_error_raises_gwerror(quirks_map, simple_request):
    """流式请求在建立阶段被拒时，也要归一成 GwError 而不是抛 httpx 原始异常。"""

    def handler(request):
        return httpx.Response(429, json={"error": {"code": "rate_limit_exceeded",
                                                   "message": "too many"}})
    adapter = make_adapter(quirks_map, "alpha", {})
    adapter._transport = httpx.MockTransport(handler)
    adapter._client = None

    async def collect(a=adapter, r=simple_request):
        async for _ in a.stream(r):
            pass

    with pytest.raises(GwError) as ei:
        run(collect())
    assert ei.value.code == "RATE_LIMITED"


# --- health -----------------------------------------------------------------
def test_health_true_on_reachable(quirks_map):
    def handler(request):
        return httpx.Response(401, json={"error": {"code": "invalid_api_key"}})
    adapter = make_adapter(quirks_map, "alpha", {})
    adapter._transport = httpx.MockTransport(handler)
    adapter._client = None
    # 401 说明服务可达，不应判为不健康
    assert run(adapter.health()) is True


def test_health_false_on_network_error(quirks_map):
    def handler(request):
        raise httpx.ConnectError("boom", request=request)
    adapter = make_adapter(quirks_map, "alpha", {})
    adapter._transport = httpx.MockTransport(handler)
    adapter._client = None
    assert run(adapter.health()) is False


# --- code_map 与 success:false 两条独立路径 --------------------------------
def test_error_code_map_is_used_when_status_is_ambiguous(quirks_map, simple_request):
    """状态码本身判不出类别时（如 500），必须靠厂商 code_map 映射。

    这条是补的：原来只测了 429/400 这类「状态码已知」的场景，
    而 _raise_from_http 里状态码分支会覆盖 code_map 的结果，
    于是「code_map 配置写错」永远抓不到（变异 M11 就是这样漏抓的）。
    """
    from tests.conftest import make_adapter
    # alpha: rate_limit_exceeded -> RATE_LIMITED；200 以外的 5xx 不覆盖类别
    adapter = make_adapter(quirks_map, "alpha",
                           {"error": {"code": "rate_limit_exceeded", "message": "x"}}, 500)
    with pytest.raises(GwError) as ei:
        run(adapter.chat(simple_request))
    assert ei.value.code == "RATE_LIMITED", (
        "状态码 500 时没有用 code_map，得到 %s" % ei.value.code)

    # alpha: content_policy_violation -> CONTENT_FILTERED（500 也算内容拦截？不，见下）
    adapter2 = make_adapter(quirks_map, "alpha",
                            {"error": {"code": "invalid_api_key", "message": "x"}}, 500)
    with pytest.raises(GwError) as ei2:
        run(adapter2.chat(simple_request))
    assert ei2.value.code == "AUTH_FAILED"


def test_unknown_error_code_maps_to_upstream_error(quirks_map, simple_request):
    """配置里没列的厂商错误码，必须落到 UPSTREAM_ERROR 而不是原样透出。"""
    from tests.conftest import make_adapter
    adapter = make_adapter(quirks_map, "alpha",
                           {"error": {"code": "totally_new_code", "message": "x"}}, 500)
    with pytest.raises(GwError) as ei:
        run(adapter.chat(simple_request))
    assert ei.value.code == "UPSTREAM_ERROR"


def test_success_false_on_200_raises(quirks_map, simple_request):
    """gamma 用 200 + success:false 表示失败，这条路径必须独立被测。

    原来只用 filtered 场景测过，而 filtered 会先被内容拦截分支拦住，
    所以 parsed.success is False 那条判断从未独立执行（变异 M13 漏抓）。
    这里用「非内容拦截」的失败（配额用尽）把它单独逼出来。
    """
    from tests.conftest import load_fixture
    body = load_fixture("gamma", "upstream_error")   # success:false + quota_exceeded
    assert body.get("success") is False
    adapter = make_adapter(quirks_map, "gamma", body, 200)
    with pytest.raises(GwError) as ei:
        run(adapter.chat(simple_request))
    assert ei.value.code == "RATE_LIMITED", "200+success:false 没被判为失败：%s" % ei.value.code


def test_success_true_on_200_does_not_raise(quirks_map, simple_request):
    """正向对照：200 + success:true 必须正常返回，不能被上面那条误伤。"""
    from tests.conftest import load_fixture
    body = load_fixture("gamma", "normal")
    assert body.get("success") is True
    adapter = make_adapter(quirks_map, "gamma", body, 200)
    resp = run(adapter.chat(simple_request))
    assert resp.finish_reason == "stop"


def test_explicit_json_object_degrades_for_unsupporting_vendor(quirks_map, simple_request):
    """上层直接要求 json_object 时，不支持该能力的厂商必须继续降级到「仅提示词」。

    这条是补的：原测试只从 json_schema 起点验证降级链，
    从未独立走过「起点就是 json_object」这条分支（变异 M22 因此漏抓）。
    """
    simple_request.response_format = "json_object"
    simple_request.json_schema = {"type": "object", "required": ["k"]}
    got = {v: make_adapter(quirks_map, v, {}).decide_response_format(simple_request)
           for v in VENDORS}
    assert got["alpha"] == ("json_object", False), got["alpha"]
    assert got["beta"] == ("json_object", False), got["beta"]
    # gamma 连 json_object 都不支持，必须降到 None 并注入 schema
    assert got["gamma"] == (None, True), got["gamma"]


def test_explicit_json_object_body_has_no_response_format_for_gamma(quirks_map, simple_request):
    """降级到 None 时，请求体里不能出现 response_format —— 否则厂商会直接报 400。"""
    simple_request.response_format = "json_object"
    simple_request.json_schema = {"type": "object"}
    body = make_adapter(quirks_map, "gamma", {}).build_body(simple_request)
    assert "response_format" not in body, "gamma 的请求体里仍带着 response_format"
    sys_msg = [m for m in body["messages"] if m["role"] == "system"][0]
    assert "JSON Schema" in sys_msg["content"], "降级后没有注入 schema 提示"
