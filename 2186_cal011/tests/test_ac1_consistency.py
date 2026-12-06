# -*- coding: utf-8 -*-
"""AC1：用生产当前权重重放，100 张抽样需求卡的 Kendall tau 均为 1（测试通过）。

判据要点：
  · 必须是 100 张卡**全部**核，不是抽几张看看（工单说「100 张抽样需求卡」）；
  · production_rank 来自 tools/gen_fixtures.py 的**独立实现**（该脚本刻意不 import
    matchscore），所以两条路径一致才是真证据，不是同一个公式跑两遍；
  · 除 tau 外还逐行断言 score_bp 与 production_score_bp 相等、rank 与
    production_rank 相等，并断言候选集合一致（防止「排序对了但漏了候选」）；
  · 配一条反向对照：把其中一张卡的顺序打乱后 tau 必须不再是 1，
    否则「tau 恒为 1」可能只是计算函数写错了。
"""
from __future__ import annotations

import matchscore
from conftest import kendall_tau


def _replay_card(pairs, cfg):
    return matchscore.rank_candidates(
        pairs, weights=cfg["weights"], min_display_bp=cfg["min_display_bp"])


def test_all_100_demands_tau_equals_1(eval_rows, prod_cfg):
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)
    assert len(by_demand) == 100, "评估集应有 100 张需求卡，实际 %d" % len(by_demand)

    taus = {}
    for demand_pid, pairs in by_demand.items():
        got = _replay_card(pairs, prod_cfg)
        # 按 candidate_pid 对齐后比较位次
        got_rank = {g["candidate_pid"]: g["rank"] for g in got}
        prod_rank = {p["candidate_pid"]: p["production_rank"] for p in pairs}
        assert set(got_rank) == set(prod_rank), (
            "%s 候选集合不一致：多 %s / 少 %s"
            % (demand_pid, set(got_rank) - set(prod_rank), set(prod_rank) - set(got_rank)))
        pids = sorted(prod_rank)
        taus[demand_pid] = kendall_tau(
            [got_rank[p] for p in pids], [prod_rank[p] for p in pids])

    bad = {k: v for k, v in taus.items() if v != 1.0}
    assert not bad, "有 %d 张卡的 Kendall tau 不为 1：%s" % (len(bad), list(bad.items())[:5])
    assert len(taus) == 100


def test_scores_and_ranks_match_production_exactly(eval_rows, prod_cfg):
    """逐行核对 score_bp 与 rank，不只是 tau。"""
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)
    mism = []
    for demand_pid, pairs in by_demand.items():
        got = {g["candidate_pid"]: g for g in _replay_card(pairs, prod_cfg)}
        for p in pairs:
            g = got[p["candidate_pid"]]
            if g["score_bp"] != p["production_score_bp"]:
                mism.append((demand_pid, p["candidate_pid"], "score",
                             g["score_bp"], p["production_score_bp"]))
            if g["rank"] != p["production_rank"]:
                mism.append((demand_pid, p["candidate_pid"], "rank",
                             g["rank"], p["production_rank"]))
    assert not mism, "共 %d 处不一致，前 5 处：%s" % (len(mism), mism[:5])


def test_tau_is_not_vacuously_one(eval_rows, prod_cfg):
    """反向对照：故意打乱一张卡的顺序，tau 必须掉下来。

    没有这条，「tau 恒为 1」无法区分「实现正确」与「kendall_tau 写坏了」。
    """
    by_demand = {}
    for r in eval_rows:
        by_demand.setdefault(r["demand_pid"], []).append(r)
    demand_pid = sorted(by_demand)[0]
    pairs = by_demand[demand_pid]
    got = _replay_card(pairs, prod_cfg)
    base = {g["candidate_pid"]: g["rank"] for g in got}
    pids = sorted(base)
    perfect = kendall_tau([base[p] for p in pids], [base[p] for p in pids])
    assert perfect == 1.0

    shuffled = list(reversed([base[p] for p in pids]))
    tau_bad = kendall_tau([base[p] for p in pids], shuffled)
    assert tau_bad < 1.0, "打乱后 tau 仍为 1，说明 kendall_tau 本身失效"


def test_match_version_is_production_version(eval_rows, prod_cfg):
    """打分函数必须是生产同一实现：版本号与模块版本一致。"""
    got = _replay_card(eval_rows[:5], prod_cfg)
    assert matchscore.VERSION == "2.3.1"
    assert all(g is not None for g in got)
