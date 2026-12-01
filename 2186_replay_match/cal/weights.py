# -*- coding: utf-8 -*-
"""match_weights.yaml 的加载与校验。

工单给的三条硬约束（错一条就必须非零退出，不能带病重放）：
  1. 每个特征分项权重在 **0–0.5** 之间（单项超过 0.5 即报错）
  2. 步长 0.05（即权重必须是 0.05 的整数倍）
  3. 合计为 1

为什么容差要用定点整数：0.35+0.20+0.20+0.10+0.10+0.05 在 IEEE 双精度下
未必恰好等于 1.0（取决于累加顺序）。用浮点比 `sum == 1.0` 会误判。
本包统一按 1e-6 定点比较，等价于「十进制下精确为 1」。
"""
from __future__ import annotations

import os

import yaml

from cal.scoring import FACTORS, WeightError

MAX_SINGLE_WEIGHT = 0.5
STEP = 0.05
SCALE = 1_000_000
STEP_FIXED = int(round(STEP * SCALE))
MAX_FIXED = int(round(MAX_SINGLE_WEIGHT * SCALE))
ONE_FIXED = SCALE


def _fixed(x: float) -> int:
    return int(round(float(x) * SCALE))


def validate_weights(weights: dict) -> None:
    """三条约束逐条检查。任何一条不满足都抛 WeightError（CLI 会非零退出）。"""
    if not isinstance(weights, dict):
        raise WeightError("WEIGHTS_INVALID", "weights 必须是对象")

    missing = [f for f in FACTORS if f not in weights]
    extra = [k for k in weights if k not in FACTORS]
    if missing:
        raise WeightError("WEIGHTS_INVALID", "缺少特征分项：%s" % missing,
                          {"missing": missing})
    if extra:
        raise WeightError("WEIGHTS_INVALID", "出现未知特征分项：%s" % extra,
                          {"extra": extra})

    bad_type = {}
    for f in FACTORS:
        v = weights[f]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            bad_type[f] = v
    if bad_type:
        raise WeightError("WEIGHTS_INVALID", "权重必须是数字：%s" % bad_type)

    # 约束 1：每项 0–0.5
    out_of_range = {f: weights[f] for f in FACTORS
                    if not (0.0 <= float(weights[f]) <= MAX_SINGLE_WEIGHT)}
    if out_of_range:
        raise WeightError(
            "WEIGHT_OUT_OF_RANGE",
            "单项权重必须在 0–%.2f 之间，越界：%s" % (MAX_SINGLE_WEIGHT, out_of_range),
            {"out_of_range": out_of_range, "max_single": MAX_SINGLE_WEIGHT})

    # 约束 2：步长 0.05
    off_step = {f: weights[f] for f in FACTORS
                if _fixed(weights[f]) % STEP_FIXED != 0}
    if off_step:
        raise WeightError(
            "WEIGHT_OFF_STEP",
            "权重必须是 %.2f 的整数倍，不满足：%s" % (STEP, off_step),
            {"off_step": off_step, "step": STEP})

    # 约束 3：合计为 1（定点比较）
    total_fixed = sum(_fixed(weights[f]) for f in FACTORS)
    if total_fixed != ONE_FIXED:
        raise WeightError(
            "WEIGHTS_SUM_NOT_ONE",
            "权重合计必须为 1，实际 %.6f" % (total_fixed / float(SCALE)),
            {"sum": total_fixed / float(SCALE), "expected": 1.0})


def load(path: str) -> dict:
    """读 match_weights.yaml 并校验。返回 {weights, threshold, raw}。

    YAML 结构（configs/match_weights.sample.yaml 是样例）：
        weights:
          complement: 0.35
          industry: 0.20
          semantic: 0.20
          market: 0.10
          activity: 0.10
          history: 0.05
        filters:
          min_display_score: 0.30
    """
    if not os.path.exists(path):
        raise WeightError("WEIGHTS_FILE_NOT_FOUND", "权重文件不存在：%s" % path)
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict) or "weights" not in raw:
        raise WeightError("WEIGHTS_INVALID", "配置缺少 weights 段")
    weights = raw["weights"]
    validate_weights(weights)
    filters = raw.get("filters") or {}
    threshold = filters.get("min_display_score", 0.0)
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
        raise WeightError("FILTER_INVALID", "min_display_score 必须是数字")
    if not (0.0 <= float(threshold) <= 1.0):
        raise WeightError("FILTER_INVALID",
                          "min_display_score 必须在 0–1 之间，实际 %r" % (threshold,))
    return {"weights": {f: float(weights[f]) for f in FACTORS},
            "threshold": float(threshold), "raw": raw}
