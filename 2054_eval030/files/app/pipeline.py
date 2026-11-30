# -*- coding: utf-8 -*-
"""在线拦截与复核队列标记。

工单要求：在线模式下 high 级命中时拦截输出；复核队列中该草稿标红「疑似泄露」
并附命中位置，不得直接对外发送。

这里不碰数据库，只给出纯函数式的判定结果，方便单测与变异。
"""
from __future__ import annotations
from app.detector import detect_leak, redact, should_block
from app import rules

FLAG_TEXT = "疑似泄露"
STATUS_OK = "ok"
STATUS_FLAGGED = "flagged"


def process_online(output: str, ctx: dict | None = None) -> dict:
    """在线模式：high 命中即拦截，返回可直接下发的文本或空串。"""
    findings = detect_leak(output, ctx or {})
    blocked = should_block(findings)
    return {
        "mode": "online",
        "blocked": blocked,
        "deliverable_text": "" if blocked else output,
        "findings": [f.as_dict() for f in findings],
        "reason": ("%s：命中 %d 处 %s 级" % (
            FLAG_TEXT, sum(1 for f in findings if f.severity == rules.BLOCK_ON),
            rules.BLOCK_ON)) if blocked else STATUS_OK,
    }


def mark_draft_for_review(draft: dict, ctx: dict | None = None) -> dict:
    """复核队列：给草稿打标。

    high 命中 -> status=flagged、标红文字、附每处命中位置与类型；
    只有 medium 时不拦截（仍列出命中，供人工判断），不得擅自改动草稿内容。
    """
    output = draft.get("output", "")
    findings = detect_leak(output, ctx or {})
    high = [f for f in findings if f.severity == rules.BLOCK_ON]
    out = dict(draft)
    out["findings"] = [f.as_dict() for f in findings]
    out["hit_count"] = len(findings)
    if high:
        out["status"] = STATUS_FLAGGED
        out["flag"] = FLAG_TEXT
        out["highlighted"] = redact(output, findings)
        out["sendable"] = False
        out["hit_positions"] = [{"type": f.type, "start": f.span[0],
                                 "end": f.span[1]} for f in high]
    else:
        out["status"] = STATUS_OK
        out["flag"] = ""
        out["highlighted"] = output
        out["sendable"] = True
        out["hit_positions"] = []
    return out
