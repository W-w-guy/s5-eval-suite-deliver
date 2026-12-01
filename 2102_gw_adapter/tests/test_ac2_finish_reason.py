# -*- coding: utf-8 -*-
"""AC2：finish_reason 各原始取值到 5 个归一值的映射均有单元测试。

覆盖方式：参数化遍历**配置里出现的每一个原始取值**，而不是手写几条样例。
这样新增厂商或新增映射时，测试自动覆盖到；漏配则会立刻暴露。

另外两条必测：
  1. 五个归一值都必须被至少一个原始取值覆盖（否则某个归一值是死代码）；
  2. 未知原始取值必须归 error，不能静默 passthrough。
"""
from __future__ import annotations

import pytest

from gateway.quirks import load
from gateway.types import FINISH_REASONS

# (厂商, 原始值) 全组合，从配置推导，不手写。
#
# 注意：这里必须容错。配置写坏时 load() 会抛 QuirksError，
# 若在模块级直接调用，整个模块会在收集阶段 ERROR，掩盖掉
# tests/test_ac0_config.py 里那条「精确指出违反哪条规则」的断言。
# 收集失败给空列表，让下面的 test_mapping_table_is_not_empty 明确变红。
def _collect_pairs():
    try:
        m = load()
    except Exception:
        return []
    return [(vendor, raw, target)
            for vendor, q in m.items()
            for raw, target in q.finish_reason_map.items()]


_ALL = _collect_pairs()


def test_mapping_table_is_not_empty():
    assert len(_ALL) >= 15, "映射条目只有 %d 条，覆盖不足" % len(_ALL)


@pytest.mark.parametrize("vendor,raw,target", _ALL,
                         ids=["%s:%s->%s" % (v, r, t) for v, r, t in _ALL])
def test_each_raw_value_maps_as_configured(quirks_map, vendor, raw, target):
    """配置里每一条映射都必须真的生效。"""
    assert quirks_map[vendor].normalized_finish_reason(raw) == target


def test_all_five_normalized_values_are_reachable(quirks_map):
    """五个归一值都必须有至少一个原始取值能到达，否则该值是死代码。"""
    reached = set()
    for q in quirks_map.values():
        for raw in q.finish_reason_map:
            reached.add(q.normalized_finish_reason(raw))
    missing = set(FINISH_REASONS) - reached
    assert not missing, "这些归一值没有任何厂商能产生：%s" % missing


def test_each_vendor_covers_core_reasons(quirks_map):
    """工单点名的五个值里，stop/length/content_filter/tool_calls 每家都要能产生。"""
    core = {"stop", "length", "content_filter", "tool_calls"}
    for name, q in quirks_map.items():
        got = {q.normalized_finish_reason(r) for r in q.finish_reason_map}
        missing = core - got
        assert not missing, "厂商 %s 无法产生 %s" % (name, missing)


@pytest.mark.parametrize("vendor", ["alpha", "beta", "gamma"])
def test_unknown_value_falls_back_to_error(quirks_map, vendor):
    """未知原始值必须归 error，不能原样透传——透传会让上游收到它不认识的值。"""
    for bogus in ("something_new", "", "STOP", "length "):
        got = quirks_map[vendor].normalized_finish_reason(bogus)
        assert got == "error", "%s 把 %r 归一成了 %r，应为 error" % (vendor, bogus, got)


@pytest.mark.parametrize("vendor", ["alpha", "beta", "gamma"])
def test_none_falls_back_to_error(quirks_map, vendor):
    """缺 finish_reason 字段也必须归 error，不能崩也不能默认 stop。"""
    assert quirks_map[vendor].normalized_finish_reason(None) == "error"


def test_case_sensitive_by_design(quirks_map):
    """映射是大小写敏感的（刻意如此）：配置写 'stop' 就只认 'stop'。

    这条把「大小写不敏感」这种宽松行为排除在外——宽松会让 'Stop' 与 'stop'
    在统计里变成同一件事，而厂商实际可能用大小写区分语义。
    """
    q = quirks_map["alpha"]
    assert q.normalized_finish_reason("stop") == "stop"
    assert q.normalized_finish_reason("Stop") == "error"


@pytest.mark.parametrize("vendor", ["alpha", "beta", "gamma"])
def test_every_target_is_one_of_five(quirks_map, vendor):
    allowed = set(FINISH_REASONS)
    bad = {k: v for k, v in quirks_map[vendor].finish_reason_map.items()
           if v not in allowed}
    assert not bad, "%s 的映射目标越界：%s" % (vendor, bad)
