# -*- coding: utf-8 -*-
"""生成评估集与「生产基准排序」（production_rank）。

★ 关键：本脚本**刻意不 import matchscore**。
  只有两条独立实现算出的排序一致，AC1 的 Kendall tau = 1 才算真证据；
  如果这里 import 被测模块，那就是自证自话（同一个公式跑两遍必然相等）。

★ 数据全部虚构：demand_pid 形如 d-0001、candidate_pid 形如 c-100001，
  特征分项由固定种子伪随机生成，不含任何真实企业或个人。

★ 刻意构造同分候选：
  每 7 张卡里有 1 张，把其中两个候选的特征做成完全相同 → 得分必然相同，
  此时生产基准用 candidate_pid 升序打破平局。AC3 要验的就是这条规则，
  如果数据里根本没有同分，AC3 等于没测。

产出：
  data/eval_set.jsonl        4000 对（100 张卡 × 40 候选），含 production_rank
  data/demand_index.json     每张卡的候选数与是否含同分，便于抽样核对
用法：python tools/gen_fixtures.py [--force]
"""
from __future__ import annotations

import argparse
import json
import os
import random

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 与生产一致的特征分项名（这里写死是为了不依赖被测模块，属于刻意的重复）
FEATURES = ("industry", "region", "scale", "intent", "history")
# 生产当前权重（整数百分比，合计 100）—— 同样是独立抄写，不是 import
PROD_WEIGHTS = {"industry": 30, "region": 20, "scale": 15, "intent": 25, "history": 10}
MIN_DISPLAY_BP = 4000

N_DEMANDS = 100
N_PER_DEMAND = 40
SEED = 20261206


def score(features):
    """独立实现的打分（整数基点 0..10000）。"""
    total = 0
    for k in FEATURES:
        total += PROD_WEIGHTS[k] * features[k]
    return total


def rank(rows):
    """独立实现的排序：得分降序，同分按 candidate_pid 升序。"""
    pairs = [(r["candidate_pid"], score(r["features"])) for r in rows]
    pairs.sort(key=lambda t: (-t[1], t[0]))
    return [{"candidate_pid": c, "score_bp": s, "rank": i}
            for i, (c, s) in enumerate(pairs, 1)]


def build():
    rnd = random.Random(SEED)
    eval_rows, index = [], []
    cin = 100001
    for di in range(N_DEMANDS):
        demand_pid = "d-%04d" % (di + 1)
        has_tie = (di % 7 == 3)                 # 每 7 张卡里 1 张含同分候选
        rows = []
        for ci in range(N_PER_DEMAND):
            feats = {k: rnd.randint(0, 100) for k in FEATURES}
            rows.append({"candidate_pid": "c-%06d" % cin, "features": feats})
            cin += 1
        if has_tie:
            # 把最后一个候选的特征整份复制成倒数第二个 → 两者得分必然相同
            rows[-1]["features"] = dict(rows[-2]["features"])
        ranked = rank(rows)
        by_cid = {r["candidate_pid"]: r for r in ranked}
        for r in rows:
            m = by_cid[r["candidate_pid"]]
            eval_rows.append({
                "demand_pid": demand_pid,
                "candidate_pid": r["candidate_pid"],
                "features": r["features"],
                "production_score_bp": m["score_bp"],
                "production_rank": m["rank"],
            })
        scores = [r["score_bp"] for r in ranked]
        index.append({"demand_pid": demand_pid, "n_candidates": len(rows),
                      "has_tie": has_tie,
                      "n_distinct_scores": len(set(scores)),
                      "top_candidate": ranked[0]["candidate_pid"],
                      "top_score_bp": ranked[0]["score_bp"]})
    return eval_rows, index


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    ev = os.path.join(HERE, "data", "eval_set.jsonl")
    if os.path.exists(ev) and not a.force:
        print("[SKIP] data/eval_set.jsonl 已存在（--force 可重生成）")
        return 0
    rows, index = build()
    write_jsonl(ev, rows)
    with open(os.path.join(HERE, "data", "demand_index.json"), "w",
              encoding="utf-8", newline="\n") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write("\n")
    ties = sum(1 for x in index if x["has_tie"])
    print("[OK] eval pairs=%d demands=%d ties_cards=%d seed=%d"
          % (len(rows), len(index), ties, SEED))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
