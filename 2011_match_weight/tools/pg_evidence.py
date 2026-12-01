# -*- coding: utf-8 -*-
"""持久层取证脚本：供 verify.py 解析。每行都能直接抄进交付说明当证据。"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from sqlalchemy import text  # noqa: E402

from app import db  # noqa: E402

TABLES = ("match_weight_version", "match_run", "audit_log")
EXPECTED_COLUMNS = {
    "match_weight_version": {"id": "uuid", "activated_at": "timestamp with time zone",
                             "created_at": "timestamp with time zone"},
    "match_run": {"id": "uuid", "weight_version_id": "uuid",
                  "created_at": "timestamp with time zone"},
    "audit_log": {"at": "timestamp with time zone"},
}


def _cfg():
    from alembic.config import Config
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "migrations"))
    cfg.set_main_option("sqlalchemy.url",
                        db.get_engine().url.render_as_string(hide_password=False))
    return cfg


def main() -> int:
    eng = db.get_engine()
    if eng.dialect.name != "postgresql":
        print("DIALECT=%s（非 PostgreSQL，改用离线档）" % eng.dialect.name)
        return 0
    print("DIALECT=postgresql")
    print("RESET=%s" % db.reset_schema())
    eng = db.get_engine()
    with eng.connect() as conn:
        print("SERVER_VERSION=%s" % conn.execute(text("show server_version")).scalar())
        print("ALEMBIC_VERSION=%s" % conn.execute(
            text("select version_num from alembic_version")).scalar())
        rows = conn.execute(text(
            "select table_name, column_name, data_type from information_schema.columns "
            "where table_schema='public' and table_name in "
            "('match_weight_version','match_run','audit_log')")).fetchall()
        got = {}
        for t, c, dt in rows:
            got.setdefault(t, {})[c] = dt
        ok = total = 0
        for t, cols in EXPECTED_COLUMNS.items():
            for col, want in cols.items():
                total += 1
                have = got.get(t, {}).get(col)
                print("COLUMN %s.%s => %s" % (t, col, have))
                if have == want:
                    ok += 1
        print("NATIVE_OK=%d/%d" % (ok, total))
        ddl = conn.execute(text(
            "select indexdef from pg_indexes "
            "where indexname='uq_weight_version_one_active'")).scalar()
        print("PARTIAL_INDEX_DDL=%s" % (ddl or "MISSING"))
        print("INDEX_IS_UNIQUE=%s" % ("yes" if ddl and "UNIQUE" in ddl.upper() else "no"))
        print("INDEX_IS_PARTIAL=%s" % ("yes" if ddl and "WHERE" in ddl.upper() else "no"))

    from alembic import command
    cfg = _cfg()
    command.downgrade(cfg, "base")
    with eng.connect() as conn:
        left = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(TABLES)}).fetchall()
    print("DOWNGRADE_DROPPED=%d" % (len(TABLES) - len(left)))
    command.upgrade(cfg, "head")
    with eng.connect() as conn:
        back = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(TABLES)}).fetchall()
        ver = conn.execute(text("select version_num from alembic_version")).scalar()
    print("REUPGRADE_OK=%s" % ("yes" if len(back) == len(TABLES) and ver == "0001_initial"
                               else "no"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
