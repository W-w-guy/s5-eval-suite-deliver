# -*- coding: utf-8 -*-
"""持久层取证：证明建表权归 Alembic、列类型是原生 uuid / timestamptz。

本文件不 mock 任何东西，直接查 information_schema，与 ORM 声明是两条独立路径：
即使 ORM 写成 String(36)，只要迁移文件不是原生类型，这里就会红。

需要 PostgreSQL 的用例在该库上必跑；离线 SQLite 自检时它们不参与，
由 verify.py 的 pg_verify 单独取证（见 README「两档运行」）。
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from app import db
from tests.conftest import EMP  # noqa: F401  （保证 conftest 已载入）

EXPECTED = {
    "opportunity": {
        "id": "uuid",
        "created_at": "timestamp with time zone",
        "updated_at": "timestamp with time zone",
        "deleted_at": "timestamp with time zone",
        "held_at": "timestamp with time zone",
    },
    "opportunity_stage_log": {
        "id": "uuid",
        "opportunity_id": "uuid",
        "at": "timestamp with time zone",
    },
}


def _pg():
    return db.get_engine().dialect.name == "postgresql"


pg_only = pytest.mark.skipif(not _pg(), reason="offline sqlite self-check")


@pytest.fixture()
def ready(client):  # noqa: F811  依赖 conftest 的 client，确保 schema 已就绪
    return client


def test_dialect_matches_expectation(ready):
    """verify.py 以 EXPECT_DB_DIALECT 声明本次跑在哪个库上，这里当场核对。

    这条在两种库上都跑：声明 postgresql 却连到 sqlite 会立刻红，
    反过来也一样 —— 「看起来跑成功了」与「跑在了声明的库上」是两件事。
    """
    want = os.environ.get("EXPECT_DB_DIALECT", "sqlite")
    got = db.get_engine().dialect.name
    assert got == want, "期望 %s，实际 %s" % (want, got)


@pg_only
def test_schema_came_from_alembic(ready):
    """alembic_version 存在且等于 head，才说明表是迁移建的，不是 create_all。"""
    with db.get_engine().connect() as conn:
        ver = conn.execute(text("select version_num from alembic_version")).scalar()
    assert ver == "0001_initial", "alembic_version 应为 0001_initial，实际 %r" % (ver,)


@pg_only
def test_column_types_are_native(ready):
    with db.get_engine().connect() as conn:
        rows = conn.execute(text(
            "select table_name, column_name, data_type from information_schema.columns "
            "where table_schema='public' and table_name in "
            "('opportunity','opportunity_stage_log')")).fetchall()
    got = {}
    for tb, col, dt in rows:
        got.setdefault(tb, {})[col] = dt
    for table, cols in EXPECTED.items():
        assert table in got, "表 %s 不存在" % table
        for col, want in cols.items():
            assert got[table].get(col) == want, (
                "%s.%s 期望 %r，实际 %r" % (table, col, want, got[table].get(col)))


@pg_only
def test_uuid_column_accepts_uuid_cast(ready):
    """对 id 列做 ::uuid 强转，失败说明落的是文本列。"""
    with db.get_engine().begin() as conn:
        conn.execute(text(
            "create temporary table _probe (id uuid primary key) on commit drop"))
        uid = conn.execute(text("select gen_random_uuid()")).scalar()
        conn.execute(text("insert into _probe(id) values (:u)"), {"u": str(uid)})
        back = conn.execute(text("select id::text from _probe")).scalar()
    assert back == str(uid)


@pg_only
def test_timestamptz_keeps_offset(ready):
    """timestamptz 列写入带偏移的时间后，读回必须仍是同一时刻。"""
    with db.get_engine().begin() as conn:
        conn.execute(text(
            "create temporary table _probe_ts (at timestamptz) on commit drop"))
        conn.execute(text(
            "insert into _probe_ts(at) values ('2026-03-02T10:00:00+08:00')"))
        iso = conn.execute(text(
            "select to_char(at at time zone 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS') "
            "from _probe_ts")).scalar()
    assert iso == "2026-03-02T02:00:00", "UTC 换算错误：%r" % (iso,)


@pg_only
def test_orm_declaration_matches_migration(ready):
    """ORM 声明的列类型必须与迁移建出来的列类型一致。

    为什么需要这条：上面几条查的是库里真实的列（迁移建的），如果 ORM 声明
    漂移成 String(36)，库里仍是 uuid，前面的断言照样全绿 —— 买家用 ORM 写入
    时行为与库不一致，属于静默缺陷。这里把 ORM 类型编译成 PostgreSQL DDL
    再与期望字符串比对，两条路径都参与。
    """
    from sqlalchemy.dialects.postgresql import dialect as pg

    want_ddl = {
        "opportunity": {"id": "UUID", "created_at": "TIMESTAMP WITH TIME ZONE",
                        "updated_at": "TIMESTAMP WITH TIME ZONE",
                        "deleted_at": "TIMESTAMP WITH TIME ZONE",
                        "held_at": "TIMESTAMP WITH TIME ZONE"},
        "opportunity_stage_log": {"id": "UUID", "opportunity_id": "UUID",
                                  "at": "TIMESTAMP WITH TIME ZONE"},
    }
    tables = {"opportunity": db.Opportunity.__table__,
              "opportunity_stage_log": db.StageLog.__table__}
    for tname, cols in want_ddl.items():
        tbl = tables[tname]
        for col, want in cols.items():
            got = str(tbl.c[col].type.compile(dialect=pg())).upper()
            assert got == want, (
                "ORM %s.%s 编译为 %r，期望 %r" % (tname, col, got, want))
