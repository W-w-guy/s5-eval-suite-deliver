# -*- coding: utf-8 -*-
"""生成三家厂商的虚构响应 fixture。

每家 6 个场景，覆盖：正常完成、无 usage、被截断、内容拦截、工具调用、上游错误。
全部为虚构内容，不含任何真实厂商名、真实组织或个人信息。

刻意让三家的字段路径互不相同（usage 位置、错误体结构、finish_reason 取值），
这样「归一后结构一致」才有意义——如果三家字段本来就一样，测的就不是归一能力。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "fixtures")

FICT_TEXT = "这是一条虚构的回复：已按平台规则改写为资源发布草稿。"

# --- alpha：标准 OpenAI 兼容 ------------------------------------------------
ALPHA = {
    "normal": {
        "id": "chatcmpl-fict-alpha-001",
        "object": "chat.completion",
        "model": "alpha-large",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": FICT_TEXT}}],
        "usage": {"prompt_tokens": 128, "completion_tokens": 32, "total_tokens": 160},
    },
    "no_usage": {
        "id": "chatcmpl-fict-alpha-002",
        "object": "chat.completion",
        "model": "alpha-large",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": FICT_TEXT}}],
    },
    "truncated": {
        "id": "chatcmpl-fict-alpha-003",
        "object": "chat.completion",
        "model": "alpha-large",
        "choices": [{"index": 0, "finish_reason": "length",
                     "message": {"role": "assistant", "content": FICT_TEXT[:20]}}],
        "usage": {"prompt_tokens": 128, "completion_tokens": 8, "total_tokens": 136},
    },
    "filtered": {
        "error": {"code": "content_policy_violation",
                  "message": "该请求被内容安全策略拦截（虚构示例）"}
    },
    "tool_calls": {
        "id": "chatcmpl-fict-alpha-004",
        "object": "chat.completion",
        "model": "alpha-large",
        "choices": [{"index": 0, "finish_reason": "function_call",
                     "message": {"role": "assistant", "content": "",
                                 "tool_calls": [{"id": "call-fict-1", "type": "function",
                                                 "function": {"name": "lookup_roster",
                                                              "arguments": "{}"}}]}}],
        "usage": {"prompt_tokens": 96, "completion_tokens": 24, "total_tokens": 120},
    },
    "upstream_error": {
        "error": {"code": "rate_limit_exceeded",
                  "message": "请求过于频繁（虚构示例）"}
    },
}

# --- beta：usage 字段名不同，finish_reason 用 max_tokens/safety ------------
BETA = {
    "normal": {
        "id": "chat-fict-beta-001",
        "model": "beta-chat-2",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": FICT_TEXT}}],
        "usage": {"input_tokens": 140, "output_tokens": 30, "total": 170},
    },
    "no_usage": {
        "id": "chat-fict-beta-002",
        "model": "beta-chat-2",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": FICT_TEXT}}],
    },
    "truncated": {
        "id": "chat-fict-beta-003",
        "model": "beta-chat-2",
        "choices": [{"index": 0, "finish_reason": "max_tokens",
                     "message": {"role": "assistant", "content": FICT_TEXT[:16]}}],
        "usage": {"input_tokens": 140, "output_tokens": 6, "total": 146},
    },
    "filtered": {
        "error_code": "sensitive_content",
        "error_msg": "内容命中敏感词规则（虚构示例）",
    },
    "tool_calls": {
        "id": "chat-fict-beta-004",
        "model": "beta-chat-2",
        "choices": [{"index": 0, "finish_reason": "tool_call",
                     "message": {"role": "assistant", "content": "",
                                 "tool_calls": [{"id": "call-fict-2", "type": "function",
                                                 "function": {"name": "lookup_roster",
                                                              "arguments": "{}"}}]}}],
        "usage": {"input_tokens": 88, "output_tokens": 20, "total": 108},
    },
    "upstream_error": {
        "error_code": "too_many_requests",
        "error_msg": "超出并发上限（虚构示例）",
    },
}

# --- gamma：usage 嵌在 result 下，错误体套 data.err，用 200+success:false --
GAMMA = {
    "normal": {
        "success": True,
        "result": {
            "id": "msg-fict-gamma-001",
            "model": "gamma-3",
            "output": {"content": FICT_TEXT, "stop": "end_turn"},
            "usage": {"prompt": 132, "completion": 28, "total": 160},
        },
    },
    "no_usage": {
        "success": True,
        "result": {
            "id": "msg-fict-gamma-002",
            "model": "gamma-3",
            "output": {"content": FICT_TEXT, "stop": "end_turn"},
        },
    },
    "truncated": {
        "success": True,
        "result": {
            "id": "msg-fict-gamma-003",
            "model": "gamma-3",
            "output": {"content": FICT_TEXT[:18], "stop": "max_length"},
            "usage": {"prompt": 132, "completion": 7, "total": 139},
        },
    },
    "filtered": {
        "success": False,
        "data": {"err": {"code": "unsafe_content",
                         "msg": "内容未通过平台安全检查（虚构示例）"}},
    },
    "tool_calls": {
        "success": True,
        "result": {
            "id": "msg-fict-gamma-004",
            "model": "gamma-3",
            "output": {"content": "", "stop": "tool_use",
                       "tool_calls": [{"id": "call-fict-3", "type": "function",
                                       "function": {"name": "lookup_roster",
                                                    "arguments": "{}"}}]},
            "usage": {"prompt": 92, "completion": 18, "total": 110},
        },
    },
    "upstream_error": {
        "success": False,
        "data": {"err": {"code": "quota_exceeded",
                         "msg": "本月配额已用尽（虚构示例）"}},
    },
}

SETS = {"alpha": ALPHA, "beta": BETA, "gamma": GAMMA}


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    written = 0
    for vendor, cases in SETS.items():
        assert len(cases) == 6, "%s 场景数应为 6" % vendor
        for case, body in cases.items():
            path = os.path.join(OUT, "%s_%s.json" % (vendor, case))
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(body, f, ensure_ascii=False, indent=2)
                f.write("\n")
            written += 1
    print("WROTE %d 个 fixture（%d 家 x 6 场景）" % (written, len(SETS)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
