# -*- coding: utf-8 -*-
"""功能注册：每个功能声明它需要的最低复核级别。

工单原文：级别取功能注册的最低级别与调用方请求级别中较高者，调用方不能降级。
实现取舍：请求级别低于注册级别时不静默上调，而是抛 LEVEL_DOWNGRADE。
理由：静默上调会让调用方以为自己拿到的是 L1，实际落库是 L2，
后续按 L1 的流程去 confirm 就会得到 INVALID_TRANSITION，错误会推迟到很远才暴露。
"""
from __future__ import annotations

from .errors import ReviewError, LEVEL_DOWNGRADE

LEVELS = ("L0", "L1", "L2")
_RANK = {name: i for i, name in enumerate(LEVELS)}

# 功能注册表（本单自带的示例注册；真实系统由配置中心下发）
FEATURES = {
    "ai_summary": "L1",          # 摘要：员工确认即可
    "ai_contract_check": "L2",   # 合同核对：需主管审批
    "ai_lead_suggest": "L0",     # 线索建议：仅参考
}


def rank(level):
    if level not in _RANK:
        raise ReviewError("INVALID_LEVEL", "未知级别 %r" % (level,))
    return _RANK[level]


def min_level(feature_key, registry=None):
    reg = FEATURES if registry is None else registry
    if feature_key not in reg:
        raise ReviewError("UNKNOWN_FEATURE", "未注册的功能 %r" % (feature_key,))
    return reg[feature_key]


def resolve_level(feature_key, requested, registry=None):
    """返回生效级别；请求低于注册级别则拒绝（不静默上调）。"""
    need = min_level(feature_key, registry)
    if requested is None:
        return need
    if rank(requested) < rank(need):
        raise ReviewError(
            LEVEL_DOWNGRADE,
            "调用方请求 %s 低于功能 %s 注册的最低级别 %s" % (requested, feature_key, need),
            requested=requested, required=need)
    return requested
