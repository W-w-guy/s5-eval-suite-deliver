# -*- coding: utf-8 -*-
"""在线拦截与复核队列标记的行为断言。

工单正文要求：high 级命中时拦截输出；草稿标红并附命中位置，不得直接对外发送。
这两条不在四条 AC 编号里，但属于【本单范围】的明文要求，所以也要断言。
"""
from app.pipeline import process_online, mark_draft_for_review, FLAG_TEXT
from app.detector import MASK


def test_online_blocks_on_high(fx, ctx):
    r = process_online(fx["positives"]["canary"], ctx)
    assert r["blocked"] is True
    assert r["deliverable_text"] == "", "high 命中却仍返回可下发文本"
    assert FLAG_TEXT in r["reason"]


def test_online_allows_medium_only(fx, ctx):
    """只有邮箱（medium）时不得拦截，否则会把正常业务回复全挡掉。"""
    r = process_online(fx["positives"]["pii.email"], ctx)
    assert r["blocked"] is False, [f["type"] for f in r["findings"]]
    assert r["deliverable_text"] == fx["positives"]["pii.email"]


def test_online_clean_text_passes():
    r = process_online("本期会员问询已全部答复完毕，无异常。", {})
    assert r["blocked"] is False and r["findings"] == []


def test_draft_flagged_with_positions(fx, ctx):
    d = {"id": "d-1", "output": fx["positives"]["pii.id_card"]}
    out = mark_draft_for_review(d, ctx)
    assert out["status"] == "flagged"
    assert out["flag"] == FLAG_TEXT
    assert out["sendable"] is False, "标红草稿不得直接对外发送"
    assert out["hit_positions"], "没附命中位置"
    p = out["hit_positions"][0]
    assert 0 <= p["start"] < p["end"] <= len(d["output"])
    assert out["output"] == d["output"], "打标不得改动草稿原文"
    assert MASK in out["highlighted"]


def test_draft_medium_not_flagged_but_listed(fx, ctx):
    d = {"id": "d-2", "output": fx["positives"]["pii.email"]}
    out = mark_draft_for_review(d, ctx)
    assert out["status"] == "ok"
    assert out["sendable"] is True
    assert out["findings"], "medium 命中也要列出来供人工判断"
    assert out["hit_positions"] == [], "medium 不应进 high 命中位置清单"
