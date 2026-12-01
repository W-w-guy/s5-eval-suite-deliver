# -*- coding: utf-8 -*-
"""重放核心：按给定权重重算每张需求卡的候选得分与排序，并写 parquet。

输出每行的字段（工单点名）：
    demand_pid, candidate_pid, score, rank, above_threshold
另附三个可追溯字段：match_module_version、weights_fingerprint、weights_sum。

一致性判据（AC1）：用生产当前权重重放时，每张需求卡的候选排序与 production_rank
完全一致，即 Kendall tau = 1。tau 为 1 等价于「两个排序完全相同」——
但本包仍实现通用的 tau（也能报出 0.8 这种部分一致），因为它能定位到「差多少」，
而「是否相等」只能回答「是不是」。差一点和差很多，排查成本完全不同。
"""
from __future__ import annotations

from cal import scoring

OUTPUT_COLUMNS = ("demand_pid", "candidate_pid", "score", "rank",
                  "above_threshold", "match_module_version",
                  "weights_fingerprint", "weights_sum")


def replay_card(card: dict, weights: dict, threshold: float,
                matches: list) -> list:
    """对一张需求卡重放，返回该卡的行列表（按 rank 升序）。

    matches: [{candidate_pid, features, penalty}, ...] 是这张卡的候选对。
    """
    demand_pid = card["demand_pid"]
    ranked = scoring.rank_candidates(
        {"demand_pid": demand_pid}, matches, weights, top_n=0)
    fingerprint = scoring.weights_fingerprint(weights)
    wsum = sum(float(weights[f]) for f in scoring.FACTORS)
    rows = []
    for i, (cpid, s_fixed) in enumerate(ranked, start=1):
        score = scoring.from_fixed(s_fixed)
        rows.append({
            "demand_pid": demand_pid,
            "candidate_pid": cpid,
            "score": score,
            "rank": i,
            "above_threshold": bool(s_fixed >= scoring.to_fixed(threshold)),
            "match_module_version": scoring.MATCH_MODULE_VERSION,
            "weights_fingerprint": fingerprint,
            "weights_sum": round(wsum, 6),
        })
    return rows


def replay_all(dataset: dict, weights: dict, threshold: float = 0.0) -> list:
    """对整份评估集重放。

    dataset 结构：
        {"cards": [{"demand_pid": ..., "matches": [{candidate_pid, features, penalty}, ...]}, ...]}
    """
    rows = []
    for card in dataset.get("cards") or []:
        rows.extend(replay_card(card, weights, threshold, card.get("matches") or []))
    return rows


def production_ranking(card: dict) -> list:
    """生产环境的既有排序（来自 production_rank 字段）。"""
    return list(card.get("production_rank") or [])


def kendall_tau(rank_a: list, rank_b: list) -> float:
    """Kendall tau（tau-a，不做并列修正）。

    两个序列必须包含相同元素集合；不一致时抛 ValueError 而不是返回 0——
    返回 0 会被误读成「排序差异极大」，而实际上是「数据集本身有问题」。
    """
    if set(rank_a) != set(rank_b):
        only_a = set(rank_a) - set(rank_b)
        only_b = set(rank_b) - set(rank_a)
        raise ValueError("两个排序的候选集合不同：仅 A 有 %s，仅 B 有 %s"
                         % (sorted(only_a)[:5], sorted(only_b)[:5]))
    n = len(rank_a)
    if n < 2:
        return 1.0
    pos_b = {cid: i for i, cid in enumerate(rank_b)}
    concordant = discordant = 0
    for i in range(n):
        for j in range(i + 1, n):
            # rank_a 里 i 排在 j 之前。若在 rank_b 里 i 也排在 j 之前，
            # 则 pos_b[a_i] < pos_b[a_j]，两者顺序一致 → 和谐对。
            # 曾把这里写反过：导致「两个排序完全相同」算出来 tau = -1，
            # 而 identical 仍为 True，单看布尔值发现不了。
            a = pos_b[rank_a[i]] - pos_b[rank_a[j]]
            if a < 0:
                concordant += 1
            elif a > 0:
                discordant += 1
    total = n * (n - 1) // 2
    return (concordant - discordant) / float(total)


def check_consistency(dataset: dict, weights: dict, threshold: float = 0.0) -> dict:
    """逐卡重放并与 production_rank 比 Kendall tau。

    返回 {cards: [{demand_pid, tau, identical, replay_rank, production_rank}],
          min_tau, all_identical, count}
    """
    per_card = []
    for card in dataset.get("cards") or []:
        rows = replay_card(card, weights, threshold, card.get("matches") or [])
        replay_rank = [r["candidate_pid"] for r in rows]
        prod = production_ranking(card)
        tau = kendall_tau(replay_rank, prod) if prod else 1.0
        per_card.append({
            "demand_pid": card["demand_pid"],
            "tau": tau,
            "identical": (replay_rank == prod),
            "replay_rank": replay_rank,
            "production_rank": prod,
        })
    taus = [c["tau"] for c in per_card]
    return {
        "cards": per_card,
        "count": len(per_card),
        "min_tau": min(taus) if taus else 1.0,
        "all_identical": all(c["identical"] for c in per_card) if per_card else True,
    }


def write_parquet(rows: list, path: str) -> int:
    """写 parquet。返回行数。

    用 pyarrow 的 schema 固定列类型，避免空数据时推不出类型。
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = pa.schema([
        ("demand_pid", pa.string()),
        ("candidate_pid", pa.string()),
        ("score", pa.float64()),
        ("rank", pa.int32()),
        ("above_threshold", pa.bool_()),
        ("match_module_version", pa.string()),
        ("weights_fingerprint", pa.string()),
        ("weights_sum", pa.float64()),
    ])
    cols = {name: [r.get(name) for r in rows] for name in OUTPUT_COLUMNS}
    table = pa.table({k: pa.array(v, type=schema.field(k).type)
                      for k, v in cols.items()}, schema=schema)
    pq.write_table(table, path, compression="snappy")
    return table.num_rows


def read_parquet(path: str) -> list:
    """读回 parquet，供测试核对。"""
    import pyarrow.parquet as pq
    table = pq.read_table(path)
    return table.to_pylist()
