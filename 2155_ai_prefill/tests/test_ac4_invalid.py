# -*- coding: utf-8 -*-
"""AC4：10 条无效输入全部返回 type=null 且带 reject_reason。"""
from __future__ import annotations

import re

from pkg import baseline, eval_helpers, prefill


def test_all_ten_invalid_returned_null_with_reason(replay_rows):
    s = eval_helpers.summarize(replay_rows)
    assert s["invalid"] == 10, "评测集里无效输入应为 10 条，实际 %d" % s["invalid"]
    assert s["invalid_ok"] == 10, (
        "只有 %d/10 条无效输入同时满足 type=null 且 reject_reason 非空" % s["invalid_ok"])


def test_reject_reason_is_short_and_specific(replay_rows):
    rows = [r for r in replay_rows if r["expect_type"] == "null"]
    for r in rows:
        reason = r["reject_reason"].strip()
        assert reason, "%s 缺 reject_reason" % r["id"]
        assert len(reason) <= 120, "%s 的 reject_reason 超过 120 字" % r["id"]


def test_all_ten_come_from_invalid_bucket(records):
    """10 条无效输入必须真的在 invalid 桶里，不能靠把有效样例算成无效来凑数。"""
    invalid_ids = [r["id"] for r in records if r["bucket"] == "invalid"]
    assert len(invalid_ids) == 10
    assert all(r["expect"]["type"] is None for r in records if r["bucket"] == "invalid")


def test_null_branch_drops_when_detector_disabled(monkeypatch, dictionary, records):
    """反证：把无效输入检测关掉，10/10 必须掉下来。

    没有这条，AC4 的「10/10」可能只是「碰巧都被判成 null」——
    比如分类器对什么都没把握时全返 null 也能凑满 10 条。
    """
    monkeypatch.setattr(baseline, "_INVALID", [])
    rows = eval_helpers.compute_rows("baseline", dictionary, records)
    s = eval_helpers.summarize(rows)
    assert s["invalid_ok"] < 10, (
        "关掉无效输入检测后仍有 %d/10 返回 null+reason，说明这条断言没咬住"
        % s["invalid_ok"])


def test_degraded_result_is_marked_and_never_pretends_success():
    """降级结果必须显式标记，不能伪装成模型正常输出。"""
    d = prefill.degraded("某句输入")
    assert d.get("degraded") is True
    assert d["title"] == "某句输入"[:30]
    assert d["type"] is None
