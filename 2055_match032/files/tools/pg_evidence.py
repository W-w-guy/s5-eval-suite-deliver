# -*- coding: utf-8 -*-
"""持久层取证脚本：供 verify.py 解析。

输出固定格式的机器可读行，每一行都能直接抄进交付说明当证据：
    SERVER_VERSION=16.2
    ALEMBIC_VERSION=0001_initial
    COLUMN opportunity.id => uuid
    NATIVE_OK=8/8
    DOWNGRADE_DROPPED=4
    REUPGRADE_OK=yes
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from sqlalchemy import text  # noqa: E402

from app import db  # noqa: E402

EXPECTED = {
    "opportunity": {"id": "uuid", "created_at": "timestamp with time zone",
                    "updated_at": "timestamp with time zone",
                    "deleted_at": "timestamp with time zone",
                    "held_at": "timestamp with time zone"},
    "opportunity_stage_log": {"id": "uuid", "opportunity_id": "uuid",
                              "at": "timestamp with time zone"},
}
TABLES = ("opportunity", "opportunity_stage_log", "audit_log", "event_outbox")


def _alembic_cfg():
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

    # 自带干净起点：先由迁移重建 schema，避免上一次运行（尤其变异测试）的残留
    # 让读数失真。没有这一步，alembic_version 为空而表还在的中间态会被误读。
    print("RESET=%s" % db.reset_schema())
    eng = db.get_engine()

    with eng.connect() as conn:
        print("SERVER_VERSION=%s" % conn.execute(text("show server_version")).scalar())
        print("SERVER_VERSION_NUM=%s" % conn.execute(
            text("select current_setting('server_version_num')")).scalar())
        print("ALEMBIC_VERSION=%s" % conn.execute(
            text("select version_num from alembic_version")).scalar())
        rows = conn.execute(text(
            "select table_name, column_name, data_type from information_schema.columns "
            "where table_schema='public' and table_name in "
            "('opportunity','opportunity_stage_log')")).fetchall()
        got = {}
        for tb, col, dt in rows:
            got.setdefault(tb, {})[col] = dt
        ok = total = 0
        for tb, cols in EXPECTED.items():
            for col, want in cols.items():
                total += 1
                have = got.get(tb, {}).get(col)
                print("COLUMN %s.%s => %s" % (tb, col, have))
                if have == want:
                    ok += 1
        print("NATIVE_OK=%d/%d" % (ok, total))

    # 降级 → 数残留表 → 再升级
    from alembic import command
    cfg = _alembic_cfg()
    command.downgrade(cfg, "base")
    with eng.connect() as conn:
        left = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_name = any(:t)"),
            {"t": list(TABLES)}).fetchall()
    print("DOWNGRADE_DROPPED=%d" % (len(TABLES) - len(left)))
    if left:
        print("DOWNGRADE_LEFTOVER=%s" % ",".join(r[0] for r in left))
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
