# -*- coding: utf-8 -*-
"""AC4：切换生效版本后历史推荐的得分不变（测试）。

这条最容易做成恒真：
  如果新版权重恰好给出相同排序，那「切换后历史不变」测不出任何东西。
  所以本文件刻意构造**排序会变**的新版本，并先断言「新版本跑同样的输入
  确实给出不同结果」，再断言「历史记录的 replay 与记录仍然一致」。

两个断言缺一不可：
  - 只有前者：证明不了历史没被改写（可能没走 replay）
  - 只有后者：可能只是因为新旧版本碰巧等价，测的是空集
"""
from __future__ import annotations

import json

import pytest

from app import db, engine
from tests.conftest import activate, make_version, snapshot


def _scores_of(client, sup, rid):
    rec = client.get("/api/match/runs/%s" % rid, headers=sup).json()["data"]
    return rec["scores"], rec["ranking"]


def test_switch_changes_new_runs_but_not_history(client, sup, weighted_weights):
    # --- 准备：v1（默认权重）+ 一次历史运行 ---
    v1 = make_version(client, sup, "w1")
    assert activate(client, sup, v1["id"]).status_code == 200
    r1 = client.post("/api/match/runs", headers=sup,
                     json={"snapshot": snapshot(5), "top_n": 5})
    assert r1.status_code == 200, r1.text
    rid1 = r1.json()["data"]["id"]
    old_scores, old_rank = _scores_of(client, sup, rid1)
    snapshot_scores = json.dumps(old_scores, sort_keys=True)

    # --- 切换到一个会给出不同结果的版本 ---
    v2 = make_version(client, sup, "w2", weights=weighted_weights)
    assert activate(client, sup, v2["id"]).status_code == 200

    # 先证明新版本确实不同（否则下面的断言是空的）
    r2 = client.post("/api/match/runs", headers=sup,
                     json={"snapshot": snapshot(5), "top_n": 5})
    assert r2.status_code == 200, r2.text
    new_rid = r2.json()["data"]["id"]
    new_scores, new_rank = _scores_of(client, sup, new_rid)
    assert new_rank != old_rank or json.dumps(new_scores, sort_keys=True) != snapshot_scores, (
        "新旧权重给出的结果完全相同，这个用例测不出任何东西——请换一组差异更大的权重")

    # --- 历史记录必须一字未变 ---
    cur_scores, cur_rank = _scores_of(client, sup, rid1)
    assert json.dumps(cur_scores, sort_keys=True) == snapshot_scores, "历史得分被改写"
    assert cur_rank == old_rank, "历史排序被改写"

    # --- 历史记录的 replay 仍必须一致（用当时的版本，不是当前 active）---
    d = client.post("/api/match/runs/%s/replay" % rid1, headers=sup).json()["data"]
    assert d["identical"] is True, d["differences"]
    assert d["weight_version_id"] == v1["id"], (
        "replay 用错了版本：应为 v1，实际 %s" % d["weight_version_id"])
    assert d["weight_version_code"] == "w1"


def test_replay_uses_recorded_version_not_active(client, sup, weighted_weights):
    """直接验证 replay 取的是记录里的版本，不是当前 active。

    做法：跑完历史后把 active 换掉，再 replay；如果实现误读了当前 active，
    得分会等于新版本的结果，与记录不一致。
    """
    v1 = make_version(client, sup, "w1")
    activate(client, sup, v1["id"])
    rid = client.post("/api/match/runs", headers=sup,
                      json={"snapshot": snapshot(5), "top_n": 5}).json()["data"]["id"]

    v2 = make_version(client, sup, "w2", weights=weighted_weights)
    activate(client, sup, v2["id"])

    rep = client.post("/api/match/runs/%s/replay" % rid, headers=sup).json()["data"]
    # 用新权重手算一遍，结果应与 replay 不同（证明 replay 没读新权重）
    w2 = dict(weighted_weights)
    s2, rk2 = engine.run_match(snapshot(5), w2, engine.DEFAULT_PENALTIES, 5)
    assert rep["scores"] != s2 or rep["ranking"] != rk2, (
        "replay 结果与新版权重的结果相同，说明它读了当前 active 而不是记录里的版本")
    assert rep["identical"] is True


def test_multiple_switches_keep_all_history(client, sup):
    """连续切换多次，每条历史记录都仍可复现。"""
    versions = []
    for i in range(3):
        w = None if i == 0 else {
            "complement": 0.05 + i * 0.05, "industry": 0.05,
            "semantic": 0.65 - i * 0.05, "market": 0.10,
            "activity": 0.10, "history": 0.05,
        }
        v = make_version(client, sup, "w%d" % (i + 1), weights=w)
        activate(client, sup, v["id"])
        versions.append(v)
        # 每版跑一次
        client.post("/api/match/runs", headers=sup,
                    json={"snapshot": snapshot(5), "top_n": 5})

    s = db.get_session()
    try:
        runs = s.query(db.MatchRun).all()
    finally:
        s.close()
    assert len(runs) == 3
    for r in runs:
        d = client.post("/api/match/runs/%s/replay" % r.id, headers=sup).json()["data"]
        assert d["identical"] is True, "%s 复现失败：%s" % (r.id, d["differences"])


def test_audit_log_written_on_activate(client, sup):
    """激活必须写审计日志（工单原文要求）。"""
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    s = db.get_session()
    try:
        rows = s.query(db.AuditLog).filter(db.AuditLog.action == "activate").all()
        assert rows, "激活没有写审计日志"
        assert rows[-1].actor_id == "u-sup-1"
        assert rows[-1].actor_role == "ops_supervisor"
        detail = json.loads(rows[-1].detail)
        assert detail.get("code") == "w1"
    finally:
        s.close()
