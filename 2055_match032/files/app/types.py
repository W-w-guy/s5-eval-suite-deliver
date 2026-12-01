# -*- coding: utf-8 -*-
"""列类型：PostgreSQL 上落成原生 uuid / timestamptz，SQLite 上退化为文本。

订单【统一技术约定】要求业务表 id 为 UUID、时间列为 timestamptz。
本模块用方言变体（with_variant）实现双轨：
  - PostgreSQL: id -> UUID，时间 -> TIMESTAMP WITH TIME ZONE
  - SQLite    : id -> CHAR(36)，时间 -> DATETIME（仅用于离线自检）

业务代码仍按 ISO-8601 字符串收发时间，TypeDecorator 负责双向转换，
因此迁移到原生列类型不需要改任何 service / api / engine 代码。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import String, TypeDecorator
from sqlalchemy import DateTime as SADateTime
from sqlalchemy.dialects.postgresql import TIMESTAMP as PG_TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

_ID = String(36).with_variant(PG_UUID(as_uuid=False), "postgresql")
_TS = SADateTime(timezone=True).with_variant(PG_TIMESTAMP(timezone=True), "postgresql")


class UUIDStr(TypeDecorator):
    """存储为原生 uuid（PG）/ CHAR(36)（SQLite），对外是 str。"""

    impl = _ID
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return str(value)


class ISODateTime(TypeDecorator):
    """存储为 timestamptz（PG）/ DATETIME（SQLite），对外是 ISO-8601 字符串。"""

    impl = _TS
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
