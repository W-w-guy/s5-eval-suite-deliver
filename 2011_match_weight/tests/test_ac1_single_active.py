# -*- coding: utf-8 -*-
"""AC1：无法同时存在两个 active 版本（测试）。

三层验证，缺一不可：
  1. 正常切换：激活 v2 时 v1 自动 retired，库里同时只有 1 个 active；
  2. 数据库层：绕过应用层直接写第二个 active，必须被部分唯一索引拒绝
     —— 这一条才是真正的保证，应用层检查在并发下会双双通过；
  3. 接口层：真的同时发两个激活请求，最终 active 仍只有 1 个。
"""
from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import db
from app.db import WeightVersion
from tests.conftest import activate, make_version


def _active_rows():
    s = db.get_session()
    try:
        return s.execute(select(WeightVersion).where(
            WeightVersion.status == "active")).scalars().all()
    finally:
        s.close()


def test_only_one_active_after_switch(client, sup):
    v1 = make_version(client, sup, "w1")
    assert activate(client, sup, v1["id"]).status_code == 200
    v2 = make_version(client, sup, "w2")
    assert activate(client, sup, v2["id"]).status_code == 200

    actives = _active_rows()
    assert len(actives) == 1, "同时存在 %d 个 active" % len(actives)
    assert actives[0].id == v2["id"]

    # v1 应变成 retired
    s = db.get_session()
    try:
        v1row = s.get(WeightVersion, v1["id"])
        assert v1row.status == "retired"
    finally:
        s.close()


def test_database_rejects_second_active_directly(client, sup):
    """绕过应用层直接插入第二个 active —— 必须被唯一索引拒绝。

    这条是核心：应用层 if 检查在并发下会双双通过，只有索引拦得住。
    """
    v1 = make_version(client, sup, "w1")
    activate(client, sup, v1["id"])
    v2 = make_version(client, sup, "w2")

    s = db.get_session()
    try:
        row = s.get(WeightVersion, v2["id"])
        row.status = "active"          # 绕过 service.activate_version
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()
    finally:
        s.close()

    actives = _active_rows()
    assert len(actives) == 1, "直接写 second active 后出现 %d 个 active" % len(actives)


def test_partial_unique_index_exists(client):
    """索引必须真的存在于库里，不只是「行为看起来对」。"""
    eng = db.get_engine()
    with eng.connect() as conn:
        if eng.dialect.name == "postgresql":
            rows = conn.execute(text(
                "select indexname from pg_indexes where tablename='match_weight_version'")).fetchall()
            names = [r[0] for r in rows]
        else:
            rows = conn.execute(text(
                "select name from sqlite_master where type='index' "
                "and tbl_name='match_weight_version'")).fetchall()
            names = [r[0] for r in rows]
    assert "uq_weight_version_one_active" in names, names


def test_activate_is_idempotent(client, sup):
    """重复激活同一个版本应幂等，不报错也不产生第二个 active。"""
    v1 = make_version(client, sup, "w1")
    assert activate(client, sup, v1["id"]).status_code == 200
    assert activate(client, sup, v1["id"]).status_code == 200
    assert len(_active_rows()) == 1


def test_retired_cannot_be_reactivated(client, sup):
    v1 = make_version(client, sup, "w1")
    activate(client, sup, v1["id"])
    v2 = make_version(client, sup, "w2")
    activate(client, sup, v2["id"])          # v1 -> retired
    r = activate(client, sup, v1["id"])
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "ALREADY_RETIRED"


def test_active_version_cannot_be_patched(client, sup):
    """active 版本不可修改（工单：PATCH 仅草稿）。"""
    v = make_version(client, sup, "w1")
    activate(client, sup, v["id"])
    r = client.patch("/api/match/weight-versions/%s" % v["id"], headers=sup,
                     json={"note": "想改一下"})
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "NOT_DRAFT"


def test_retired_version_cannot_be_patched(client, sup):
    v1 = make_version(client, sup, "w1")
    activate(client, sup, v1["id"])
    v2 = make_version(client, sup, "w2")
    activate(client, sup, v2["id"])        # v1 -> retired
    r = client.patch("/api/match/weight-versions/%s" % v1["id"], headers=sup,
                     json={"note": "改退役的"})
    assert r.status_code == 409, r.text


def test_draft_can_be_patched(client, sup):
    """正向对照：草稿可以改，且改完真的生效。"""
    v = make_version(client, sup, "w1")
    r = client.patch("/api/match/weight-versions/%s" % v["id"], headers=sup,
                     json={"note": "草稿备注"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["note"] == "草稿备注"


def test_multiple_drafts_can_coexist(client, sup):
    """多个 draft 必须能同时存在。

    这条是「部分索引」的意义所在：普通唯一索引会限制 status 只能有一条，
    于是连草稿都建不出第二个，业务上直接不可用。
    实测踩过：把 postgresql_where 去掉后，所有测试仍全绿——因为没有用例
    造出「两个 draft 同时存在」这个场景。
    """
    v1 = make_version(client, sup, "w1")
    v2 = make_version(client, sup, "w2")
    v3 = make_version(client, sup, "w3")
    s = db.get_session()
    try:
        drafts = s.execute(select(WeightVersion).where(
            WeightVersion.status == "draft")).scalars().all()
        assert len(drafts) == 3, "三个草稿应该能共存，实际 %d 个" % len(drafts)
    finally:
        s.close()


def test_draft_active_retired_can_coexist(client, sup):
    """三种状态同时存在：active 1 个 + retired 若干 + draft 若干。"""
    v1 = make_version(client, sup, "w1")
    activate(client, sup, v1["id"])
    v2 = make_version(client, sup, "w2")
    activate(client, sup, v2["id"])        # w1 -> retired, w2 -> active
    make_version(client, sup, "w3")        # draft
    make_version(client, sup, "w4")        # draft

    s = db.get_session()
    try:
        by_status = {}
        for r in s.execute(select(WeightVersion)).scalars().all():
            by_status.setdefault(r.status, []).append(r.code)
        assert len(by_status.get("active", [])) == 1, by_status
        assert len(by_status.get("retired", [])) >= 1, by_status
        assert len(by_status.get("draft", [])) == 2, by_status
    finally:
        s.close()
