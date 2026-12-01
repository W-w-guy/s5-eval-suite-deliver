# -*- coding: utf-8 -*-
"""AC1：用生产当前权重重放，100 张抽样需求卡的 Kendall tau 均为 1。

「均为 1」必须逐卡核对，不能只看最小值——min=1 与「100 张都是 1」在数学上等价，
但逐卡列出才能在某张卡出问题时直接定位到是哪一张。
production_rank 由生成脚本独立算一遍（不 import cal/scoring），
所以这里是两条独立路径的比对，不是重放器跟它自己比。
"""
from __future__ import annotations

import os

import pytest

from cal import replay, scoring, weights as W


def test_tau_of_identical_ranking_is_one():
    """自证：tau 函数本身要先正确，否则 100 张全 1 可能是恒返回 1。"""
    assert replay.kendall_tau(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert replay.kendall_tau(["a", "b", "c"], ["c", "b", "a"]) == -1.0
    assert 0 < replay.kendall_tau(["a", "b", "c"], ["a", "c", "b"]) < 1


def test_tau_rejects_different_sets():
    with pytest.raises(ValueError):
        replay.kendall_tau(["a", "b"], ["a", "c"])


def test_all_100_cards_tau_is_one(dataset, prod_weights):
    res = replay.check_consistency(dataset, prod_weights, threshold=0.0)
    assert res["count"] == 100, "抽样卡应为 100 张，实际 %d" % res["count"]
    assert res["all_identical"] is True
    assert res["min_tau"] == 1.0, "最小 tau 为 %r，应为 1.0" % res["min_tau"]
    # 逐卡列出，任何一张出问题都能直接定位
    bad = [(c["demand_pid"], c["tau"]) for c in res["cards"] if c["tau"] != 1.0]
    assert not bad, "这些卡的 tau 不为 1：%s" % bad


def test_every_card_has_production_rank(cards):
    """数据集自身完整性：每张卡都有 production_rank，且与候选集合一致。"""
    for c in cards:
        prod = c["production_rank"]
        cands = [m["candidate_pid"] for m in c["matches"]]
        assert set(prod) == set(cands), "%s 的 production_rank 与候选集合不一致" % c["demand_pid"]
        assert len(prod) == len(cands)


def test_replay_rank_matches_production_rank_exactly(dataset, prod_weights):
    """逐卡比对列表本身（不只是 tau）。"""
    for card in dataset["cards"]:
        rows = replay.replay_card(card, prod_weights, 0.0, card["matches"])
        got = [r["candidate_pid"] for r in rows]
        assert got == card["production_rank"], (
            "%s 重放排序与生产不同：%r vs %r"
            % (card["demand_pid"], got[:5], card["production_rank"][:5]))


def test_tau_drops_when_tiebreak_is_broken(dataset, prod_weights, monkeypatch):
    """反证：把 tie-break 改成 candidate_pid 降序，tau 必须不再全 1。

    没有这条，「100 张全 1」可能只是因为数据里没有并列候选。
    本数据集每张卡都有并列（生成脚本自检过），所以这条能咬住。
    """
    orig = scoring.rank_candidates

    def broken(demand, candidates, weights, top_n=0):
        scored = [(c.get("candidate_pid"), scoring.score_pair(demand, c, weights))
                  for c in candidates]
        scored.sort(key=lambda x: (-x[1], _rev(x[0])))
        return scored

    def _rev(s):
        return [-ord(ch) for ch in str(s)]

    monkeypatch.setattr(scoring, "rank_candidates", broken)
    res = replay.check_consistency(dataset, prod_weights, threshold=0.0)
    assert res["all_identical"] is False, "tie-break 改反了却仍然全部一致"
    assert res["min_tau"] < 1.0


def test_tau_drops_when_weight_changed(dataset, prod_weights):
    """反证：换一套差异较大的合法权重，tau 必须下降。"""
    alt = {"complement": 0.05, "industry": 0.05, "semantic": 0.50,
           "market": 0.10, "activity": 0.15, "history": 0.15}
    W.validate_weights(alt)
    res = replay.check_consistency(dataset, alt, threshold=0.0)
    assert res["all_identical"] is False, "换了权重却仍然全部一致，比对无效"
