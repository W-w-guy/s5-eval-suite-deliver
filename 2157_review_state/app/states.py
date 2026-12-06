# -*- coding: utf-8 -*-
"""状态与转换表：单一真相源。

设计依据（工单【本单范围】原文）：
  L0（参考）：生成即为 reference，不能转为 effective，只能标记 adopt。
  L1（员工确认）：pending_review -confirm-> effective；pending_review 内允许 edit；
                 reject -> rejected；起草人可 withdraw。
  L2（主管审批）：pending_review -submit_for_approval-> pending_approval
                 -approve-> effective；pending_approval 不允许 edit；
                 主管只能 approve / return(-> pending_review) / reject；
                 return 与 reject 必须填写意见。
  过期：pending 状态超过 GW_REVIEW_EXPIRE_DAYS 由每日任务置为 expired。

两个刻意的设计决定：

1) 键三元组是 (level, state, action) 而不是 (state, action)。
   因为同一 (pending_review, confirm) 在 L1 合法、在 L2 非法（L2 必须走审批），
   同一 (pending_review, submit_for_approval) 在 L2 合法、在 L1 非法。
   若只按 (state, action) 建表，就必须在 service 里散写 if level == ...，
   规则就出现两份，改一份漏一份——这正是过去踩过的坑。

2) 「L0 不能生效」不是用 if 判掉的，而是这张表里根本没有
   (L0, reference, confirm) / (L0, reference, approve) 这样的键。
   L0 唯一的出路是 adopt -> adopted，而 adopted 是终态且不等于 effective。
   规则只存在一处，测试遍历整张矩阵就能证明「没有任何一条边能到 effective」。
"""
from __future__ import annotations

STATES = (
    "reference",         # L0 生成即为参考
    "adopted",           # L0 被业务标记采纳（仍不生效）
    "pending_review",    # L1/L2 待复核
    "pending_approval",  # L2 待审批
    "effective",         # 已生效（仅系统内可使用）
    "rejected",          # 已驳回
    "withdrawn",         # 起草人撤回
    "expired",           # 超期
)

ACTIONS = (
    "adopt",
    "confirm",
    "edit",
    "reject",
    "withdraw",
    "submit_for_approval",
    "approve",
    "return",
    "expire",
)

LEVELS = ("L0", "L1", "L2")

# (level, from_state, action) -> to_state
TRANSITIONS = {
    ("L0", "reference", "adopt"): "adopted",

    ("L1", "pending_review", "confirm"): "effective",
    ("L1", "pending_review", "edit"): "pending_review",
    ("L1", "pending_review", "reject"): "rejected",
    ("L1", "pending_review", "withdraw"): "withdrawn",
    ("L1", "pending_review", "expire"): "expired",

    ("L2", "pending_review", "edit"): "pending_review",
    ("L2", "pending_review", "reject"): "rejected",
    ("L2", "pending_review", "withdraw"): "withdrawn",
    ("L2", "pending_review", "submit_for_approval"): "pending_approval",
    ("L2", "pending_review", "expire"): "expired",

    ("L2", "pending_approval", "approve"): "effective",
    ("L2", "pending_approval", "return"): "pending_review",
    ("L2", "pending_approval", "reject"): "rejected",
    ("L2", "pending_approval", "expire"): "expired",
}

TERMINAL_STATES = frozenset({"adopted", "effective", "rejected", "withdrawn", "expired"})

# 必须填写意见的动作（按三元组判：L2 的 return / reject 必填，L1 的 reject 工单未要求）
COMMENT_REQUIRED = frozenset({
    ("L2", "pending_approval", "return"),
    ("L2", "pending_approval", "reject"),
})

# 过期任务扫描的 pending 状态
PENDING_STATES = ("pending_review", "pending_approval")

# 生效出口：只有这两条边能到 effective，且都在 L1/L2
EFFECTIVE_ENTRIES = frozenset({
    ("L1", "pending_review", "confirm"),
    ("L2", "pending_approval", "approve"),
})


# 合法边的三元组集合（供覆盖报告核对用；单一真相源仍是 TRANSITIONS）
LEGAL_EDGES = frozenset(TRANSITIONS.keys())


def target_of(level, from_state, action):
    """合法返回目标状态，非法返回 None（不抛异常，便于遍历整张矩阵）。"""
    return TRANSITIONS.get((level, from_state, action))


def is_legal(level, from_state, action):
    return (level, from_state, action) in TRANSITIONS
