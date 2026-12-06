# -*- coding: utf-8 -*-
"""统一数据结构：调用结果、用量、错误。

本单与网关其他工单共用同一套口径（与 2102 适配器层对齐），
便于集成：外层只要认这几个类型，不必知道修复过程中走了几步。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

# 调用日志里的 status 取值。工单点名要求失败时记 schema_invalid。
CALL_STATUS = ("valid", "schema_invalid")

# 统一错误码。本单只涉及两个：
#   SCHEMA_VALIDATION_FAILED —— 两步修复都失败，HTTP 422（工单原文点名）
#   QUOTA_EXCEEDED           —— 额外调用次数用尽（内部信号，不对外）
ERROR_CODES = ("SCHEMA_VALIDATION_FAILED", "QUOTA_EXCEEDED")


@dataclass
class Usage:
    """token 用量。修复调用的量必须一并累加进去（AC3 的落点）。"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated: bool = False

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens
        # 只要有一轮是估算的，合计就是估算的——不能把估算伪装成精确值
        self.estimated = self.estimated or other.estimated


@dataclass
class CallLog:
    """一次完整调用（含修复轮）的日志。审计与配额都靠它。"""
    feature_code: str
    status: str                      # valid / schema_invalid
    model_used: str
    attempts: int                    # 实际调用模型的总次数（1~3）
    usage: Usage
    errors: list = field(default_factory=list)   # 每一步的校验错误
    repaired_at_step: int | None = None          # 第几步修好的（1=首次修复，2=换模型）
    trace: list = field(default_factory=list)    # 每步做了什么，便于排查

    def __post_init__(self):
        assert self.status in CALL_STATUS, "status 必须是 %s 之一" % (CALL_STATUS,)

    def to_dict(self) -> dict:
        return asdict(self)


class GwError(Exception):
    """统一错误。上层只需要认这一个异常。"""

    def __init__(self, code: str, message: str, http_status: int | None = None,
                 detail: Any = None):
        assert code in ERROR_CODES, "错误码必须是 %s 之一" % (ERROR_CODES,)
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.http_status = http_status
        self.detail = detail

    def to_response(self) -> dict:
        """转成 HTTP 响应体。工单要求 422 且 status=schema_invalid。"""
        # ★ 2026-12-06 注入 I06 抓到的真缺陷：原先写 `"errors": self.detail or []`，
        # 而 detail 是个 dict —— 于是响应体的 errors 拿到的是整个 detail 字典，
        # `assert body["errors"]` 恒为真（非空 dict 恒 truthy），
        # 把「错误列表为空」这种情况整个遮掉了。工单要求的是【附错误列表】。
        errs = []
        if isinstance(self.detail, dict):
            errs = self.detail.get("errors") or []
        elif isinstance(self.detail, list):
            errs = self.detail
        return {"status": "schema_invalid", "code": self.code,
                "message": self.message, "errors": errs}
