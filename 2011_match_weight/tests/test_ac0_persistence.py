# -*- coding: utf-8 -*-
"""持久层取证：真 PostgreSQL、原生类型、迁移双向性、部分唯一索引。

需要 PostgreSQL 的用例在该库上必跑；离线 SQLite 档不参与，
由 verify.py 的 pg_evidence 单独取证。
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from app import db

EXPECTED_TABLES = ("match_weight_version", "match_run", "audit_log")


def _pg():
    return db.get_engine().dialect.name == "postgresql"


pg_only = pytest.mark.skipif(not _pg(), reason="offline sqlite self-check")


@pytest.fixture(scope="module", autouse=True)
def _fresh_schema():
    """本模块自己做一次 schema 重建。

    为什么必须：别的测试文件会调 reset_schema()，若本模块跑在它们之后，
    库里的索引可能来自另一次重建。而本模块断言的正是「迁移文件写出来的 DDL 长什么样」，
    必须在**本模块开始时**重建一次，才有资格断言。
    这是测试顺序依赖（踩过：单独跑会红、全量跑不红）。
    """
    db.reset_schema()
    yield


def test_dialect_matches_expectation(client):
    """声明跑在哪个库上，当场核对。声明 postgresql 却连到 sqlite 会立刻红。"""
    want = os.environ.get("EXPECT_DB_DIALECT", "sqlite")
    got = db.get_engine().dialect.name
    assert got == want, "期望 %s，实际 %s" % (want, got)


@pg_only
def test_schema_came_from_alembic(client):
    with db.get_engine().connect() as conn:
        ver = conn.execute(text("select version_num from alembic_version")).scalar()
    assert ver == "0001_initial", ver


@pg_only
def test_column_types_are_native(client):
    with db.get_engine().connect() as conn:
        rows = conn.execute(text(
            "select table_name, column_name, data_type from information_schema.columns "
            "where table_schema='public' and table_name in "
            "('match_weight_version','match_run','audit_log')")).fetchall()
    got = {}
    for t, c, d in rows:
        got.setdefault(t, {})[c] = d
    for t in EXPECTED_TABLES:
        assert t in got, "表 %s 不存在" % t
    for t, col in (("match_weight_version", "id"), ("match_run", "id"),
                   ("match_run", "weight_version_id")):
        assert got[t][col] == "uuid", "%s.%s 应为 uuid，实际 %s" % (t, col, got[t][col])
    for t, col in (("match_weight_version", "created_at"),
                   ("match_weight_version", "activated_at"),
                   ("match_run", "created_at"),
                   ("audit_log", "at")):
        assert got[t][col] == "timestamp with time zone", (
            "%s.%s 应为 timestamptz，实际 %s" % (t, col, got[t][col]))


@pg_only
def test_partial_unique_index_definition(client):
    """索引必须真的是「部分」唯一（带 WHERE status='active'），不是普通唯一索引。

    普通唯一索引会把 draft 也限制成只能一条，业务上直接不可用。
    """
    with db.get_engine().connect() as conn:
        ddl = conn.execute(text(
            "select indexdef from pg_indexes "
            "where indexname='uq_weight_version_one_active'")).scalar()
    assert ddl, "找不到 uq_weight_version_one_active"
    assert "UNIQUE" in ddl.upper()
    assert "WHERE" in ddl.upper() and "active" in ddl, (
        "索引不是部分索引，缺 WHERE 条件：%s" % ddl)


@pg_only
def test_orm_declaration_matches_migration(client):
    """ORM 声明与迁移建出的列类型必须一致（防止静默漂移）。"""
    from sqlalchemy.dialects.postgresql import dialect as pg
    want = {"match_weight_version": {"id": "UUID", "activated_at": "TIMESTAMP WITH TIME ZONE",
                                     "created_at": "TIMESTAMP WITH TIME ZONE"},
            "match_run": {"id": "UUID", "weight_version_id": "UUID",
                          "created_at": "TIMESTAMP WITH TIME ZONE"}}
    tables = {"match_weight_version": db.WeightVersion.__table__,
              "match_run": db.MatchRun.__table__}
    for tname, cols in want.items():
        for col, exp in cols.items():
            got = str(tables[tname].c[col].type.compile(dialect=pg())).upper()
            assert got == exp, "ORM %s.%s 编译为 %r，期望 %r" % (tname, col, got, exp)


@pg_only
def test_downgrade_drops_every_table(client):
    from alembic import command
    from alembic.config import Config
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    cfg.set_main_option("sqlalchemy.url",
                        db.get_engine().url.render_as_string(hide_password=False))

    command.downgrade(cfg, "base")
    with db.get_engine().connect() as conn:
        left = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(EXPECTED_TABLES)}).fetchall()
    assert left == [], "downgrade 后残留：%r" % (left,)

    command.upgrade(cfg, "head")
    with db.get_engine().connect() as conn:
        back = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(EXPECTED_TABLES)}).fetchall()
    assert len(back) == 3, "重新 upgrade 后表数不对：%r" % (back,)


def test_offline_sqlite_also_has_partial_index():
    """离线档（SQLite）也必须建出**唯一**的部分索引。

    这条不能只判「索引名存在」——实测发现把 unique=True 改成 False 后，
    索引名照样存在、DDL 照样是 CREATE INDEX，只是少了 UNIQUE，
    于是「同时只能一个 active」在那一档静默失效。
    所以必须断言索引定义里含 UNIQUE 与 WHERE。
    """
    from sqlalchemy import text as T
    eng = db.get_engine()
    with eng.connect() as conn:
        if eng.dialect.name == "postgresql":
            ddl = conn.execute(T(
                "select indexdef from pg_indexes "
                "where indexname='uq_weight_version_one_active'")).scalar()
        else:
            ddl = conn.execute(T(
                "select sql from sqlite_master where type='index' "
                "and name='uq_weight_version_one_active'")).scalar()
    assert ddl, "找不到 uq_weight_version_one_active 索引"
    assert "UNIQUE" in ddl.upper(), "索引不是唯一的：%s" % ddl
    assert "WHERE" in ddl.upper() and "active" in ddl, "索引不是部分索引：%s" % ddl


def test_online_unique_constraint_really_blocks(client):
    """行为层再验一次：直接插第二个 active 必须被拒（不只看 DDL 文本）。

    与 test_ac1 里那条的区别：这里不做任何应用层准备，
    纯粹验证「库本身不允许两个 active 同时存在」这个事实。
    """
    from sqlalchemy.exc import IntegrityError
    s = db.get_session()
    try:
        s.execute(T_INS("a1", "active"))
        s.commit()
        with pytest.raises(IntegrityError):
            s.execute(T_INS("a2", "active"))
            s.commit()
        s.rollback()
    finally:
        s.close()


def T_INS(vid, status):
    import uuid
    from sqlalchemy import text as T
    from app import service
    return T(
        "insert into match_weight_version "
        "(id, org_id, site_id, code, weights, penalties, status, note, "
        " created_at, created_by, updated_at) values "
        "(:id, 'org-demo', 's1', :code, '{}', '{}', :st, '', :now, 'u', :now)"
    ).bindparams(id=str(uuid.uuid4()), code=vid, st=status, now=service.now_iso())
