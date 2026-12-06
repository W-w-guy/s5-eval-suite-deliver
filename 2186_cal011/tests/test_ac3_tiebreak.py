# -*- coding: utf-8 -*-
"""AC3：得分相同的候选按 candidate_pid 升序排列（测试断言）。

判据要点：
  · 必须在**评估集里真实存在的同分卡**上验（data 里有 14 张卡刻意造了同分），
    而不是自己造两行数据 —— 自造数据测不到生产数据的分布；
  · 断言同分组内的 candidate_pid 序列严格升序，且这些候选的 score_bp 完全相等
    （先证明它们真的同分，再证明排序正确，否则「升序」可能只是碰巧）；
  · 配反向对照：把 tie-break 改成降序后，本用例必须失败（写在变异清单 M 里）；
  · 另验 rank 连续无重复（1..n），防止同分时并列同一个 rank。
"""
from __future__ import annotations

import matchscore


def _rank_card(pairs, cfg):
    return matchscore.rank_candidates(
        pairs, weights=cfg["weights"], min_display_bp=cfg["min_display_bp"])


def _tie_groups(ranked):
    """把相邻且 score_bp 相同的候选聚成一组。"""
    groups, cur = [], []
    for g in ranked:
        if cur and g["score_bp"] != cur[0]["score_bp"]:
            if len(cur) > 1:
                groups.append(cur)
            cur = []
        cur.append(g)
    if len(cur) > 1:
        groups.append(cur)
    return groups


def test_ties_sorted_by_candidate_pid_ascending(eval_rows, prod_cfg):
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)

    checked_cards = 0
    for demand_pid, pairs in by_demand.items():
        ranked = _rank_card(pairs, prod_cfg)
        for grp in _tie_groups(ranked):
            pids = [g["candidate_pid"] for g in grp]
            scores = {g["score_bp"] for g in grp}
            # 前提：这一组确实同分（否则「升序」是碰巧成立）
            assert len(scores) == 1, (
                "%s 同分组内分数不一致：%s" % (demand_pid, scores))
            assert pids == sorted(pids), (
                "%s 同分组未按 candidate_pid 升序：%s" % (demand_pid, pids))
            checked_cards += 1
    assert checked_cards >= 14, (
        "评估集里应有 14 张卡含同分候选，实际核到 %d 组 —— 数据构造有问题" % checked_cards)


def test_tie_break_differs_from_reverse_order(eval_rows, prod_cfg):
    """反向对照：同分组若按降序排，本用例会失败。

    直接构造一个同分组，把排序键反过来验一次，证明「升序」不是自动成立的。
    """
    feats = {"industry": 80, "region": 70, "scale": 60, "intent": 50, "history": 40}
    pairs = [
        {"demand_pid": "d-x", "candidate_pid": "c-3", "features": dict(feats)},
        {"demand_pid": "d-x", "candidate_pid": "c-1", "features": dict(feats)},
        {"demand_pid": "d-x", "candidate_pid": "c-2", "features": dict(feats)},
    ]
    ranked = _rank_card(pairs, prod_cfg)
    got = [g["candidate_pid"] for g in ranked]
    assert got == ["c-1", "c-2", "c-3"], "同分应按 candidate_pid 升序，实得 %s" % got
    # 反序键必须得出另一个结果，否则说明排序根本没看 pid
    rev = sorted(ranked, key=lambda g: (-g["score_bp"], [-ord(c) for c in g["candidate_pid"]]))
    assert [g["candidate_pid"] for g in rev] != got, "反向键与正序结果相同，tie-break 未生效"


def test_ranks_are_consecutive_without_duplicates(eval_rows, prod_cfg):
    """同分不得并列同一个 rank：rank 必须是 1..n 的排列。"""
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)
    for demand_pid, pairs in by_demand.items():
        ranked = _rank_card(pairs, prod_cfg)
        ranks = [g["rank"] for g in ranked]
        assert ranks == list(range(1, len(ranked) + 1)), (
            "%s 的 rank 不是 1..n 的排列：%s" % (demand_pid, ranks[:10]))


def test_tie_break_is_stable_regardless_of_input_order(eval_rows, prod_cfg):
    """候选输入顺序打乱后，输出排序必须完全相同（结果确定）。"""
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)
    demand_pid = sorted(by_demand)[0]
    pairs = by_demand[demand_pid]
    a = [g["candidate_pid"] for g in _rank_card(pairs, prod_cfg)]
    b = [g["candidate_pid"] for g in _rank_card(list(reversed(pairs)), prod_cfg)]
    assert a == b, "输入顺序变化导致输出顺序变化，排序不确定"

def test_threshold_boundary_is_inclusive():
    """展示阈值边界：得分恰好等于 min_display_bp 时必须算「高于展示阈值」（>=）。

    变异 M10 把 >= 改成 > 后本用例失败 —— 数据里没有「恰好等于阈值」的样本时，
    > 与 >= 结果完全一样，那条规则等于没测。
    """
    feats = {"industry": 80, "region": 70, "scale": 60, "intent": 50, "history": 40}
    exact = matchscore.compute(feats)          # 该候选的确切得分
    pairs = [{"demand_pid": "d-t", "candidate_pid": "c-1", "features": dict(feats)}]

    ranked = matchscore.rank_candidates(
        pairs, weights=matchscore.DEFAULT_WEIGHTS, min_display_bp=exact)
    assert ranked[0]["score_bp"] == exact
    assert ranked[0]["above_min_display"] is True, (
        "得分恰好等于阈值时应算高于阈值（>= 语义），实得 %s" % ranked[0]["above_min_display"])

    ranked2 = matchscore.rank_candidates(
        pairs, weights=matchscore.DEFAULT_WEIGHTS, min_display_bp=exact + 1)
    assert ranked2[0]["above_min_display"] is False, "低于阈值 1 分时应为 False"
