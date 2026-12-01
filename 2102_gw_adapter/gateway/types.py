# -*- coding: utf-8 -*-
"""统一数据结构：所有厂商的响应都归一到这里。

归一的目的是让上层（网关路由、AI 复核队列）不需要知道背后是哪家厂商。
字段一旦定下来就不随厂商变，这也是 AC1「3 套 fixture 归一后结构一致」的基础。

设计约束：
  - 只放归一后的字段，不放厂商原始字段（原始体留在 raw 里供排查）；
  - usage.estimated 是显式布尔，不允许用 0 或缺省来表示「没拿到」；
  - finish_reason 只能是五个值之一，未知值一律归 error，不静默放过。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Literal

# 五个归一后的结束原因。工单原文点名这五个值。
FinishReason = Literal["stop", "length", "content_filter", "tool_calls", "error"]
FINISH_REASONS = ("stop", "length", "content_filter", "tool_calls", "error")

# 统一错误码。厂商各自有各自的字符串，这里只留这几种。
ERROR_CODES = (
    "CONTENT_FILTERED",     # 厂商的内容安全拦截
    "RATE_LIMITED",         # 限流
    "AUTH_FAILED",          # 鉴权失败
    "TIMEOUT",              # 超时
    "BAD_REQUEST",          # 请求本身不合法
    "UPSTREAM_ERROR",       # 厂商 5xx
    "MALFORMED_RESPONSE",   # 返回体不符合预期
)


@dataclass
class Usage:
    """token 用量。estimated=True 表示是本地估算而非厂商返回。"""
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated: bool = False


@dataclass
class GwMessage:
    role: str
    content: str


@dataclass
class GwRequest:
    """发往厂商前的统一请求。"""
    messages: list[GwMessage]
    model: str
    temperature: float = 0.0
    max_tokens: int | None = None
    # 上层希望拿到 JSON；是否真支持由厂商 quirks 决定，adapter 负责降级
    response_format: str | None = None      # "json_schema" | "json_object" | None
    json_schema: dict | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class GwResponse:
    """归一后的非流式响应。"""
    text: str
    finish_reason: FinishReason
    usage: Usage
    model: str
    vendor: str
    vendor_finish_reason: str          # 厂商原始值，便于排查
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("raw", None)             # raw 不进结构比对
        return d


@dataclass
class GwChunk:
    """归一后的流式分片。"""
    delta: str
    finish_reason: FinishReason | None
    index: int


class GwError(Exception):
    """统一错误。厂商差异在 adapter 里被抹平，抛到上层只有这一种异常。"""

    def __init__(self, code: str, message: str, vendor: str = "",
                 vendor_code: str = "", status: int | None = None, raw: Any = None):
        assert code in ERROR_CODES, "错误码必须是 %s 之一，收到 %r" % (ERROR_CODES, code)
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.vendor = vendor
        self.vendor_code = vendor_code
        self.status = status
        self.raw = raw

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message,
                "vendor": self.vendor, "vendor_code": self.vendor_code}
