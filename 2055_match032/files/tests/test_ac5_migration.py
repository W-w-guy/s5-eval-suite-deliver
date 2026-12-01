# -*- coding: utf-8 -*-
"""迁移双向性：upgrade / downgrade 都必须真的起作用。

退回意见明确要求「upgrade / downgrade 都要有」，所以不能只证明 upgrade 建出了表，
还要证明 downgrade 真的把表删掉、再 upgrade 能重建 —— 否则 downgrade 写成 pass
也能通过所有别的用例。
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app import db

TABLES = ("opportunity", "opportunity_stage_log", "audit_log", "event_outbox")


def _pg():
    return db.get_engine().dialect.name == "postgresql"


pg_only = pytest.mark.skipif(not _pg(), reason="offline sqlite self-check")


def _existing(tables):
    with db.get_engine().connect() as conn:
        rows = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(tables)}).fetchall()
    return sorted(r[0] for r in rows)


@pg_only
def test_downgrade_drops_every_table(client):
    from alembic import command
    from alembic.config import Config
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    cfg.set_main_option("sqlalchemy.url",
                        db.get_engine().url.render_as_string(hide_password=False))

    assert _existing(TABLES) == list(TABLES) or len(_existing(TABLES)) == len(TABLES), \
        "upgrade 之后四张表都应在：%r" % (_existing(TABLES),)

    command.downgrade(cfg, "base")
    left = _existing(TABLES)
    assert left == [], "downgrade 之后不应残留业务表，实际残留 %r" % (left,)

    command.upgrade(cfg, "head")
    again = _existing(TABLES)
    assert len(again) == len(TABLES), "再次 upgrade 后应重建全部表，实际 %r" % (again,)


@pg_only
def test_downgrade_deleted_alembic_version_row(client):
    """降到底后 alembic_version 应为空表（0 行），不是残留上一版。"""
    from alembic import command
    from alembic.config import Config
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    cfg.set_main_option("sqlalchemy.url",
                        db.get_engine().url.render_as_string(hide_password=False))

    command.downgrade(cfg, "base")
    with db.get_engine().connect() as conn:
        n = conn.execute(text(
            "select count(*) from information_schema.tables "
            "where table_schema='public' and table_name='alembic_version'")).scalar()
        if n:
            rows = conn.execute(text("select version_num from alembic_version")).fetchall()
        else:
            rows = []
    assert rows == [], "降到底后 alembic_version 应无记录，实际 %r" % (rows,)

    command.upgrade(cfg, "head")
    with db.get_engine().connect() as conn:
        ver = conn.execute(text("select version_num from alembic_version")).scalar()
    assert ver == "0001_initial"
