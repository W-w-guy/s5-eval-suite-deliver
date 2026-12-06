# -*- coding: utf-8 -*-
"""AC2：起草人自己审批 L2 草稿返回 SELF_APPROVAL_FORBIDDEN。

这条最容易做成假绿：如果拿一个「普通员工」去审批，会被「不是主管」拦住，
断言 SELF_APPROVAL_FORBIDDEN 照样通过，但真正被测的「自审禁止」一次都没走到。
所以这里的起草人刻意同时具备 supervisor 角色、且与草稿同 site——
拦住他的只能是「他是起草人」这一条。四个分支各自还配了反向对照：
同样的动作换一个合规主管就必须成功，否则说明那条断言只是「怎么都失败」。
"""
from __future__ import annotations

import pytest

from app.errors import ReviewError

from conftest import NOW, make_l2


def _to_pending_approval(machine, drafter="sup-drafter", submitter="emp-1"):
    """建 L2 草稿并提交到待审批，返回 (draft, 当前版本)。"""
    d = make_l2(machine, actor_id=drafter, drafter_id=drafter)
    r = machine.apply(d["draft_id"], "submit_for_approval", actor_id=submitter, now=NOW)
    assert r["to_state"] == "pending_approval"
    return d, r["lock_version"]


# ---------------------------------------------------------------- 正题
def test_drafter_approving_own_draft_is_forbidden(machine):
    d, lv = _to_pending_approval(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="sup-drafter",
                      expect_version=lv, now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"
    assert ei.value.extra.get("reason") == "is_drafter"
    # 被拒后草稿必须原地不动，且不留动作记录
    assert machine.get(d["draft_id"])["state"] == "pending_approval"
    assert [a["action"] for a in machine.actions_of(d["draft_id"])] == ["submit_for_approval"]


def test_other_supervisor_can_approve_same_draft(machine):
    """反向对照：同一份草稿换合规主管必须成功，否则上一条只是「怎么都失败」。"""
    d, lv = _to_pending_approval(machine)
    r = machine.apply(d["draft_id"], "approve", actor_id="sup-2",
                      expect_version=lv, now=NOW)
    assert r["to_state"] == "effective"
    assert machine.get(d["draft_id"])["state"] == "effective"


# ---------------------------------------------------------------- 另外三个分支
def test_submitter_cannot_approve_what_he_submitted(machine):
    """提交人自己审批：drafter 是 emp-1，提交人与审批人都是 sup-2。"""
    d = make_l2(machine, actor_id="emp-1", drafter_id="emp-1")
    r1 = machine.apply(d["draft_id"], "submit_for_approval", actor_id="sup-2", now=NOW)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="sup-2",
                      expect_version=r1["lock_version"], now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"
    assert ei.value.extra.get("reason") == "is_submitter"
    # 反向对照：换 sup-3 就能通过
    r2 = machine.apply(d["draft_id"], "approve", actor_id="sup-3",
                       expect_version=r1["lock_version"], now=NOW)
    assert r2["to_state"] == "effective"


def test_non_supervisor_cannot_approve(machine):
    d, lv = _to_pending_approval(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="emp-1",
                      expect_version=lv, now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"
    assert ei.value.extra.get("reason") == "not_supervisor"


def test_supervisor_from_other_site_cannot_approve(machine):
    d, lv = _to_pending_approval(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="sup-other-site",
                      expect_version=lv, now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"
    assert ei.value.extra.get("reason") == "site_mismatch"


# ---------------------------------------------------------------- 同类动作也要拦
@pytest.mark.parametrize("action", ["return", "reject"])
def test_drafter_cannot_return_or_reject_own_draft(machine, action):
    """approve 以外的审批动作同样受自审约束——只测 approve 会漏掉同一条规则的两个出口。"""
    d, lv = _to_pending_approval(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], action, actor_id="sup-drafter",
                      comment="自己退回自己", expect_version=lv, now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"


def test_supervisor_act_is_logged_with_role(machine):
    """成功审批要留痕：动作记录里的 actor_role 必须是 supervisor。"""
    d, lv = _to_pending_approval(machine)
    machine.apply(d["draft_id"], "approve", actor_id="sup-2",
                  comment="同意", expect_version=lv, now=NOW)
    acts = machine.actions_of(d["draft_id"])
    assert [a["action"] for a in acts] == ["submit_for_approval", "approve"]
    assert acts[1]["actor_id"] == "sup-2"
    assert acts[1]["actor_role"] == "supervisor"
    assert acts[1]["lock_before"] == lv and acts[1]["lock_after"] == lv + 1
