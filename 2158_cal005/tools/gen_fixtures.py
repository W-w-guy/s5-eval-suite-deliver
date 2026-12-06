# -*- coding: utf-8 -*-
"""生成虚构快照夹具。

★ 本脚本刻意**不 import healthscore**：它自己按 README 公式独立算一遍 health_score，
  写进快照。重算工具再去复现这些值——两条独立路径对上，AC1 才算证据。
  若两条路径结论不同，说明有一处口径错了，宁可测试红也不许绕过。

用法：python tools/gen_fixtures.py
"""
from __future__ import annotations

import argparse
import json
import os
import random
from fractions import Fraction

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUB = ("event", "interaction", "resource", "opportunity", "space")
CAP = {"event": 40, "interaction": 50, "resource": 20, "opportunity": 10, "space": 30}
# 生产当前权重（与 configs/weights_production.yaml 一致；这里独立写一份字面量）
PROD_W = {"event": 30, "interaction": 25, "resource": 20, "opportunity": 15, "space": 10}
TH = {"active_min": 60, "silent_max": 40, "silent_days": 60}


def _half_up(x: Fraction) -> int:
    return (2 * x.numerator + x.denominator) // (2 * x.denominator)


def _score_zero_policy(row):
    """缺失子项按 0 分：score = Σ w_i/100 * min(100, raw_i/cap_i*100)"""
    total = Fraction(0)
    for k in SUB:
        raw = row.get(k)
        if raw is None:
            continue                      # 缺失 → 该项贡献 0
        norm = Fraction(raw * 100, CAP[k])
        if norm > 100:
            norm = Fraction(100)
        total += Fraction(PROD_W[k], 100) * norm
    return _half_up(total)


def _state(score, days):
    if days >= TH["silent_days"] and score <= TH["silent_max"]:
        return "silent"
    if score >= TH["active_min"]:
        return "active"
    return "warm"


def make_row(rng, i, allow_missing=True):
    row = {"company_pid": "cp-%05d" % (100000 + i),
           "snapshot_date": "2026-%02d-%02d" % (rng.randint(1, 12), rng.randint(1, 28))}
    for k in SUB:
        cap = CAP[k]
        mode = rng.random()
        if mode < 0.06 and allow_missing:
            row[k] = None                 # 约 6% 子项缺失
        elif mode < 0.15:
            row[k] = cap                  # 打满
        elif mode < 0.25:
            row[k] = 0                    # 清零
        else:
            row[k] = rng.randint(0, cap + 5)   # 允许略超 cap，验证归一化截顶
    row["days_since_active"] = rng.choice([0, 3, 7, 15, 30, 45, 59, 60, 61, 90, 120])
    row["health_score"] = _score_zero_policy(row)
    row["health_state"] = _state(row["health_score"], row["days_since_active"])
    return row


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=os.path.join(HERE, "data"))
    ap.add_argument("--perf-rows", type=int, default=100000)
    ap.add_argument("--perf", action="store_true", help="额外生成性能夹具")
    a = ap.parse_args(argv)
    os.makedirs(a.outdir, exist_ok=True)

    rng = random.Random(20261130)

    # 1) 小样本：全部子项齐全（基准一致性用）
    full = [make_row(rng, i, allow_missing=False) for i in range(200)]
    n1 = write_jsonl(os.path.join(a.outdir, "snapshots_full.jsonl"), full)

    # 2) 含缺失子项样本（missing_policy 两种口径用）
    miss = []
    for i in range(120):
        r = make_row(rng, 5000 + i, allow_missing=True)
        r["health_score"] = _score_zero_policy(r)
        r["health_state"] = _state(r["health_score"], r["days_since_active"])
        miss.append(r)
    # 补 4 条「指定缺失位置」的定向样本，方便断言具体缺失集合
    for idx, drop in enumerate([("resource",), ("resource", "space"),
                                ("event", "interaction", "resource", "opportunity", "space"),
                                ("interaction",)]):
        r = {"company_pid": "cp-miss-%02d" % idx, "snapshot_date": "2026-06-01"}
        for k in SUB:
            r[k] = None if k in drop else CAP[k]
        r["days_since_active"] = 10
        r["health_score"] = _score_zero_policy(r)
        r["health_state"] = _state(r["health_score"], r["days_since_active"])
        miss.append(r)
    n2 = write_jsonl(os.path.join(a.outdir, "snapshots_missing.jsonl"), miss)

    print("snapshots_full.jsonl    %d 行" % n1)
    print("snapshots_missing.jsonl %d 行（含 4 条定向缺失样本）" % n2)

    if a.perf:
        big = [make_row(rng, i, allow_missing=False) for i in range(a.perf_rows)]
        n3 = write_jsonl(os.path.join(a.outdir, "snapshots_perf.jsonl"), big)
        print("snapshots_perf.jsonl    %d 行" % n3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
