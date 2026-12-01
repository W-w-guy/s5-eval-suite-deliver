# -*- coding: utf-8 -*-
"""AC3：fixture 中删掉 usage 后，归一结果 usage.estimated 为 true 且 token 数大于 0。

关键点：不能只测现成的 no_usage.json——AC 原文说的是「fixture 中删掉 usage」，
所以测试要真的从 normal 的响应体里把 usage 路径删掉再跑一遍。
两者都测：现成 fixture 走一遍，动态删除再走一遍。

「token 数大于 0」不是拍脑袋断言：它与本地分词器的结果交叉核对，
证明估算不是写死一个常数蒙过去的。
"""
from __future__ import annotations

import copy
import json

import pytest

from gateway import tokenizer
from gateway.types import GwMessage, GwRequest

from tests.conftest import VENDORS, load_fixture, make_adapter, run


def _delete_path(obj, dotted):
    """按 a.b.0.c 删除一个路径，返回是否真的删到了。"""
    parts = dotted.split(".")
    cur = obj
    for p in parts[:-1]:
        if isinstance(cur, dict):
            if p not in cur:
                return False
            cur = cur[p]
        elif isinstance(cur, list):
            try:
                cur = cur[int(p)]
            except (ValueError, IndexError):
                return False
        else:
            return False
    last = parts[-1]
    if isinstance(cur, dict) and last in cur:
        del cur[last]
        return True
    if isinstance(cur, list):
        try:
            cur.pop(int(last))
            return True
        except (ValueError, IndexError):
            return False
    return False


@pytest.mark.parametrize("vendor", VENDORS)
def test_estimates_when_usage_absent_in_fixture(quirks_map, simple_request, vendor):
    """现成的 no_usage fixture：estimated 必须为 true 且 token > 0。"""
    resp = run(make_adapter(quirks_map, vendor, load_fixture(vendor, "no_usage"))
               .chat(simple_request))
    assert resp.usage.estimated is True, "%s 没有标记为估算值" % vendor
    assert resp.usage.total_tokens > 0, "%s 估算的 token 数为 0" % vendor
    assert resp.usage.prompt_tokens > 0 and resp.usage.completion_tokens > 0


@pytest.mark.parametrize("vendor", VENDORS)
def test_estimates_when_usage_deleted_from_normal(quirks_map, simple_request, vendor):
    """AC 原文的动作：从 normal fixture 里真的删掉 usage，再断言。"""
    body = copy.deepcopy(load_fixture(vendor, "normal"))
    path = quirks_map[vendor].usage_path["total"]
    parent = path.rsplit(".", 1)[0]
    deleted = _delete_path(body, parent) or _delete_path(body, path)
    assert deleted, "%s 的 usage 路径删不掉，测试本身失效（锚点没命中）" % vendor

    resp = run(make_adapter(quirks_map, vendor, body).chat(simple_request))
    assert resp.usage.estimated is True
    assert resp.usage.total_tokens > 0


@pytest.mark.parametrize("vendor", VENDORS)
def test_estimate_matches_local_tokenizer(quirks_map, simple_request, vendor):
    """估算值必须与本地分词器的独立计算结果一致（交叉核对，防止写死常数）。"""
    resp = run(make_adapter(quirks_map, vendor, load_fixture(vendor, "no_usage"))
               .chat(simple_request))
    expect_p, expect_c, expect_t = tokenizer.estimate_usage(
        [{"role": m.role, "content": m.content} for m in simple_request.messages],
        resp.text)
    assert resp.usage.prompt_tokens == expect_p
    assert resp.usage.completion_tokens == expect_c
    assert resp.usage.total_tokens == expect_t


@pytest.mark.parametrize("vendor", VENDORS)
def test_not_estimated_when_vendor_provides_usage(quirks_map, simple_request, vendor):
    """反证：厂商给了 usage 时 estimated 必须为 false，且数值取自厂商而非估算。"""
    body = load_fixture(vendor, "normal")
    resp = run(make_adapter(quirks_map, vendor, body).chat(simple_request))
    assert resp.usage.estimated is False
    q = quirks_map[vendor]
    from gateway.quirks import dig
    assert resp.usage.prompt_tokens == dig(body, q.usage_path["prompt"])
    assert resp.usage.completion_tokens == dig(body, q.usage_path["completion"])


@pytest.mark.parametrize("vendor", VENDORS)
def test_partial_usage_falls_back_to_estimate(quirks_map, simple_request, vendor):
    """只给了一半（有 prompt 没 completion）也要走估算——半份数据不可用。"""
    body = copy.deepcopy(load_fixture(vendor, "normal"))
    q = quirks_map[vendor]
    assert _delete_path(body, q.usage_path["completion"]), "删 completion 失败"
    resp = run(make_adapter(quirks_map, vendor, body).chat(simple_request))
    assert resp.usage.estimated is True, "%s 半份 usage 被当成了完整数据" % vendor
    assert resp.usage.total_tokens > 0


def test_tokenizer_never_returns_zero_for_nonempty():
    """估算器对任何非空文本都必须给出正数，否则「token>0」这条断言会被蒙混过关。"""
    for t in ["a", "中", " ", "\n", "hello world", "你好世界"]:
        assert tokenizer.count_tokens(t) > 0, "%r 估成了 0" % t
    assert tokenizer.count_tokens("") == 0


def test_tokenizer_cjk_vs_ascii():
    """CJK 与 ASCII 的估算规则不同，用具体数值把规则钉住。"""
    assert tokenizer.count_tokens("中") == 1
    assert tokenizer.count_tokens("中文") == 2
    assert tokenizer.count_tokens("abcd") == 1        # 4 个 ASCII = 1 token
    assert tokenizer.count_tokens("abcde") == 2       # 向上取整
