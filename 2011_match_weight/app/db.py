# -*- coding: utf-8 -*-
"""数据层：SQLAlchemy 2 ORM。

三张表：
  match_weight_version  权重版本（draft / active / retired）
  match_run             每次匹配运行（记录当时的版本、算法版本、输入快照）
  audit_log             审计日志（激活、切换都写）

关键约束「同时只能有一个 active」用**部分唯一索引**实现：
    CREATE UNIQUE INDEX ... ON match_weight_version (status) WHERE status = 'active'
这是数据库层保证，不是应用层 if 检查——并发激活时应用层检查会双双通过。
"""
from __future__ import annotations

import os

from sqlalchemy import Index, Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.coltypes import ISODateTime, UUIDStr


class Base(DeclarativeBase):
    pass


class WeightVersion(Base):
    __tablename__ = "match_weight_version"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36))
    code: Mapped[str] = mapped_column(String(16), index=True)
    weights: Mapped[str] = mapped_column(Text)          # JSON
    penalties: Mapped[str] = mapped_column(Text)        # JSON
    status: Mapped[str] = mapped_column(String(16), index=True)   # draft/active/retired
    activated_at: Mapped[str | None] = mapped_column(ISODateTime, nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(ISODateTime)
    created_by: Mapped[str] = mapped_column(String(36))
    updated_at: Mapped[str] = mapped_column(ISODateTime)
    deleted_at: Mapped[str | None] = mapped_column(ISODateTime, nullable=True)


# 部分唯一索引必须同时声明在 Table 上，否则 SQLite 走 create_all 时不会建它，
# 只有 PostgreSQL 走 Alembic 才有 —— 那会让「同时只能一个 active」在离线档失效。
# 这条是实测发现的：SQLite 下 sqlite_master 里找不到这个索引。
Index("uq_weight_version_one_active", WeightVersion.status, unique=True,
      sqlite_where=text("status = 'active'"),
      postgresql_where=text("status = 'active'"))


class MatchRun(Base):
    __tablename__ = "match_run"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36))
    # 复现所需的三件：用哪个权重版本、哪个算法版本、当时的输入快照
    weight_version_id: Mapped[str] = mapped_column(UUIDStr, index=True)
    algo_version: Mapped[str] = mapped_column(String(32))
    input_snapshot: Mapped[str] = mapped_column(Text)   # JSON：候选 + 上下文
    # 复现要核对的两件：得分与排序
    scores: Mapped[str] = mapped_column(Text)           # JSON: {candidate_id: score}
    ranking: Mapped[str] = mapped_column(Text)          # JSON: [candidate_id, ...]
    top_n: Mapped[int] = mapped_column(Integer, default=10)
    created_at: Mapped[str] = mapped_column(ISODateTime)
    created_by: Mapped[str] = mapped_column(String(36))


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


_ENGINE = None
_SESSION = None


def database_url() -> str:
    """按订单约定从环境变量取连接串；未设置时退化为内存 SQLite 供离线自检。"""
    return os.environ.get("DATABASE_URL") or os.environ.get("MWV_DATABASE_URL") or ""


def get_engine():
    global _ENGINE, _SESSION
    if _ENGINE is None:
        url = database_url()
        if url:
            _ENGINE = create_engine(url, future=True)
        else:
            from sqlalchemy.pool import StaticPool
            _ENGINE = create_engine("sqlite+pysqlite:///:memory:", future=True,
                                    connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
        _SESSION = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    return _ENGINE


def get_session():
    get_engine()
    return _SESSION()


def reset_engine():
    global _ENGINE, _SESSION
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = None
    _SESSION = None


def run_migrations() -> None:
    """用 Alembic 的 Python API 建表。"""
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    cfg.set_main_option("sqlalchemy.url",
                        get_engine().url.render_as_string(hide_password=False))
    command.upgrade(cfg, "head")


def reset_schema(engine=None) -> str:
    """重建 schema，返回实际用的建表方式（供 verify 取证）。"""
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
