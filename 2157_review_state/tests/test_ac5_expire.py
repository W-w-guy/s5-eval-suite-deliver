# -*- coding: utf-8 -*-
"""AC5：超过 7 天的 pending 草稿在过期任务后为 expired，并有一条 expire 动作记录。

边界口径（写死并被下面锁住）：now - pending_since > 7 天才过期，恰好 7 天不过期。
另外专门测一条：草稿被 edit 过（updated_at 被推后）仍应过期——
若实现按 updated_at 判，反复编辑的草稿就永远不会过期，这是很容易写错的一处。
"""
from __future__ import annotations

from datetime import timedelta

import pytest
import sqlalchemy as sa

from conftest import NOW, make_l1, make_l2

DAYS = 7


def _age(engine, draft_id, days, hours=0):
    """把 pending_since 往前推，模拟「已经挂了 N 天」。"""
    ps = NOW - timedelta(days=days, hours=hours)
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE ai_review_drafts SET pending_since = :ps WHERE id = :id"),
                     {"ps": ps, "id": draft_id})
    return ps


def test_over_seven_days_becomes_expired_with_action(machine, engine):
    d = make_l2(machine)
    assert machine.get(d["draft_id"])["state"] == "pending_review"
    _age(engine, d["draft_id"], DAYS + 1)

    out = machine.expire_pending(now=NOW)
    assert len(out) == 1
    assert out[0]["draft_id"] == d["draft_id"]
    assert out[0]["from_state"] == "pending_review"
    assert out[0]["to_state"] == "expired"
    assert out[0]["days"] == DAYS

    assert machine.get(d["draft_id"])["state"] == "expired"
    acts = machine.actions_of(d["draft_id"])
    assert len(acts) == 1, "expire 必须留一条动作记录，且只留一条"
    assert acts[0]["action"] == "expire"
    assert acts[0]["from_state"] == "pending_review"
    assert acts[0]["to_state"] == "expired"
    assert acts[0]["actor_id"] == "system:expire-job"


def test_pending_approval_also_expires(machine, engine):
    """L2 待审批同样在 pending 集合里，不能只扫 pending_review。"""
    d = make_l2(machine)
    machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    _age(engine, d["draft_id"], DAYS + 2)
    out = machine.expire_pending(now=NOW)
    assert [x["from_state"] for x in out] == ["pending_approval"]
    assert machine.get(d["draft_id"])["state"] == "expired"


@pytest.mark.parametrize("days,hours,expect", [
    (0, 0, False),
    (DAYS - 1, 0, False),
    (DAYS, 0, False),          # 恰好 7 天：不过期（边界）
    (DAYS, 1, True),           # 7 天 1 小时：过期
    (DAYS + 30, 0, True),
])
def test_boundary_exactly_seven_days_not_expired(machine, engine, days, hours, expect):
    d = make_l1(machine)
    _age(engine, d["draft_id"], days, hours)
    out = machine.expire_pending(now=NOW)
    assert bool(out) is expect
    assert machine.get(d["draft_id"])["state"] == ("expired" if expect else "pending_review")


def test_edit_does_not_reset_expiry_clock(machine, engine):
    """被编辑过（updated_at 变新）仍要过期——判据是 pending_since 不是 updated_at。"""
    d = make_l1(machine)
    _age(engine, d["draft_id"], DAYS + 3)
    machine.apply(d["draft_id"], "edit", actor_id="emp-1", content="又改了一版", now=NOW)
    row = machine.get(d["draft_id"])
    assert row["state"] == "pending_review"
    out = machine.expire_pending(now=NOW)
    assert len(out) == 1
    assert machine.get(d["draft_id"])["state"] == "expired"


def test_terminal_drafts_are_untouched(machine, engine):
    """已生效/已驳回的草稿不能被过期任务改成 expired。"""
    d1 = make_l1(machine)
    machine.apply(d1["draft_id"], "confirm", actor_id="emp-1", now=NOW)   # -> effective
    d2 = make_l1(machine)
    machine.apply(d2["draft_id"], "reject", actor_id="emp-1", now=NOW)    # -> rejected
    for d in (d1, d2):
        _age(engine, d["draft_id"], DAYS + 10)
    assert machine.expire_pending(now=NOW) == []
    assert machine.get(d1["draft_id"])["state"] == "effective"
    assert machine.get(d2["draft_id"])["state"] == "rejected"


def test_expire_days_from_env(machine, engine, monkeypatch):
    """GW_REVIEW_EXPIRE_DAYS 从环境变量读取（工单约定：配置只从环境变量）。"""
    monkeypatch.setenv("GW_REVIEW_EXPIRE_DAYS", "3")
    d = make_l1(machine)
    _age(engine, d["draft_id"], 4)
    out = machine.expire_pending(now=NOW)
    assert len(out) == 1 and out[0]["days"] == 3
    assert machine.get(d["draft_id"])["state"] == "expired"


def test_expire_is_idempotent(machine, engine):
    """跑两次第二次不得再产生动作（每日任务重复执行很常见）。"""
    d = make_l1(machine)
    _age(engine, d["draft_id"], DAYS + 5)
    assert len(machine.expire_pending(now=NOW)) == 1
    assert machine.expire_pending(now=NOW) == []
    assert len([a for a in machine.actions_of(d["draft_id"]) if a["action"] == "expire"]) == 1


def test_expire_action_record_is_audit_grade(machine, engine):
    """expire 的动作记录必须是「审计可用」的，不只是有几列填了值。

    2026-12-06 注入 I06/I07 抓到的断言缺口：原测试只断言 action/from/to/actor_id，
    于是「comment 留空」与「lock_before 写错」两种缺陷都能全绿通过。
    对买家来说，前者让超期原因不可读，后者让版本链断掉，都是实际不可核对的问题。
    """
    d = make_l2(machine)
    before = machine.get(d["draft_id"])
    lv_before = before["lock_version"]
    _age(engine, d["draft_id"], DAYS + 3)

    out = machine.expire_pending(now=NOW)
    assert len(out) == 1
    act = machine.actions_of(d["draft_id"])[0]

    # 1) comment 必须写明超期天数，否则事后无法判断为什么被判过期
    assert act.get("comment"), "expire 动作必须留下可读的 comment"
    assert str(DAYS) in act["comment"], (
        "comment 应写明阈值天数 %d，实际 %r" % (DAYS, act["comment"]))

    # 2) 版本链必须连续：lock_before == 过期前版本，lock_after == before + 1
    assert act["lock_before"] == lv_before, (
        "lock_before 应等于过期前版本 %d，实际 %r" % (lv_before, act["lock_before"]))
    assert act["lock_after"] == lv_before + 1
    assert machine.get(d["draft_id"])["lock_version"] == lv_before + 1

    # 3) 返回体里的 lock_version 也要与库一致，不能自报一个数
    assert out[0]["lock_version"] == lv_before + 1
