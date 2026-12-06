# -*- coding: utf-8 -*-
"""契约测试：审计字段、错误码优先级、事务原子性、IAM 桩真的被调用。

这几条不是工单 AC，但它们是「服务真的按约定工作」的底座。
尤其是错误码优先级——AC1 要求非法转换一律 INVALID_TRANSITION，
如果权限检查跑到它前面，这条就只能对特定用户成立，所以顺序要用测试锁住。
"""
from __future__ import annotations

import re

import pytest
import sqlalchemy as sa

from app.errors import ReviewError
from app.states import STATES, TRANSITIONS
from app.service import ReviewStateMachine

from conftest import NOW, ORG, SITE, make_l0, make_l1, make_l2


# ---------------------------------------------------------------- 审计字段
def test_draft_has_all_audit_columns(machine):
    cols = {c["name"] for c in sa.inspect(machine.engine).get_columns("ai_review_drafts")}
    for need in ("id", "org_id", "site_id", "created_at", "created_by",
                 "updated_at", "deleted_at"):
        assert need in cols, "缺少统一审计字段 %s" % need


def test_action_has_all_audit_columns(machine):
    cols = {c["name"] for c in sa.inspect(machine.engine).get_columns("ai_review_actions")}
    for need in ("id", "org_id", "site_id", "created_at", "created_by",
                 "updated_at", "deleted_at"):
        assert need in cols


def test_id_is_uuid_and_soft_delete_is_null(machine):
    d = make_l1(machine)
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                        d["draft_id"])
    with machine.engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT deleted_at FROM ai_review_drafts WHERE id = :i"), {"i": d["draft_id"]}).first()
    assert row[0] is None


def test_org_and_site_are_carried_into_action(machine):
    d = make_l2(machine)
    machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    with machine.engine.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT org_id, site_id FROM ai_review_actions WHERE draft_id = :i"),
            {"i": d["draft_id"]}).first()
    assert (row[0], row[1]) == (ORG, SITE)


# ---------------------------------------------------------------- 建草稿的级别口径
@pytest.mark.parametrize("maker,level,state", [
    (make_l0, "L0", "reference"),
    (make_l1, "L1", "pending_review"),
    (make_l2, "L2", "pending_review"),
])
def test_create_initial_state_by_level(machine, maker, level, state):
    d = maker(machine)
    assert (d["level"], d["state"]) == (level, state)


def test_level_downgrade_is_rejected(machine):
    """请求级别低于功能注册级别必须拒绝（不静默上调）。"""
    with pytest.raises(ReviewError) as ei:
        machine.create(org_id=ORG, site_id=SITE, feature_key="ai_contract_check",
                       level="L1", content="x", actor_id="emp-1", now=NOW)
    assert ei.value.code == "LEVEL_DOWNGRADE"
    assert ei.value.extra["required"] == "L2"


def test_level_upgrade_is_allowed(machine):
    """反向对照：请求比注册高就用高的（ai_summary 注册 L1，请求 L2 应得 L2）。"""
    d = machine.create(org_id=ORG, site_id=SITE, feature_key="ai_summary",
                       level="L2", content="x", actor_id="emp-1", now=NOW)
    assert d["level"] == "L2"


def test_unknown_feature_is_rejected(machine):
    with pytest.raises(ReviewError) as ei:
        machine.create(org_id=ORG, site_id=SITE, feature_key="no_such_feature",
                       level="L1", content="x", actor_id="emp-1", now=NOW)
    assert ei.value.code == "UNKNOWN_FEATURE"


# ---------------------------------------------------------------- 错误码优先级
def test_transition_check_runs_before_permission(machine, engine):
    """非法转换 + 无权限用户：必须报 INVALID_TRANSITION，不能报权限错。

    若权限先跑，AC1「每个非法转换返回 INVALID_TRANSITION」就只对合规用户成立。
    emp-1 是普通员工，用它执行 L0 的 approve（非法转换）。
    """
    d = make_l0(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="emp-1", now=NOW)
    assert ei.value.code == "INVALID_TRANSITION"


def test_permission_runs_when_transition_is_legal(machine):
    """对照：合法转换 + 无权限用户，才报权限错。"""
    d = make_l2(machine)
    r = machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "approve", actor_id="emp-1",
                      expect_version=r["lock_version"], now=NOW)
    assert ei.value.code == "SELF_APPROVAL_FORBIDDEN"


def test_version_check_runs_before_transition(machine):
    """显式带 expect_version 且不匹配时，报 VERSION_CONFLICT 而不是 INVALID_TRANSITION。

    这是并发场景（AC4）能拿到「版本冲突」的前提。
    """
    d = make_l1(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "confirm", actor_id="emp-1",
                      expect_version=99, now=NOW)
    assert ei.value.code == "VERSION_CONFLICT"


def test_comment_required_after_permission(machine):
    """合法转换 + 合规主管 + 没写意见 -> COMMENT_REQUIRED。"""
    d = make_l2(machine)
    r = machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "return", actor_id="sup-2",
                      comment="   ", expect_version=r["lock_version"], now=NOW)
    assert ei.value.code == "COMMENT_REQUIRED"


def test_withdraw_only_by_drafter(machine):
    d = make_l2(machine, actor_id="emp-1", drafter_id="emp-1")
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], "withdraw", actor_id="sup-2", now=NOW)
    assert ei.value.code == "NOT_DRAFTER"
    # 反向对照：起草人自己撤就能过
    assert machine.apply(d["draft_id"], "withdraw", actor_id="emp-1",
                         now=NOW)["to_state"] == "withdrawn"


# ---------------------------------------------------------------- 事务原子性
def test_state_change_and_action_are_atomic(machine):
    """动作记录写不进去时，状态变化必须一起回滚。

    制造冲突的方式：先审批一次（写入 lock_after=3），再把草稿版本人为改回 2，
    于是下一次审批会尝试再写一条 lock_after=3 —— 撞唯一约束 uq_action_draft_lock。
    若实现把状态更新与动作写入放在两个事务里，就会出现「状态变了但没留痕」。
    """
    d = make_l2(machine)
    r1 = machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    lv = r1["lock_version"]
    machine.apply(d["draft_id"], "approve", actor_id="sup-2", expect_version=lv, now=NOW)
    assert machine.get(d["draft_id"])["state"] == "effective"

    # 人为把状态与版本拨回待审批（模拟「同一版本被重复写入」）
    with machine.engine.begin() as conn:
        conn.execute(sa.text("UPDATE ai_review_drafts SET state='pending_approval',"
                             " lock_version=:lv WHERE id=:i"),
                     {"lv": lv, "i": d["draft_id"]})

    with pytest.raises(Exception):
        machine.apply(d["draft_id"], "approve", actor_id="sup-3",
                      expect_version=lv, now=NOW)
    after = machine.get(d["draft_id"])
    assert after["state"] == "pending_approval", "动作写失败时状态必须回滚"
    assert after["lock_version"] == lv


# ---------------------------------------------------------------- IAM 桩真被调用
def test_iam_stub_is_actually_consulted(machine, iam):
    """证明权限判定走的是 IAM 桩，不是本地硬编码。"""
    d = make_l2(machine)
    r = machine.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
    iam.calls.clear()
    machine.apply(d["draft_id"], "approve", actor_id="sup-2",
                  expect_version=r["lock_version"], now=NOW)
    assert ("roles_of", "sup-2") in iam.calls


def test_action_log_is_append_only_and_ordered(machine):
    d = make_l1(machine)
    machine.apply(d["draft_id"], "edit", actor_id="emp-1", content="v2", now=NOW)
    machine.apply(d["draft_id"], "confirm", actor_id="emp-1", now=NOW)
    acts = machine.actions_of(d["draft_id"])
    assert [a["action"] for a in acts] == ["edit", "confirm"]
    assert [(a["lock_before"], a["lock_after"]) for a in acts] == [(1, 2), (2, 3)]
    assert acts[0]["from_state"] == acts[0]["to_state"] == "pending_review"
