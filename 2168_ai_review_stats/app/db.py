# -*- coding: utf-8 -*-
"""数据层：SQLAlchemy 2 ORM。业务表统一含 id/org_id/site_id/created_at/created_by/updated_at/deleted_at。"""
from __future__ import annotations

import os

from sqlalchemy import Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class ReviewDraft(Base):
    """AI 复核草稿（来源工单 S5-GW-027）。本单只读它算统计。"""
    __tablename__ = "review_draft"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36))
    feature_code: Mapped[str] = mapped_column(String(48), index=True)
    review_level: Mapped[str] = mapped_column(String(8), index=True)   # L0 / L1 / L2
    model: Mapped[str] = mapped_column(String(48), index=True)
    schema_version: Mapped[str] = mapped_column(String(24), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    #   pending / effective(生效) / rejected(驳回) / withdrawn(撤回) / expired(过期)
    ai_content: Mapped[str] = mapped_column(Text, default="{}")
    final_content: Mapped[str] = mapped_column(Text, default="{}")
    edit_ratio_bp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    adopt_marked: Mapped[int] = mapped_column(Integer, default=0)   # L0 的 adopt 标记
    submitted_at: Mapped[str] = mapped_column(String(40), index=True)
    reviewed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    review_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(String(36), default="system")
    updated_at: Mapped[str] = mapped_column(String(40), default="")
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class StatsDaily(Base):
    """ai_review_stats_daily：日汇总表（AC3/AC4 的数据源）。"""
    __tablename__ = "ai_review_stats_daily"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stat_date: Mapped[str] = mapped_column(String(10), index=True)      # YYYY-MM-DD
    feature_code: Mapped[str] = mapped_column(String(48), index=True)
    review_level: Mapped[str] = mapped_column(String(8), index=True)
    model: Mapped[str] = mapped_column(String(48), index=True)
    schema_version: Mapped[str] = mapped_column(String(24), index=True)
    n_effective: Mapped[int] = mapped_column(Integer, default=0)
    n_rejected: Mapped[int] = mapped_column(Integer, default=0)
    n_withdrawn: Mapped[int] = mapped_column(Integer, default=0)
    n_expired: Mapped[int] = mapped_column(Integer, default=0)
    n_pending: Mapped[int] = mapped_column(Integer, default=0)
    n_total: Mapped[int] = mapped_column(Integer, default=0)
    n_adopt_marked: Mapped[int] = mapped_column(Integer, default=0)     # L0 adopt 标记数
    n_l0_total: Mapped[int] = mapped_column(Integer, default=0)         # L0 总数
    t_identical: Mapped[int] = mapped_column(Integer, default=0)
    t_minor: Mapped[int] = mapped_column(Integer, default=0)
    t_medium: Mapped[int] = mapped_column(Integer, default=0)
    t_major: Mapped[int] = mapped_column(Integer, default=0)
    n_with_ratio: Mapped[int] = mapped_column(Integer, default=0)        # 参与了幅度统计的条数
    edit_ratio_bp_mean: Mapped[int] = mapped_column(Integer, default=0)
    edit_ratio_bp_p50: Mapped[int] = mapped_column(Integer, default=0)
    edit_ratio_bp_p90: Mapped[int] = mapped_column(Integer, default=0)
    avg_review_minutes: Mapped[int] = mapped_column(Integer, default=0)
    org_id: Mapped[str] = mapped_column(String(36), index=True, default="")
    created_at: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[str] = mapped_column(String(40), default="")


_ENGINE = None
_SESSION = None


def get_engine():
    global _ENGINE, _SESSION
    if _ENGINE is None:
        url = os.environ.get("STAT_DATABASE_URL")
        if url:
            _ENGINE = create_engine(url, future=True)
        else:
            _ENGINE = create_engine("sqlite+pysqlite:///:memory:", future=True,
                                    connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
        _SESSION = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    return _ENGINE


def get_session():
    get_engine()
    return _SESSION()


def reset_schema():
    """仅供测试与种子脚本：清空重建。业务代码不得调用。"""
    eng = get_engine()
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)


def ensure_schema():
    """只在缺表时补建，绝不 drop。

    ★ 2026-12-06 加：应用启动路径专用。之前 api.make_app() 调 reset_schema()，
      在文件库上会把买家已灌的数据整个清掉（实测 20/7 → 0/0）。
      统计接口是只读消费者，启动不该有破坏性副作用。
    """
    eng = get_engine()
    Base.metadata.create_all(eng)          # create_all 自带 checkfirst，已存在则跳过
