# -*- coding: utf-8 -*-
"""AC3：得分相同的候选按 candidate_pid 升序排列（测试）。

要点：必须**构造出真正同分**的候选来测，否则这条规则永不生效。
本数据集每张卡都有并列（生成脚本自检过），但这里另外写一组手造的最小用例，
把「同分」这件事钉死，不依赖数据集的偶然性。
"""
from __future__ import annotations

import json
import os
import time

import pytest

from cal import replay, scoring, weights as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W_PROD = dict(scoring.PRODUCTION_WEIGHTS)


def _same_score_candidates(pids):
    """构造若干得分完全相同的候选。"""
    feats = {f: 0.6 for f in scoring.FACTORS}
    return [{"candidate_pid": p, "features": dict(feats), "penalty": 0.0} for p in pids]


def test_tie_break_ascending_candidate_pid():
    cands = _same_score_candidates(["C0003", "C0001", "C0002"])
    ranked = scoring.rank_candidates({}, cands, W_PROD)
    assert [c for c, _ in ranked] == ["C0001", "C0002", "C0003"]


def test_tie_break_is_not_input_order():
    """同分时必须按 pid 升序，而不是按输入顺序——两者在这里刻意不同。"""
    cands = _same_score_candidates(["C0009", "C0002", "C0005"])
    ranked = scoring.rank_candidates({}, cands, W_PROD)
    assert [c for c, _ in ranked] == ["C0002", "C0005", "C0009"], (
        "同分时按了输入顺序而不是 pid 升序")
    assert [c for c, _ in ranked] != ["C0009", "C0002", "C0005"]


def test_tie_break_is_deterministic_across_runs():
    """同样输入跑 5 次，排序必须完全一致（不能依赖 dict/set 迭代顺序）。"""
    cands = _same_score_candidates(["C%04d" % i for i in range(1, 21)])
    results = []
    for _ in range(5):
        import random
        shuffled = list(cands)
        random.Random(1234).shuffle(shuffled)
        ranked = scoring.rank_candidates({}, shuffled, W_PROD)
        results.append([c for c, _ in ranked])
    assert all(r == results[0] for r in results), "多次运行排序不一致"
    assert results[0] == sorted(results[0]), "结果不是 pid 升序"


def test_real_dataset_has_ties_and_they_are_ordered(cards):
    """真实数据集里每张卡的并列候选，必须按 pid 升序。"""
    tie_cards = 0
    for card in cards:
        rows = replay.replay_card(card, W_PROD, 0.0, card["matches"])
        # 按得分分组
        groups = {}
        for r in rows:
            groups.setdefault(round(r["score"], 6), []).append(r["candidate_pid"])
        for score, pids in groups.items():
            if len(pids) > 1:
                tie_cards += 1
                assert pids == sorted(pids), (
                    "%s 中得分 %r 的并列候选未按 pid 升序：%r"
                    % (card["demand_pid"], score, pids))
    assert tie_cards > 0, "整个数据集没有任何并列候选，tie-break 规则没被真正测到"


def test_rank_field_is_sequential(cards):
    """rank 必须从 1 开始连续，且与列表顺序一致。"""
    card = cards[0]
    rows = replay.replay_card(card, W_PROD, 0.0, card["matches"])
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))


def test_scores_are_descending(cards):
    """rank 顺序必须对应得分不升。"""
    card = cards[0]
    rows = replay.replay_card(card, W_PROD, 0.0, card["matches"])
    scores = [r["score"] for r in rows]
    assert scores == sorted(scores, reverse=True)


def test_above_threshold_flag_matches_threshold(sample_cfg):
    """above_threshold 必须严格对应「得分 ≥ 展示阈值」。"""
    th = sample_cfg["threshold"]
    card = {"demand_pid": "D0001",
            "matches": _same_score_candidates(["C0001", "C0002"])}
    rows = replay.replay_card(card, sample_cfg["weights"], th, card["matches"])
    for r in rows:
        assert r["above_threshold"] == (round(r["score"], 6) >= th), r


# --- 性能：4000 对 ≤ 10 秒 -------------------------------------------------
def test_4000_pairs_under_ten_seconds(dataset, prod_weights):
    """工单明确要求 4000 对重放 ≤10 秒。

    先预热一次再计时，避免把首次 import/编译的开销算进去（那是环境成本，不是算法成本）。
    """
    replay.replay_all(dataset, prod_weights, 0.0)          # 预热
    t0 = time.time()
    rows = replay.replay_all(dataset, prod_weights, 0.0)
    elapsed = time.time() - t0
    assert len(rows) == 4000, "行数应为 4000，实际 %d" % len(rows)
    assert elapsed <= 10.0, "4000 对耗时 %.3fs，超过 10 秒预算" % elapsed


def test_parquet_has_all_required_columns(tmp_path, dataset, prod_weights):
    """输出必须含工单点名的五列，外加版本与权重指纹。"""
    rows = replay.replay_all(dataset, prod_weights, 0.0)
    out = os.path.join(str(tmp_path), "o.parquet")
    n = replay.write_parquet(rows, out)
    assert n == 4000
    back = replay.read_parquet(out)
    need = {"demand_pid", "candidate_pid", "score", "rank", "above_threshold"}
    assert need.issubset(set(back[0].keys())), back[0].keys()
    assert back[0]["match_module_version"] == scoring.MATCH_MODULE_VERSION
    assert back[0]["weights_fingerprint"] == scoring.weights_fingerprint(prod_weights)
    assert abs(back[0]["weights_sum"] - 1.0) < 1e-9


def test_parquet_roundtrip_preserves_ranking(tmp_path, dataset, prod_weights):
    """写盘再读回，排序与得分不能变（parquet 编码不应引入误差）。"""
    rows = replay.replay_all(dataset, prod_weights, 0.0)
    out = os.path.join(str(tmp_path), "o.parquet")
    replay.write_parquet(rows, out)
    back = replay.read_parquet(out)
    key = lambda r: (r["demand_pid"], r["rank"])       # noqa: E731
    a = sorted(rows, key=key)
    b = sorted(back, key=key)
    for x, y in zip(a, b):
        assert x["candidate_pid"] == y["candidate_pid"]
        assert scoring.to_fixed(x["score"]) == scoring.to_fixed(y["score"])


def test_above_threshold_can_be_false():
    """必须存在 above_threshold=false 的行，否则这个字段等于恒真。

    原测试用 0.30 阈值、0.6 特征值，得分约 0.6，全部超过阈值——
    于是「恒为 True」的变异抓不到。这里刻意构造低于阈值的候选。
    """
    card = {"demand_pid": "D0001",
            "matches": [{"candidate_pid": "C0001",
                         "features": {f: 0.65 for f in scoring.FACTORS},
                         "penalty": 0.0},
                        {"candidate_pid": "C0002",
                         "features": {f: 0.25 for f in scoring.FACTORS},
                         "penalty": 0.30}]}
    rows = replay.replay_card(card, W_PROD, 0.30, card["matches"])
    flags = {r["candidate_pid"]: r["above_threshold"] for r in rows}
    assert flags["C0001"] is True, flags
    assert flags["C0002"] is False, "低分候选竟被标为 above_threshold=true：%s" % flags
    assert any(r["above_threshold"] for r in rows)
    assert not all(r["above_threshold"] for r in rows)


def test_threshold_boundary_is_inclusive():
    """得分恰好等于阈值时应算「高于阈值」（>= 而非 >）。"""
    score = 0.40
    feats = {f: score / 1.0 for f in scoring.FACTORS}   # 权重和为 1 ⇒ 得分恰为 score
    card = {"demand_pid": "D0001",
            "matches": [{"candidate_pid": "C0001", "features": feats, "penalty": 0.0}]}
    rows = replay.replay_card(card, W_PROD, score, card["matches"])
    assert abs(rows[0]["score"] - score) < 1e-9, rows[0]["score"]
    assert rows[0]["above_threshold"] is True, "恰好等于阈值却被判为否"


def test_raised_threshold_makes_everything_false():
    """把阈值抬到 1.0 以上时，所有候选都应 below threshold。"""
    card = {"demand_pid": "D0001",
            "matches": _same_score_candidates(["C0001", "C0002"])}
    rows = replay.replay_card(card, W_PROD, 0.999, card["matches"])
    assert all(r["above_threshold"] is False for r in rows), rows
