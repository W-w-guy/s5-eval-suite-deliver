# -*- coding: utf-8 -*-
"""AC4：group_by 三种取值均返回正确分组，CSV 列与 JSON 字段一致。"""
import csv
import io

import pytest


def test_group_by_three_values(client):
    for gb, expect in (("feature", {"contract_extract", "opportunity_note", "member_profile"}),
                       ("model", {"m-flash", "m-pro"}),
                       ("schema_version", {"v1", "v2"})):
        r = client.get("/api/review/stats", params={"group_by": gb})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["group_by"] == gb
        vals = {row["group_value"] for row in body["rows"]}
        assert vals == expect, (gb, vals)


def test_group_by_invalid_is_422(client):
    r = client.get("/api/review/stats", params={"group_by": "level"})
    assert r.status_code == 422
    assert r.json()["code"] == "GROUP_BY_INVALID"
    assert set(r.json()["detail"]["allowed"]) == {"feature", "model", "schema_version"}


def test_csv_columns_match_json_fields(client):
    body = client.get("/api/review/stats", params={"group_by": "model"}).json()
    json_keys = set(body["rows"][0])
    csv_text = client.get("/api/review/stats",
                          params={"group_by": "model", "export": "csv"}).text
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == len(body["rows"])
    csv_cols = set(rows[0])
    assert csv_cols == json_keys, (csv_cols ^ json_keys)
    assert csv_cols == set(body["columns"])


def test_csv_values_equal_json_values(client):
    body = client.get("/api/review/stats", params={"group_by": "feature"}).json()
    csv_text = client.get("/api/review/stats",
                          params={"group_by": "feature", "export": "csv"}).text
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    jmap = {r["group_value"]: r for r in body["rows"]}
    for row in rows:
        j = jmap[row["group_value"]]
        for col, val in row.items():
            assert str(j[col]) == val, (row["group_value"], col, val, j[col])


def test_csv_has_header_and_ends_with_newline(client):
    csv_text = client.get("/api/review/stats",
                          params={"group_by": "schema_version", "export": "csv"}).text
    assert csv_text.startswith("group_value,")
    assert csv_text.endswith("\n")
    assert "\r\n" not in csv_text          # 统一 LF，跨平台可比


def test_date_range_filter(client):
    all_rows = client.get("/api/review/stats", params={"group_by": "feature"}).json()["rows"]
    only_1101 = client.get("/api/review/stats",
                           params={"group_by": "feature", "from": "2026-11-01",
                                   "to": "2026-11-01"}).json()["rows"]
    assert sum(r["n_total"] for r in only_1101) == 7
    assert sum(r["n_total"] for r in all_rows) == 20
    assert sum(r["n_total"] for r in only_1101) < sum(r["n_total"] for r in all_rows)


def test_feature_code_filter(client):
    rows = client.get("/api/review/stats",
                      params={"group_by": "model",
                              "feature_code": "member_profile"}).json()["rows"]
    assert sum(r["n_total"] for r in rows) == 8      # 20 条里 member_profile 有 8 条
    assert {r["group_value"] for r in rows} <= {"m-flash", "m-pro"}


def test_invalid_date_and_range(client):
    r = client.get("/api/review/stats", params={"from": "2026/11/01"})
    assert r.status_code == 422 and r.json()["code"] == "DATE_INVALID"
    r2 = client.get("/api/review/stats", params={"from": "2026-11-05", "to": "2026-11-01"})
    assert r2.status_code == 422 and r2.json()["code"] == "DATE_RANGE_INVALID"


def test_empty_range_returns_empty_rows(client):
    r = client.get("/api/review/stats", params={"from": "2027-01-01"})
    assert r.status_code == 200
    assert r.json()["rows"] == []
    assert r.json()["total_groups"] == 0


def test_adoption_bp_zero_when_denominator_zero(client):
    """分组里若全是 pending，分母为 0，采纳率记 0 而不是除零异常。"""
    rows = client.get("/api/review/stats", params={"group_by": "feature"}).json()["rows"]
    for r in rows:
        if r["denominator"] == 0:
            assert r["adoption_bp"] == 0


def test_make_app_does_not_wipe_existing_data(tmp_path, monkeypatch):
    """启动服务不得清空已有数据 —— 2026-12-06 修的真实缺陷回归。

    原实现在 make_app() 里调 db.reset_schema()（drop_all + create_all），
    默认 :memory: 库上看不出来（每进程都是新库），但买家一旦把
    STAT_DATABASE_URL 指向文件库，**启动服务就把已灌的 review_draft
    与已汇总的 ai_review_stats_daily 全清空**。
    实测对照：修前 启动前 ReviewDraft=20/StatsDaily=7 → 启动后 0/0；
              修后 20/7 → 20/7。

    这里用一个真实的文件库复现买家场景（不是 :memory:），
    断言「灌库汇总 → 创建 app → 数据仍在」。
    """
    import importlib
    dbfile = tmp_path / "stat.db"
    monkeypatch.setenv("STAT_DATABASE_URL", "sqlite:///" + str(dbfile).replace("\\", "/"))

    from app import db as dbmod
    from migrations import upgrade
    importlib.reload(dbmod)                    # 让新的 URL 生效

    dbmod.reset_schema()
    upgrade()
    s = dbmod.get_session()
    try:
        s.add(dbmod.ReviewDraft(
            id="wipe-1", org_id="org-1", site_id="site-1", feature_code="feat-x",
            review_level="L1", model="m-1", schema_version="v1", status="effective",
            ai_content='{"a": "x"}', final_content='{"a": "x"}', edit_ratio_bp=0,
            adopt_marked=0, submitted_at="2026-11-05 10:00:00", reviewed_at=None,
            review_minutes=None, created_at="2026-11-05 10:00:00", created_by="system",
            updated_at="2026-11-05 10:00:00", deleted_at=None))
        s.add(dbmod.StatsDaily(
            stat_date="2026-11-05", feature_code="feat-x", review_level="L1",
            model="m-1", schema_version="v1", n_effective=1, n_total=1,
            org_id="org-1", created_at="x", updated_at="x"))
        s.commit()
        before_d = s.query(dbmod.ReviewDraft).count()
        before_s = s.query(dbmod.StatsDaily).count()
    finally:
        s.close()
    assert (before_d, before_s) == (1, 1), "夹具没灌进去，断言无意义"

    from app import api as apimod
    importlib.reload(apimod)
    apimod.make_app()                          # ← 买家的真实启动入口

    s = dbmod.get_session()
    try:
        after_d = s.query(dbmod.ReviewDraft).count()
        after_s = s.query(dbmod.StatsDaily).count()
    finally:
        s.close()
    assert (after_d, after_s) == (1, 1), (
        "启动 app 把数据清空了（明确缺陷）：启动前 %s，启动后 %s"
        % ((before_d, before_s), (after_d, after_s)))
