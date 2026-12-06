# -*- coding: utf-8 -*-
"""配置：只从环境变量读取（工单【统一技术约定】：配置与密钥只从环境变量读取）。

除 GW_REVIEW_EXPIRE_DAYS 外，本单没有其它可调项；数据库 URL 也走环境变量，
测试里显式传参覆盖，不读全局状态。
"""
from __future__ import annotations

import os

DEFAULT_EXPIRE_DAYS = 7


def expire_days(environ=None):
    """GW_REVIEW_EXPIRE_DAYS 默认 7。非法值直接抛，不静默回退。"""
    env = os.environ if environ is None else environ
    raw = env.get("GW_REVIEW_EXPIRE_DAYS")
    if raw is None or raw == "":
        return DEFAULT_EXPIRE_DAYS
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise ValueError("GW_REVIEW_EXPIRE_DAYS 必须为整数，实际 %r" % (raw,))
    if v <= 0:
        raise ValueError("GW_REVIEW_EXPIRE_DAYS 必须为正整数，实际 %r" % (raw,))
    return v


def database_url(environ=None):
    env = os.environ if environ is None else environ
    return env.get("GW_REVIEW_DATABASE_URL") or "sqlite+pysqlite:///:memory:"
