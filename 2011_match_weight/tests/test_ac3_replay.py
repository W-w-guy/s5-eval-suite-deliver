# -*- coding: utf-8 -*-
"""AC3：20 个虚构批次 replay 后得分与排序与原记录完全一致（测试）。

「完全一致」必须做到字面量级：得分按定点整数比（避免 0.30000000000000004
这种浮点噪声造成假失败），排序按列表逐元素比。

20 个批次由固定种子生成——但**不是随机数**：用确定性递推，保证任何人
在任何机器上重跑都得到同一批数据。随机数会让「失败无法复现」。
"""
from __future__ import annotations

import json

import pytest

from app import db, engine
from tests.conftest import activate, make_version, sup  # noqa: F401


def _batches(n=20, k=6):
    """生成 20 个确定性批次。用整数递推再除以 10，避免浮点累积误差。"""
    out = []
    for b in range(n):
        cands = []
        for i in range(k):
            seed = (b * 37 + i * 11) % 10
            feats = {}
            for j, f in enumerate(engine.FACTORS):
                feats[f] = ((seed + j * 3 + i * 7) % 10) / 10.0
            cands.append({"candidate_id": "b%02d-c%d" % (b, i + 1),
                          "features": feats,
                          "penalty_inputs": {
                              "exposure_ratio": ((b + i) % 5) / 10.0,
                              "unadopted_ratio": ((b * 2 + i) % 4) / 10.0}})
        out.append({"candidates": cands})
    return out


def _run_all(client, sup, snapshot_sets, version_id=None):
    ids = []
    for snap in snapshot_sets:
        r = client.post("/api/match/runs", headers=sup,
                        json={"snapshot": snap, "top_n": 5,
                              "weight_version_id": version_id})
        assert r.status_code == 200, r.text
        ids.append(r.json()["data"]["id"])
    return ids


def test_twenty_batches_replay_identical(client, sup):
    v = make_version(client, sup, "w1")
    assert activate(client, sup, v["id"]).status_code == 200
    batches = _batches(20)
    run_ids = _run_all(client, sup, batches)
    assert len(run_ids) == 20

    for rid in run_ids:
        r = client.post("/api/match/runs/%s/replay" % rid, headers=sup)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["identical"] is True, "批次 %s 复现不一致：%s" % (rid, d["differences"])
        assert d["differences"] == []


def test_replay_scores_match_recorded_exactly(client, sup):
    """得分要按定点整数逐候选比对，不是「近似相等」。"""
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    batches = _batches(20)
    run_ids = _run_all(client, sup, batches)

    for rid, snap in zip(run_ids, batches):
        rec = client.get("/api/match/runs/%s" % rid, headers=sup).json()["data"]
        rep = client.post("/api/match/runs/%s/replay" % rid, headers=sup).json()["data"]
        assert set(rec["scores"]) == set(rep["scores"])
        for cid, s in rec["scores"].items():
            assert engine.to_fixed(s) == engine.to_fixed(rep["scores"][cid]), (
                "候选 %s 得分差异：记录 %r vs 复现 %r" % (cid, s, rep["scores"][cid]))
        assert rec["ranking"] == rep["ranking"]


def test_replay_detects_tampering(client, sup):
    """反证：把记录里的得分改掉，replay 必须报不一致。

    没有这条，「20/20 一致」可能只是比对函数恒返回 True。
    """
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    rid = _run_all(client, sup, _batches(1))[0]

    s = db.get_session()
    try:
        row = s.get(db.MatchRun, rid)
        rec = json.loads(row.scores)
        first = sorted(rec)[0]
        rec[first] = rec[first] + 0.5          # 故意改坏
        row.scores = json.dumps(rec, sort_keys=True)
        s.commit()
    finally:
        s.close()

    d = client.post("/api/match/runs/%s/replay" % rid, headers=sup).json()["data"]
    assert d["identical"] is False
    assert any("得分不同" in x for x in d["differences"]), d["differences"]


def test_replay_detects_ranking_tampering(client, sup):
    """反证：改排序也必须被发现。"""
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    rid = _run_all(client, sup, _batches(1))[0]

    s = db.get_session()
    try:
        row = s.get(db.MatchRun, rid)
        rk = json.loads(row.ranking)
        rk = list(reversed(rk))
        row.ranking = json.dumps(rk, ensure_ascii=False)
        s.commit()
    finally:
        s.close()

    d = client.post("/api/match/runs/%s/replay" % rid, headers=sup).json()["data"]
    assert d["identical"] is False
    assert any("排序不同" in x for x in d["differences"])


def test_replay_rejects_algo_version_mismatch(client, sup):
    """算法版本不一致时必须报错，而不是静默给出不同的分数。

    这是最容易被忽略的诚实性约束：算法一改，旧记录就复现不了。
    """
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    rid = _run_all(client, sup, _batches(1))[0]

    s = db.get_session()
    try:
        row = s.get(db.MatchRun, rid)
        row.algo_version = "match-algo-v0"
        s.commit()
    finally:
        s.close()

    r = client.post("/api/match/runs/%s/replay" % rid, headers=sup)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "ALGO_VERSION_MISMATCH"


def test_run_records_required_fields(client, sup):
    """match_run 必须记录 weight_version_id、algo_version、输入快照三件。"""
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    rid = _run_all(client, sup, _batches(1))[0]
    s = db.get_session()
    try:
        row = s.get(db.MatchRun, rid)
        assert row.weight_version_id == v["id"]
        assert row.algo_version == engine.ALGO_VERSION
        snap = json.loads(row.input_snapshot)
        assert snap["candidates"], "输入快照没存下来"
        assert row.scores and row.ranking
    finally:
        s.close()


def test_tie_break_is_deterministic():
    """得分完全相同时，排序必须按 candidate_id 升序——否则 replay 会漂。"""
    snap = {"candidates": [
        {"candidate_id": "z", "features": {f: 0.5 for f in engine.FACTORS}},
        {"candidate_id": "a", "features": {f: 0.5 for f in engine.FACTORS}},
        {"candidate_id": "m", "features": {f: 0.5 for f in engine.FACTORS}},
    ]}
    scores, ranking = engine.run_match(snap, engine.DEFAULT_WEIGHTS,
                                       engine.DEFAULT_PENALTIES, top_n=10)
    assert ranking == ["a", "m", "z"], ranking
    assert len({engine.to_fixed(v) for v in scores.values()}) == 1, "三者应同分"


def test_tie_break_direction_is_descending_id():
    """tie-break 必须是 id 升序。改成降序要能被抓到。

    原变异「用两次 sort」是无效变异（第二次 sort 覆盖了第一次），
    换成直接把 key 的符号改掉。
    """
    snap = {"candidates": [
        {"candidate_id": "a", "features": {f: 0.5 for f in engine.FACTORS}},
        {"candidate_id": "z", "features": {f: 0.5 for f in engine.FACTORS}},
    ]}
    _s, ranking = engine.run_match(snap, engine.DEFAULT_WEIGHTS,
                                   engine.DEFAULT_PENALTIES, top_n=10)
    assert ranking == ["a", "z"], "同分时应按 id 升序，实际 %r" % (ranking,)


def test_penalty_cap_is_enforced():
    """惩罚必须有上限：把输入放大到远超 cap，扣分不能超过 cap 之和。"""
    p = engine.DEFAULT_PENALTIES
    cap_total = float(p["exposure"]["cap"]) + float(p["unadopted"]["cap"])
    cand = {"candidate_id": "x",
            "features": {f: 1.0 for f in engine.FACTORS},
            "penalty_inputs": {"exposure_ratio": 100.0, "unadopted_ratio": 100.0}}
    base_score = sum(engine.to_fixed(1.0 * float(engine.DEFAULT_WEIGHTS[f]))
                     for f in engine.FACTORS)
    got = engine.score_candidate(cand, engine.DEFAULT_WEIGHTS, p)
    deducted = (base_score - got) / float(engine.SCORE_SCALE)
    assert abs(deducted - cap_total) < 1e-6, (
        "扣分 %.6f 与 cap 之和 %.6f 不符（说明上限没生效）" % (deducted, cap_total))


def test_penalty_deducts_something():
    """正向对照：有惩罚输入时得分必须低于无惩罚时。"""
    p = engine.DEFAULT_PENALTIES
    feats = {f: 0.8 for f in engine.FACTORS}
    clean = {"candidate_id": "a", "features": feats}
    dirty = {"candidate_id": "a", "features": feats,
             "penalty_inputs": {"exposure_ratio": 0.5, "unadopted_ratio": 0.5}}
    s_clean = engine.score_candidate(clean, engine.DEFAULT_WEIGHTS, p)
    s_dirty = engine.score_candidate(dirty, engine.DEFAULT_WEIGHTS, p)
    assert s_dirty < s_clean, "有惩罚的候选得分没有更低"


def test_penalty_zero_input_no_deduction():
    """惩罚输入为 0 时不应扣分（否则等于无条件打折）。"""
    p = engine.DEFAULT_PENALTIES
    feats = {f: 0.6 for f in engine.FACTORS}
    a = {"candidate_id": "a", "features": feats,
         "penalty_inputs": {"exposure_ratio": 0.0, "unadopted_ratio": 0.0}}
    b = {"candidate_id": "b", "features": feats}
    assert engine.score_candidate(a, engine.DEFAULT_WEIGHTS, p) == \
           engine.score_candidate(b, engine.DEFAULT_WEIGHTS, p)
