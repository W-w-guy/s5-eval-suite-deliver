# -*- coding: utf-8 -*-
"""测试共用夹具。

用 FastAPI TestClient 走真实 HTTP 路径（不是直接调 service），
这样接口层的鉴权、错误码、序列化都被真正测到。

数据库：由 EXPECT_DB_DIALECT 声明跑在哪个库上，测试内当场核对，
声明 postgresql 却连到 sqlite 会立刻红。
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import db, engine  # noqa: E402
from app.api import make_app  # noqa: E402

SUP = {"X-Actor-Id": "u-sup-1", "X-Actor-Role": "ops_supervisor",
       "X-Org-Id": "org-demo", "X-Site-Id": "site-east"}
EMP = {"X-Actor-Id": "u-emp-1", "X-Actor-Role": "employee",
       "X-Org-Id": "org-demo", "X-Site-Id": "site-east"}
OTHER_ORG = {"X-Actor-Id": "u-sup-9", "X-Actor-Role": "ops_supervisor",
             "X-Org-Id": "org-other", "X-Site-Id": "site-west"}


@pytest.fixture(scope="session")
def app():
    """会话级 app：make_app() 内部会重建 schema，只应执行一次。"""
    return make_app()


@pytest.fixture()
def client(app):
    """函数级 client，并在每个用例前清空业务表。

    为什么必须清空：每个用例都用 w1/w2 这类固定 code，
    不清场会撞 CODE_EXISTS，红的是测试而非实现。
    清空而不是重建 schema —— 重建太慢，且会把会话级 app 的 schema 弄乱。
    """
    from fastapi.testclient import TestClient
    _truncate()
    with TestClient(app) as c:
        yield c


def _truncate():
    from sqlalchemy import text
    eng = db.get_engine()
    with eng.begin() as conn:
        for t in ("match_run", "match_weight_version", "audit_log"):
            conn.execute(text("DELETE FROM %s" % t))


@pytest.fixture()
def sup():
    return dict(SUP)


@pytest.fixture()
def emp():
    return dict(EMP)


def make_version(client, headers, code, weights=None, penalties=None, note=""):
    r = client.post("/api/match/weight-versions", headers=headers,
                    json={"code": code, "weights": weights,
                          "penalties": penalties, "note": note})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def activate(client, headers, vid):
    return client.post("/api/match/weight-versions/%s/activate" % vid, headers=headers)


def snapshot(n=3):
    """构造一个确定性的候选快照。数值全部写死，不用随机数。"""
    base = [
        {"complement": 0.90, "industry": 0.80, "semantic": 0.70,
         "market": 0.50, "activity": 0.60, "history": 0.40},
        {"complement": 0.50, "industry": 0.50, "semantic": 0.90,
         "market": 0.90, "activity": 0.30, "history": 0.20},
        {"complement": 0.70, "industry": 0.60, "semantic": 0.40,
         "market": 0.30, "activity": 0.90, "history": 0.80},
        {"complement": 0.40, "industry": 0.90, "semantic": 0.60,
         "market": 0.70, "activity": 0.50, "history": 0.30},
        {"complement": 0.60, "industry": 0.40, "semantic": 0.80,
         "market": 0.60, "activity": 0.70, "history": 0.60},
    ]
    return {"candidates": [{"candidate_id": "c%d" % (i + 1), "features": f}
                           for i, f in enumerate(base[:n])]}


@pytest.fixture()
def weighted_weights():
    """与默认不同的第二套合法权重（把重心移到语义）。"""
    return {"complement": 0.05, "industry": 0.05, "semantic": 0.70,
            "market": 0.05, "activity": 0.10, "history": 0.05}
