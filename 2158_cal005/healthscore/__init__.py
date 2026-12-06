# -*- coding: utf-8 -*-
"""生产健康分模块（健康分与匹配校准 S2 侧的同一实现）。

★ 本文件是「唯一实现」：标准化、加权、状态判定都只在这里写一遍。
  离线重算工具 cal/ 必须 import 本模块，不得复制公式。
  测试 tools/check_no_dup.py 用 AST 扫描 cal/，确认其中没有权重乘法/百分制归一化。

版本号写入每行输出（engine_version）与 parquet 元数据，便于回溯「这批分是哪版算的」。
"""
from __future__ import annotations

from fractions import Fraction

VERSION = "1.4.2"

SUBITEMS = ("event", "interaction", "resource", "opportunity", "space")

# 各子项的归一化分母（生产口径）：raw / cap * 100，上限 100
CAPS = {
    "event": 40,         # 近 30 天有效事件条数
    "interaction": 50,   # 近 90 天互动次数
    "resource": 20,      # 资源发布/认领数
    "opportunity": 10,   # 商机推进次数
    "space": 30,         # 空间使用次数
}

DEFAULT_THRESHOLDS = {"active_min": 60, "silent_max": 40, "silent_days": 60}
DEFAULT_WEIGHTS = {"event": 30, "interaction": 25, "resource": 20,
                   "opportunity": 15, "space": 10}
MISSING_POLICIES = ("zero", "renormalize")


class HealthError(ValueError):
    """权重非法、子项未知、策略未知等可预期错误。"""


def validate_weights(weights) -> dict:
    """五项整数百分比，非负，和为 100。否则抛 HealthError。"""
    if not isinstance(weights, dict):
        raise HealthError("weights 必须是映射")
    miss = [k for k in SUBITEMS if k not in weights]
    if miss:
        raise HealthError("weights 缺少子项：%s" % ",".join(miss))
    extra = [k for k in weights if k not in SUBITEMS]
    if extra:
        raise HealthError("weights 含未知子项：%s" % ",".join(sorted(extra)))
    out = {}
    for k in SUBITEMS:
        v = weights[k]
        if isinstance(v, bool) or not isinstance(v, int):
            raise HealthError("weights.%s 必须是整数（当前 %r）" % (k, v))
        if v < 0:
            raise HealthError("weights.%s 不能为负（当前 %d）" % (k, v))
        out[k] = v
    total = sum(out.values())
    if total != 100:
        raise HealthError("weights 之和必须为 100，当前 %d（%s）" % (
            total, " + ".join("%s=%d" % (k, out[k]) for k in SUBITEMS)))
    return out


def normalize(subitem: str, raw) -> Fraction:
    """单子项归一化到 0..100（精确分数，不落地浮点）。raw=None 表示缺失。"""
    if raw is None:
        return Fraction(0)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise HealthError("子项 %s 的原始值必须是整数或 null（当前 %r）" % (subitem, raw))
    if raw < 0:
        raise HealthError("子项 %s 的原始值不能为负（当前 %d）" % (subitem, raw))
    cap = CAPS[subitem]
    v = Fraction(raw * 100, cap)
    return v if v < 100 else Fraction(100)


def compute(snapshot: dict, weights: dict, missing_policy: str = "zero") -> dict:
    """算一行。返回 score(整数) 与逐子项归一化值、贡献分(精确分数)。"""
    if missing_policy not in MISSING_POLICIES:
        raise HealthError("missing_policy 只能是 %s" % "/".join(MISSING_POLICIES))
    w = validate_weights(weights)

    norms = {}
    present = []
    for k in SUBITEMS:
        raw = snapshot.get(k)
        norms[k] = normalize(k, raw)
        if raw is not None:
            present.append(k)

    contrib = {}
    if missing_policy == "zero":
        for k in SUBITEMS:
            # 缺失子项按 0 分计入，权重仍留在它身上
            contrib[k] = Fraction(w[k], 100) * norms[k]
    else:
        avail_w = sum(w[k] for k in present)
        if avail_w == 0:
            # 没有任何可用子项：全部缺失或可用子项权重均为 0
            for k in SUBITEMS:
                contrib[k] = Fraction(0)
        else:
            for k in SUBITEMS:
                if k in present:
                    contrib[k] = Fraction(w[k], avail_w) * norms[k]
                else:
                    contrib[k] = Fraction(0)

    exact = sum(contrib.values(), Fraction(0))
    return {
        "score_exact": exact,
        "score": round_half_up(exact),
        "norms": norms,
        "contrib": contrib,
        "missing": [k for k in SUBITEMS if k not in present],
        "policy": missing_policy,
    }


def round_half_up(x: Fraction) -> int:
    """四舍五入到整数（不用 Python round 的银行家舍入）。"""
    n = x.numerator
    d = x.denominator
    return (2 * n + d) // (2 * d)


def state_of(score: int, days_since_active: int, thresholds: dict | None = None) -> str:
    """三态：silent / active / warm。

    silent 优先判：天数够久且分数够低。
    """
    t = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        t.update(thresholds)
    for k in ("active_min", "silent_max", "silent_days"):
        if not isinstance(t.get(k), int) or isinstance(t.get(k), bool):
            raise HealthError("thresholds.%s 必须是整数" % k)
    if days_since_active >= t["silent_days"] and score <= t["silent_max"]:
        return "silent"
    if score >= t["active_min"]:
        return "active"
    return "warm"


def replay_row(snapshot: dict, weights: dict, missing_policy: str,
               thresholds: dict | None = None) -> dict:
    """重算一行并组装输出记录（字段顺序固定，便于逐字节复现）。"""
    r = compute(snapshot, weights, missing_policy)
    days = snapshot.get("days_since_active")
    if days is None:
        raise HealthError("快照缺少 days_since_active")
    state = state_of(r["score"], int(days), thresholds)
    rec = {
        "company_pid": snapshot["company_pid"],
        "snapshot_date": snapshot["snapshot_date"],
        "score": r["score"],
        "state": state,
        "engine_version": VERSION,
    }
    for k in SUBITEMS:
        rec["contrib_" + k] = round2(r["contrib"][k])
    for k in SUBITEMS:
        rec["norm_" + k] = round2(r["norms"][k])
    return rec


def round2(x: Fraction) -> float:
    """精确分数转两位小数的浮点（先精确四舍五入再转，避免二进制漂移）。"""
    scaled = round_half_up(x * 100)
    return scaled / 100.0
