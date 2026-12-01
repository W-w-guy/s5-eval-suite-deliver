# -*- coding: utf-8 -*-
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# 期望的数据库方言：显式给了就用（verify.py 会传），没给就按连接串推断。
# 不能让默认值恒为 sqlite —— 否则买家照 README 直接跑 pytest 连线到 PostgreSQL 时，
# 「声明与实际相符」这条断言会误判成失败。那条断言要抓的是「说了跑 A 库其实跑了 B 库」，
# 不是「没说跑哪个库」。
if not os.environ.get("EXPECT_DB_DIALECT"):
    _url = os.environ.get("DATABASE_URL") or os.environ.get("OPP_DATABASE_URL") or ""
    os.environ["EXPECT_DB_DIALECT"] = (
        "postgresql" if _url.startswith("postgres") else "sqlite")

from app import db, service  # noqa: E402
from app.api import make_app  # noqa: E402

EMP = {"X-Actor-Id": "u-emp-1", "X-Actor-Role": "employee",
       "X-Org-Id": "org-demo", "X-Site-Id": "site-east"}
SUP = {"X-Actor-Id": "u-sup-1", "X-Actor-Role": "supervisor",
       "X-Org-Id": "org-demo", "X-Site-Id": "site-east"}
OTHER = {"X-Actor-Id": "u-emp-9", "X-Actor-Role": "employee",
         "X-Org-Id": "org-demo", "X-Site-Id": "site-west"}


@pytest.fixture(scope="session")
def client():
    app = make_app()
    with TestClient(app) as c:
        yield c


def new_opp(client, headers=None):
    r = client.post("/api/opps", headers=headers or EMP,
                    json={"origin": "staff_intro",
                          "buyer_enterprise_id": "ent-buyer-001",
                          "seller_enterprise_id": "ent-seller-002"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["id"]


def both_willing(client, pid):
    for party in ("buyer", "seller"):
        r = client.post("/api/opps/%s/willingness" % pid, headers=EMP,
                        json={"party": party, "value": True})
        assert r.status_code == 200, r.text


def set_stage(pid, stage, **kw):
    s = db.get_session()
    try:
        row = s.get(db.Opportunity, pid)
        row.stage = stage
        if kw.get("both"):
            row.buyer_willing = 1
            row.seller_willing = 1
        if kw.get("meeting"):
            row.meetings = '[{"at": "2026-11-01T00:00:00+00:00", "note": "demo"}]'
        if kw.get("closing"):
            row.closing = '{"outcome": "closed", "reason": "demo"}'
        if "held_at" in kw:
            row.held_at = kw["held_at"]
        s.commit()
        return row.lock_version
    finally:
        s.close()
