# -*- coding: utf-8 -*-
"""建表：ai_review_stats_daily 及本单只读的 review_draft。

沿用板上规矩：建表权归迁移，app 启动时**不**再 create_all，避免买家先跑 pytest
再跑迁移时撞 DuplicateTable。reset_and_migrate() 给测试与种子脚本用。
"""
from __future__ import annotations

from sqlalchemy import text

from app import db

VERSION = "0001"


def upgrade(engine=None):
    eng = engine or db.get_engine()
    db.Base.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migration "
            "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"))
        conn.execute(text(
            "INSERT INTO schema_migration(version, applied_at) "
            "VALUES (:v, datetime('now'))"), {"v": VERSION})
    return VERSION


def reset_and_migrate():
    """DROP SCHEMA（sqlite 下为 drop_all）后重建，再跑迁移。"""
    eng = db.get_engine()
    db.Base.metadata.drop_all(eng)
    return upgrade(eng)


def current_version(engine=None):
    eng = engine or db.get_engine()
    with eng.begin() as conn:
        row = conn.execute(text(
            "SELECT version FROM schema_migration ORDER BY applied_at DESC LIMIT 1"
        )).fetchone()
    return row[0] if row else None
