# -*- coding: utf-8 -*-
"""匹配打分实现（S3-MATCH 的桩）与版本号。

工单要求「打分函数直接引用匹配模块的同一实现，并把其版本号写入输出」。
真实集成时把 `score_pair` 换成 S3-MATCH 模块的函数即可，工具其余部分不动；
版本号同样由匹配模块提供，本文件里是桩值。

为什么要把打分抽成单独模块、并且**重放工具不自己实现一份**：
如果重放器自己再写一遍打分公式，它复现的就不是生产逻辑，而是它自己的逻辑——
两边同时写错会「一致」，这正是重放器最容易变成摆设的地方。
所以本文件是唯一实现，`cal/replay.py` 只调用它。
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP

# 匹配模块版本号（桩）。写入输出，保证「用哪个版本算的」可追溯。
MATCH_MODULE_VERSION = "match-module-v1"

# 六个特征分项，顺序固定：浮点累加顺序会影响末位，replay 必须与生产一致
FACTORS = ("complement", "industry", "semantic", "market", "activity", "history")
FACTOR_LABELS = {
    "complement": "供需互补",
    "industry": "行业与产业链",
    "semantic": "语义相似",
    "market": "市场与地域",
    "activity": "活跃与响应",
    "history": "历史成效",
}

# 生产当前权重（基准：用这套权重重放必须与 production_rank 完全一致）
PRODUCTION_WEIGHTS = {
    "complement": 0.35, "industry": 0.20, "semantic": 0.20,
    "market": 0.10, "activity": 0.10, "history": 0.05,
}

SCORE_SCALE = 1_000_000        # 定点六位小数


class WeightError(ValueError):
    """权重配置不合法。CLI 捕获后非零退出。"""

    def __init__(self, code, message, detail=None):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.detail = detail or {}


def to_fixed(x) -> int:
    """转定点整数。所有内部比较与输出都走这个，避免浮点噪声。"""
    return int((Decimal(str(x)) * SCORE_SCALE).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))


def from_fixed(n: int) -> float:
    return n / float(SCORE_SCALE)


def score_pair(demand: dict, candidate: dict, weights: dict, threshold: float = 0.0) -> int:
    """一对 (需求, 候选) 的得分（定点整数）。这是唯一实现，重放器只调用它。

    得分 = Σ(特征值 × 权重) − 惩罚项。
    惩罚项取自 candidate["penalty"]（缺省 0），上限 0.30，与生产一致。
    """
    feats = candidate.get("features") or {}
    total = 0
    for f in FACTORS:
        try:
            v = float(feats.get(f, 0.0) or 0.0)
        except (TypeError, ValueError):
            v = 0.0
        total += to_fixed(v * float(weights[f]))
    penalty = min(float(candidate.get("penalty", 0.0) or 0.0), 0.30)
    total -= to_fixed(penalty)
    return total


def rank_candidates(demand: dict, candidates: list, weights: dict, top_n: int = 0):
    """返回 [(candidate_pid, score_fixed), ...]，按得分降序、同分按 candidate_pid 升序。

    tie-break 必须按 candidate_pid **字符串升序**——工单原文点名。
    没有这条，同分候选的顺序会随输入顺序漂移，Kendall tau 就会 < 1。
    """
    scored = [(c.get("candidate_pid"), score_pair(demand, c, weights))
              for c in candidates]
    scored.sort(key=lambda x: (-x[1], str(x[0])))
    if top_n > 0:
        scored = scored[:top_n]
    return scored


def weights_fingerprint(weights: dict) -> str:
    """权重的稳定指纹，写进输出便于核对「这份 parquet 是用哪套权重算的」。"""
    payload = json.dumps({f: round(float(weights[f]), 6) for f in FACTORS},
                         sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
