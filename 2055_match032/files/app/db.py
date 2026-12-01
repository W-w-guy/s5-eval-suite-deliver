# -*- coding: utf-8 -*-
"""数据层：SQLAlchemy 2 ORM。

业务表统一含 id/org_id/site_id/created_at/created_by/updated_at/deleted_at。
id 在 PostgreSQL 上落成原生 uuid，时间列落成 timestamptz（见 app/types.py）。
建表权归 Alembic 迁移；SQLite 内存库仅用于无外部服务的离线自检。
"""
from __future__ import annotations

import os

from sqlalchemy import Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.types import ISODateTime, UUIDStr


class Base(DeclarativeBase):
    pass


class Opportunity(Base):
    __tablename__ = "opportunity"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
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
    held_at: Mapped[str | None] = mapped_column(ISODateTime, nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(ISODateTime)
    created_by: Mapped[str] = mapped_column(String(36))
    updated_at: Mapped[str] = mapped_column(ISODateTime)
    deleted_at: Mapped[str | None] = mapped_column(ISODateTime, nullable=True)


class StageLog(Base):
    __tablename__ = "opportunity_stage_log"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    opportunity_id: Mapped[str] = mapped_column(UUIDStr, index=True)
    org_id: Mapped[str] = mapped_column(String(36))
    site_id: Mapped[str] = mapped_column(String(36))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    from_stage: Mapped[str] = mapped_column(String(32))
    to_stage: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(36))
    actor_role: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[str] = mapped_column(ISODateTime)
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
    at: Mapped[str] = mapped_column(ISODateTime)


class EventOutbox(Base):
    __tablename__ = "event_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[str] = mapped_column(ISODateTime)
    delivered: Mapped[int] = mapped_column(Integer, default=1)


_ENGINE = None
_SESSION = None


def database_url() -> str:
    """按订单约定从环境变量取连接串；未设置时退化为内存 SQLite 供离线自检。"""
    return os.environ.get("DATABASE_URL") or os.environ.get("OPP_DATABASE_URL") or ""


def is_postgres(engine=None) -> bool:
    eng = engine or get_engine()
    return eng.dialect.name == "postgresql"


def get_engine():
    global _ENGINE, _SESSION
    if _ENGINE is None:
        url = database_url()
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


def reset_engine():
    """测试里切换 DATABASE_URL 后调用，丢弃缓存的 engine。"""
    global _ENGINE, _SESSION
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = None
    _SESSION = None


def run_migrations(downgrade_first: bool = False) -> None:
    """用 Alembic 的 Python API 建表（或先降到底再升级）。"""
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_engine().url.render_as_string(
        hide_password=False))
    if downgrade_first:
        command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def reset_schema(engine=None) -> str:
    """重建 schema，返回实际使用的建表方式（供 verify 取证）。

    PostgreSQL: 先 DROP SCHEMA public CASCADE，再走 Alembic upgrade head。
    SQLite    : （离线自检）drop_all + create_all。
    """
    eng = engine or get_engine()
    if eng.dialect.name == "postgresql":
        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        run_migrations()
        return "alembic"
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    return "create_all"
