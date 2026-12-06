# -*- coding: utf-8 -*-
"""Alembic 迁移脚本（在线版：迁移表结构与 VERSION 0001 一致）。

注意：alembic.ini 必须是纯 ASCII —— Alembic 用系统 locale 读它，
zh-CN Windows 是 GBK，写中文注释会在跑任何迁移之前就 UnicodeDecodeError。
"""
from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_review_stats_daily",
        op.column("id", __import__("sqlalchemy").Integer, primary_key=True,
                  autoincrement=True),
        op.column("stat_date", __import__("sqlalchemy").String(10), nullable=False),
        op.column("feature_code", __import__("sqlalchemy").String(48), nullable=False),
        op.column("review_level", __import__("sqlalchemy").String(8), nullable=False),
        op.column("model", __import__("sqlalchemy").String(48), nullable=False),
        op.column("schema_version", __import__("sqlalchemy").String(24), nullable=False),
        op.column("n_effective", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_rejected", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_withdrawn", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_expired", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_pending", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_total", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_adopt_marked", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_l0_total", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("t_identical", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("t_minor", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("t_medium", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("t_major", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("n_with_ratio", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("edit_ratio_bp_mean", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("edit_ratio_bp_p50", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("edit_ratio_bp_p90", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("avg_review_minutes", __import__("sqlalchemy").Integer, nullable=False,
                  server_default="0"),
        op.column("org_id", __import__("sqlalchemy").String(36), nullable=False,
                  server_default=""),
        op.column("created_at", __import__("sqlalchemy").String(40), nullable=False,
                  server_default=""),
        op.column("updated_at", __import__("sqlalchemy").String(40), nullable=False,
                  server_default=""),
    )
    op.create_index("ix_stats_date_feature", "ai_review_stats_daily",
                    ["stat_date", "feature_code"])


def downgrade():
    op.drop_index("ix_stats_date_feature", table_name="ai_review_stats_daily")
    op.drop_table("ai_review_stats_daily")
