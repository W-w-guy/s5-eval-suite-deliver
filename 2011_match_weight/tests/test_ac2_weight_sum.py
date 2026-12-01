# -*- coding: utf-8 -*-
"""AC2：权重之和不等于 1 时激活返回 422（测试）。

要点：
  1. 边界必须用**会产生差异**的输入：和=0.999/1.001 在容差内应通过，
     和=0.99/1.01 应拒绝。只测「和=0.5 被拒」是不够的——那测不出容差边界。
  2. 激活失败的版本必须仍留在 draft（不能被写成 active）。
  3. 非主管激活返回 403，与权重问题（422）分开测。
"""
from __future__ import annotations

import pytest

from app import db, engine
from app.db import WeightVersion
from tests.conftest import EMP, activate, make_version


def _with(**over):
    w = dict(engine.DEFAULT_WEIGHTS)
    w.update(over)
    return w


def _sum(w):
    return sum(w.values())


def test_weights_sum_far_from_one_returns_422(client, sup):
    bad = _with(complement=0.5)          # 和 = 1.15
    assert abs(_sum(bad) - 1.0) > 0.001
    r = client.post("/api/match/weight-versions", headers=sup,
                    json={"code": "wbad", "weights": bad})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "WEIGHTS_SUM_NOT_ONE"


def test_weights_sum_below_tolerance_boundary(client, sup):
    """和 = 0.99 超出容差，必须拒绝；和 = 0.999 在容差内，必须通过。

    这两个用例是专门用来区分「有没有真的实现容差」的：
    如果实现写成严格 == 1，那 0.999 会被误拒。
    """
    w999 = _with(complement=0.349)        # 0.349+0.2+0.2+0.1+0.1+0.05 = 0.999
    assert abs(_sum(w999) - 1.0) <= 0.001 + 1e-9
    r_ok = client.post("/api/match/weight-versions", headers=sup,
                       json={"code": "w999", "weights": w999})
    assert r_ok.status_code == 200, r_ok.text
    assert activate(client, sup, r_ok.json()["data"]["id"]).status_code == 200

    w99 = _with(complement=0.34)          # 0.34+0.65 = 0.99
    assert abs(_sum(w99) - 1.0) > 0.001
    r_bad = client.post("/api/match/weight-versions", headers=sup,
                        json={"code": "w99", "weights": w99})
    assert r_bad.status_code == 422, r_bad.text


def test_weights_sum_above_tolerance_boundary(client, sup):
    """和 = 1.001 应通过，1.01 应拒绝。"""
    w1001 = _with(complement=0.351)       # 0.351+0.65 = 1.001
    assert abs(_sum(w1001) - 1.0) <= 0.001 + 1e-9
    r_ok = client.post("/api/match/weight-versions", headers=sup,
                       json={"code": "w1001", "weights": w1001})
    assert r_ok.status_code == 200, r_ok.text

    w101 = _with(complement=0.36)         # 0.36+0.65 = 1.01
    r_bad = client.post("/api/match/weight-versions", headers=sup,
                        json={"code": "w101", "weights": w101})
    assert r_bad.status_code == 422, r_bad.text


def test_failed_activate_leaves_version_in_draft(client, sup):
    """激活失败后版本必须仍是 draft，不能半途改成 active。"""
    v = make_version(client, sup, "w1")
    s = db.get_session()
    try:
        row = s.get(WeightVersion, v["id"])
        row.weights = '{"complement": 0.5, "industry": 0.2, "semantic": 0.2, ' \
                      '"market": 0.1, "activity": 0.1, "history": 0.05}'
        s.commit()
    finally:
        s.close()

    r = activate(client, sup, v["id"])
    assert r.status_code == 422, r.text
    s = db.get_session()
    try:
        row = s.get(WeightVersion, v["id"])
        assert row.status == "draft", "激活失败却把状态改成了 %r" % row.status
        assert row.activated_at is None
    finally:
        s.close()


def test_negative_weight_rejected(client, sup):
    w = _with(complement=0.40, history=-0.05)
    r = client.post("/api/match/weight-versions", headers=sup,
                    json={"code": "wneg", "weights": w})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "WEIGHTS_INVALID"


def test_missing_factor_rejected(client, sup):
    w = dict(engine.DEFAULT_WEIGHTS)
    del w["history"]
    r = client.post("/api/match/weight-versions", headers=sup,
                    json={"code": "wmiss", "weights": w})
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "WEIGHTS_INVALID"


def test_non_supervisor_activate_returns_403(client, sup, emp):
    """非主管激活是 403，不是 422——两者必须能分辨。"""
    v = make_version(client, emp, "w1")
    r = activate(client, emp, v["id"])
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "FORBIDDEN"


def test_validate_weights_directly():
    """绕过 HTTP 直接测校验函数，把容差口径钉死。"""
    engine.validate_weights(dict(engine.DEFAULT_WEIGHTS))          # 和为 1
    with pytest.raises(engine.EngineError) as ei:
        engine.validate_weights(_with(complement=0.34))            # 0.99
    assert ei.value.code == "WEIGHTS_SUM_NOT_ONE"
    assert ei.value.http == 422
    assert ei.value.detail["tolerance"] == 0.001
