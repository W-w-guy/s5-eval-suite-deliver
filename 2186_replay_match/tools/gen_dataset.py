# -*- coding: utf-8 -*-
"""生成虚构评估集：100 张抽样需求卡 + 4000 对候选。

诚实性要点：`production_rank` 由**本脚本自己独立算一遍**（不 import cal/scoring），
按工单给的排序规则（得分降序、同分 candidate_pid 升序）写出。
这样「重放器复现 production_rank」才是两条独立路径的比对，
而不是「重放器跟它自己比」。

全部虚构：企业/候选用 pid 编号，无真实名称、无个人信息。
"""
from __future__ import annotations

import json
import os
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(HERE, "data")

CARDS = 100
PAIRS_TOTAL = 4000

# 与生产一致的权重（本脚本内联一份，刻意不 import cal.scoring）
W = {"complement": 0.35, "industry": 0.20, "semantic": 0.20,
     "market": 0.10, "activity": 0.10, "history": 0.05}
FACTORS = ("complement", "industry", "semantic", "market", "activity", "history")
SCALE = 1_000_000


def _fixed(x) -> int:
    return int((Decimal(str(x)) * SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _score(feats: dict, penalty: float) -> int:
    """独立实现一遍打分，不使用 cal/scoring。"""
    total = 0
    for f in FACTORS:
        total += _fixed(float(feats.get(f, 0.0)) * W[f])
    total -= _fixed(min(penalty, 0.30))
    return total


def _feats(seed: int) -> dict:
    """确定性特征：整数递推再除以 10，避免浮点累积误差。"""
    out = {}
    for j, f in enumerate(FACTORS):
        out[f] = ((seed * 7 + j * 3) % 11) / 10.0
    return out


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    cards = []
    pairs_made = 0
    cards_path = os.path.join(OUT_DIR, "eval_cards_100.jsonl")
    pairs_path = os.path.join(OUT_DIR, "eval_pairs_4000.jsonl")

    with open(cards_path, "w", encoding="utf-8", newline="\n") as fc, \
            open(pairs_path, "w", encoding="utf-8", newline="\n") as fp:
        for i in range(CARDS):
            demand_pid = "D%04d" % (i + 1)
            # 每张卡 40 对 → 100*40 = 4000 对
            matches = []
            for k in range(40):
                cpid = "C%04d" % (i * 40 + k + 1)
                feats = _feats(i * 40 + k + 1)
                penalty = ((i + k) % 4) * 0.05
                matches.append({"candidate_pid": cpid, "features": feats,
                                "penalty": penalty})
                fp.write(json.dumps({"demand_pid": demand_pid,
                                     "candidate_pid": cpid,
                                     "features": feats,
                                     "penalty": penalty},
                                    ensure_ascii=False) + "\n")
                pairs_made += 1

            # 独立算 production_rank：得分降序，同分 candidate_pid 升序
            scored = [(m["candidate_pid"], _score(m["features"], m["penalty"]))
                      for m in matches]
            scored.sort(key=lambda x: (-x[1], x[0]))
            card = {"demand_pid": demand_pid,
                    "matches": matches,
                    "production_rank": [c for c, _ in scored],
                    "production_scores": {c: s / float(SCALE) for c, s in scored}}
            cards.append(card)
            fc.write(json.dumps(card, ensure_ascii=False) + "\n")

    # 自检
    assert len(cards) == CARDS, len(cards)
    assert pairs_made == PAIRS_TOTAL, pairs_made
    dup = []
    for c in cards:
        pids = [m["candidate_pid"] for m in c["matches"]]
        if len(set(pids)) != len(pids):
            dup.append(c["demand_pid"])
    assert not dup, "候选 pid 在卡内重复：%s" % dup

    # 每张卡都要有并列（否则 tie-break 规则测不到）
    tie_cards = 0
    for c in cards:
        scores = list(c["production_scores"].values())
        if len(set(scores)) != len(scores):
            tie_cards += 1
    # 打印**相对路径**而不是绝对路径：双平台日志要能逐字节比对，
    # 绝对路径（E:\... vs /home/...）会让日志必然不同。
    print("WROTE %s（%d 张卡）" % (os.path.relpath(cards_path, HERE).replace(os.sep, "/"), len(cards)))
    print("WROTE %s（%d 对）" % (os.path.relpath(pairs_path, HERE).replace(os.sep, "/"), pairs_made))
    print("含并列候选的卡：%d/%d" % (tie_cards, len(cards)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
