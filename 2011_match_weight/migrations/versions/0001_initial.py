# -*- coding: utf-8 -*-
"""initial schema

关键约束：同时只能有一个 active 版本的权重。用**部分唯一索引**在数据库层保证：
    CREATE UNIQUE INDEX uq_weight_version_one_active
        ON match_weight_version (status) WHERE status = 'active'

为什么不用应用层检查：两个并发请求各自 SELECT 到「当前没有 active」，
然后各自 UPDATE 成 active，两条都能过——这是经典的检查-执行竞态。
数据库的唯一索引是原子的，第二个必然失败。

Revision ID: 0001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "match_weight_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("weights", sa.Text(), nullable=False),
        sa.Column("penalties", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_by", sa.String(length=36), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_match_weight_version_org_id", "match_weight_version", ["org_id"])
    op.create_index("ix_match_weight_version_code", "match_weight_version", ["code"])
    op.create_index("ix_match_weight_version_status", "match_weight_version", ["status"])
    # 部分唯一索引：无论多少行，status='active' 至多一行
    op.create_index(
        "uq_weight_version_one_active", "match_weight_version", ["status"],
        unique=True, postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "match_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("weight_version_id", sa.Uuid(), nullable=False),
        sa.Column("algo_version", sa.String(length=32), nullable=False),
        sa.Column("input_snapshot", sa.Text(), nullable=False),
        sa.Column("scores", sa.Text(), nullable=False),
        sa.Column("ranking", sa.Text(), nullable=False),
        sa.Column("top_n", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_match_run_org_id", "match_run", ["org_id"])
    op.create_index("ix_match_run_weight_version_id", "match_run", ["weight_version_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("entity", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_org_id", "audit_log", ["org_id"])
    op.create_index("ix_audit_log_entity_id", "audit_log", ["entity_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_entity_id", table_name="audit_log")
    op.drop_index("ix_audit_log_org_id", table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_index("ix_match_run_weight_version_id", table_name="match_run")
    op.drop_index("ix_match_run_org_id", table_name="match_run")
    op.drop_table("match_run")

    op.drop_index("uq_weight_version_one_active", table_name="match_weight_version")
    op.drop_index("ix_match_weight_version_status", table_name="match_weight_version")
    op.drop_index("ix_match_weight_version_code", table_name="match_weight_version")
    op.drop_index("ix_match_weight_version_org_id", table_name="match_weight_version")
    op.drop_table("match_weight_version")
