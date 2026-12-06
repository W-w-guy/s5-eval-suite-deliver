# -*- coding: utf-8 -*-
"""ORM 模型。

工单【统一技术约定】：业务表统一含 id(UUID)、org_id、site_id、created_at、
created_by、updated_at、deleted_at（软删除）。两张表都按此建。

时间口径：一律存 UTC naive（应用层保证），这样 sqlite 与 PostgreSQL 行为一致；
测试注入固定 now，产物可复现。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


class Base(DeclarativeBase):
    pass


class AuditMixin:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False,
                                                 default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class ReviewDraft(Base, AuditMixin):
    __tablename__ = "ai_review_drafts"

    feature_key: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    drafter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(64), nullable=True)
    # 进入当前 pending 状态的时间，过期判定用它（不是 updated_at：
    # edit 会改 updated_at，但不应把过期倒计时往后推）
    pending_since: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class ReviewAction(Base, AuditMixin):
    __tablename__ = "ai_review_actions"

    draft_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    from_state: Mapped[str] = mapped_column(String(24), nullable=False)
    to_state: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=True)
    lock_before: Mapped[int] = mapped_column(Integer, nullable=False)
    lock_after: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint("draft_id", "lock_after", name="uq_action_draft_lock"),)
