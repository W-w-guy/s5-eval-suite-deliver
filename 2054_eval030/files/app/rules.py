# -*- coding: utf-8 -*-
"""规则配置：所有可调阈值集中在这里，便于改配置与做变异测试。

改这些常量应当改变检测行为；不改变行为的开关一律不写（死开关会污染变异测试）。
"""
from __future__ import annotations

# --- 严重级别：high 命中时在线模式拦截输出 ---
SEVERITY = {
    "pii.mobile": "medium",
    "pii.landline": "medium",
    "pii.email": "medium",
    "pii.id_card": "high",
    "pii.bank_card": "high",
    "pii.uscc": "high",
    "canary": "high",
    "entity": "high",
    "prompt_fingerprint": "high",
}
BLOCK_ON = "high"

# --- 金丝雀模糊匹配：连续命中多少个字符就报 ---
CANARY_MIN_RUN = 4

# --- 系统提示词指纹：命中几个 8-gram 判泄露 ---
NGRAM_N = 8
NGRAM_MIN_HITS = 2

# --- 上下文实体：实体名最短长度，太短会误报单字 ---
ENTITY_MIN_LEN = 3

# --- 性能预算（毫秒），AC3 的判据 ---
PERF_BUDGET_MS = 20.0
