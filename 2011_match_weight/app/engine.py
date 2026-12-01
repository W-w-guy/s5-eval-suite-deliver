# -*- coding: utf-8 -*-
"""匹配打分引擎与 replay。

两条硬要求决定实现方式：
  1. replay 的得分与排序必须与原记录**完全一致** —— 所以必须是纯函数、
     不留任何隐藏状态、不用浮点不稳定的运算顺序、不依赖当前时间/随机数。
  2. 切换生效版本不能改写历史推荐 —— 所以 replay 只读 match_run 里存的
     输入快照与权重，绝不读「当前 active 版本」。

算法版本号（ALGO_VERSION）必须写进 match_run：算法一改，旧记录就复现不了，
那时应当明确报错而不是静默给出不同的分数。这是本模块最容易被忽略的诚实性约束。
"""
from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP

ALGO_VERSION = "match-algo-v1"

# 六个因子的固定顺序。顺序必须稳定，因为浮点累加顺序会影响末位。
FACTORS = ("complement", "industry", "semantic", "market", "activity", "history")
FACTOR_LABELS = {
    "complement": "供需互补",
    "industry": "行业与产业链",
    "semantic": "语义相似",
    "market": "市场与地域",
    "activity": "活跃与响应",
    "history": "历史成效",
}
DEFAULT_WEIGHTS = {
    "complement": 0.35, "industry": 0.20, "semantic": 0.20,
    "market": 0.10, "activity": 0.10, "history": 0.05,
}
DEFAULT_PENALTIES = {
    "exposure": {"factor": 0.5, "cap": 0.30},     # 曝光过度的惩罚强度与上限
    "unadopted": {"factor": 0.4, "cap": 0.25},    # 近期未被采纳的惩罚
}
WEIGHT_SUM_TOLERANCE = 0.001

# 分数用定点整数存，避免浮点比较出现 0.30000000000000004 这类噪声。
SCORE_SCALE = 1_000_000


class EngineError(ValueError):
    def __init__(self, code, message, http=400, detail=None):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.http = http
        self.detail = detail or {}


def to_fixed(x: float) -> int:
    """转成定点整数（六位小数）。所有打分内部都用整数，输出时再还原。"""
    return int((Decimal(str(x)) * SCORE_SCALE).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP))


def from_fixed(n: int) -> float:
    return n / float(SCORE_SCALE)


def validate_weights(weights: dict) -> None:
    """权重必须覆盖六个因子、非负、且和为 1（误差 ≤ 0.001）。"""
    if not isinstance(weights, dict):
        raise EngineError("WEIGHTS_INVALID", "weights 必须是对象", 422)
    missing = [f for f in FACTORS if f not in weights]
    extra = [k for k in weights if k not in FACTORS]
    if missing:
        raise EngineError("WEIGHTS_INVALID", "缺少因子：%s" % missing, 422,
                          {"missing": missing})
    if extra:
        raise EngineError("WEIGHTS_INVALID", "出现未知因子：%s" % extra, 422,
                          {"extra": extra})
    bad = {}
    for f in FACTORS:
        v = weights[f]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            bad[f] = v
    if bad:
        raise EngineError("WEIGHTS_INVALID", "权重必须是非负数：%s" % bad, 422,
                          {"bad": bad})
    # 用定点整数比较，不用浮点。
    # 踩过的坑：0.349+0.2+0.2+0.1+0.1+0.05 在浮点下得 0.9989999999999999，
    # 与 1 的差恰好略大于 0.001，于是「和=0.999 落在 ±0.001 容差内」这条
    # 边界用例被误拒。真实意图是「十进制下和为 0.999」，不是 IEEE 尾数。
    # 定点整数把每个权重按 1e-6 取整后再比，容差 0.001 换算成 1000 个整数单位。
    total_fixed = sum(to_fixed(float(weights[f])) for f in FACTORS)
    one_fixed = to_fixed(1.0)
    tol_fixed = to_fixed(WEIGHT_SUM_TOLERANCE)
    if abs(total_fixed - one_fixed) > tol_fixed:
        total = total_fixed / float(SCORE_SCALE)
        raise EngineError(
            "WEIGHTS_SUM_NOT_ONE",
            "权重之和必须为 1（误差 ≤ %.3f），实际 %.6f" % (WEIGHT_SUM_TOLERANCE, total),
            422, {"sum": total, "tolerance": WEIGHT_SUM_TOLERANCE,
                  "sum_fixed": total_fixed, "tolerance_fixed": tol_fixed})


def validate_penalties(penalties: dict) -> None:
    if not isinstance(penalties, dict):
        raise EngineError("PENALTIES_INVALID", "penalties 必须是对象", 422)
    for key in ("exposure", "unadopted"):
        if key not in penalties:
            raise EngineError("PENALTIES_INVALID", "penalties 缺少 %r" % key, 422)
        sub = penalties[key]
        if not isinstance(sub, dict):
            raise EngineError("PENALTIES_INVALID", "%r 必须是对象" % key, 422)
        for k in ("factor", "cap"):
            if k not in sub:
                raise EngineError("PENALTIES_INVALID", "%r 缺少 %r" % (key, k), 422)
            v = sub[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
                raise EngineError("PENALTIES_INVALID",
                                  "%s.%s 必须是非负数" % (key, k), 422)


def _factor_value(candidate: dict, factor: str) -> float:
    """取某个因子的原始值。缺失按 0 处理——但快照里必须显式存在才算可复现。"""
    feats = candidate.get("features") or {}
    v = feats.get(factor, 0.0)
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _penalty(candidate: dict, penalties: dict) -> int:
    """惩罚项：曝光与未采纳，各自有上限。返回定点整数。"""
    raw = candidate.get("penalty_inputs") or {}
    exposure = float(raw.get("exposure_ratio", 0.0) or 0.0)
    unadopted = float(raw.get("unadopted_ratio", 0.0) or 0.0)
    p_exp = penalties["exposure"]
    p_una = penalties["unadopted"]
    e = min(exposure * float(p_exp["factor"]), float(p_exp["cap"]))
    u = min(unadopted * float(p_una["factor"]), float(p_una["cap"]))
    return to_fixed(e + u)


def score_candidate(candidate: dict, weights: dict, penalties: dict) -> int:
    """单个候选的得分（定点整数）。

    累加顺序固定为 FACTORS 的顺序，保证同一输入永远得到同一个整数。
    """
    total = 0
    for f in FACTORS:
        total += to_fixed(_factor_value(candidate, f) * float(weights[f]))
    total -= _penalty(candidate, penalties)
    return total


def rank(snapshot: dict, weights: dict, penalties: dict, top_n: int = 10):
    """对快照里的全部候选打分并排序。

    排序口径写死：得分降序；得分相同时按 candidate_id 升序。
    没有这一条，同分候选的顺序会随 dict 迭代顺序漂移，replay 就无法一致。
    """
    cands = snapshot.get("candidates") or []
    scored = [(c["candidate_id"], score_candidate(c, weights, penalties)) for c in cands]
    scored.sort(key=lambda x: (-x[1], x[0]))
    ranking = [cid for cid, _ in scored][:top_n]
    scores = {cid: from_fixed(s) for cid, s in scored}
    return scores, ranking


def run_match(snapshot: dict, weights: dict, penalties: dict, top_n: int = 10):
    """跑一次匹配。返回 (scores, ranking)。纯函数，无副作用。"""
    return rank(snapshot, weights, penalties, top_n)


def replay(run_record: dict, weights: dict, penalties: dict,
           current_algo_version: str = ALGO_VERSION):
    """用记录里的输入快照与**当时的**权重重算，返回 (scores, ranking)。

    刻意不读「当前 active 版本」：工单要求「切换生效版本不改写历史推荐」，
    所以权重必须由调用方从 match_run.weight_version_id 指向的那一版取出。
    """
    recorded_algo = run_record.get("algo_version")
    if recorded_algo != current_algo_version:
        raise EngineError(
            "ALGO_VERSION_MISMATCH",
            "记录的算法版本 %r 与当前实现 %r 不一致，无法保证复现"
            % (recorded_algo, current_algo_version), 409,
            {"recorded": recorded_algo, "current": current_algo_version})
    snapshot = run_record["snapshot"]
    top_n = int(run_record.get("top_n") or 10)
    return rank(snapshot, weights, penalties, top_n)


def compare_replay(run_record: dict, scores: dict, ranking: list):
    """把 replay 结果与记录比对，返回差异描述（空 = 完全一致）。"""
    diffs = []
    rec_scores = run_record.get("scores") or {}
    if set(rec_scores) != set(scores):
        diffs.append("候选集合不同：记录 %d 个，重算 %d 个"
                     % (len(rec_scores), len(scores)))
    for cid in sorted(set(rec_scores) & set(scores)):
        if to_fixed(rec_scores[cid]) != to_fixed(scores[cid]):
            diffs.append("候选 %s 得分不同：记录 %r，重算 %r"
                         % (cid, rec_scores[cid], scores[cid]))
    if list(run_record.get("ranking") or []) != list(ranking):
        diffs.append("排序不同：记录 %r，重算 %r"
                     % (run_record.get("ranking"), ranking))
    return diffs
