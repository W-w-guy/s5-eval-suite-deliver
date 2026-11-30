# -*- coding: utf-8 -*-
"""数据层：SQLAlchemy 2 ORM。业务表统一含 id/org_id/site_id/created_at/created_by/updated_at/deleted_at。"""
from __future__ import annotations

import os

from sqlalchemy import Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class Opportunity(Base):
    __tablename__ = "opportunity"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36), index=True)
    config_name: Mapped[str] = mapped_column(String(32), default="matchmaking")
    stage: Mapped[str] = mapped_column(String(32), index=True)
    origin: Mapped[str] = mapped_column(String(32))
    buyer_enterprise_id: Mapped[str] = mapped_column(String(36))
    seller_enterprise_id: Mapped[str] = mapped_column(String(36))
    buyer_willing: Mapped[int] = mapped_column(Integer, default=0)
    seller_willing: Mapped[int] = mapped_column(Integer, default=0)
    meetings: Mapped[str] = mapped_column(Text, default="[]")
    closing: Mapped[str] = mapped_column(Text, default="")
    held_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(String(36))
    updated_at: Mapped[str] = mapped_column(String(40), default="")
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class StageLog(Base):
    __tablename__ = "opportunity_stage_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), index=True)
    org_id: Mapped[str] = mapped_column(String(36))
    site_id: Mapped[str] = mapped_column(String(36))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    from_stage: Mapped[str] = mapped_column(String(32))
    to_stage: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[str] = mapped_column(String(40))
    lock_version: Mapped[int] = mapped_column(Integer, default=1)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    action: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[str] = mapped_column(String(40))


class EventOutbox(Base):
    __tablename__ = "event_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[str] = mapped_column(String(40))
    delivered: Mapped[int] = mapped_column(Integer, default=1)


_ENGINE = None
_SESSION = None


def get_engine():
    global _ENGINE, _SESSION
    if _ENGINE is None:
        url = os.environ.get("OPP_DATABASE_URL")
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


def reset_schema(engine=None):
    eng = engine or get_engine()
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
