# -*- coding: utf-8 -*-
"""AC1：状态转换表中每个合法转换至少 1 条测试、每个非法转换返回 INVALID_TRANSITION。

覆盖口径（这是本单最容易被做假的地方，所以先说清判据）：
  矩阵是 (level, state, action) 的**全量笛卡尔积** = 3 × 8 × 9 = 216 个单元。
  其中 15 个是表里写明的合法边，剩下 201 个必须全部返回 INVALID_TRANSITION。
  「每类抽几个代表」不算覆盖——201 个非法单元里只要有一个返回了别的码，
  就说明转换表有洞，而这正是 AC1 要拦的事，所以这里逐个跑，一个不跳。

造状态的方式：直接改库把草稿放到目标 (level, state)，因为有些状态（如 L1+pending_approval）
在正常流程下不可达，只能这样造。这是测试夹具的手段，不代表生产可这样走。
"""
from __future__ import annotations

import itertools

import pytest
import sqlalchemy as sa

from app.errors import ReviewError
from app.states import (ACTIONS, COMMENT_REQUIRED, LEVELS, STATES,
                        TRANSITIONS, target_of)

from conftest import NOW, ORG, SITE, make_l0, make_l1, make_l2

MAKER = {"L0": make_l0, "L1": make_l1, "L2": make_l2}

ALL_COMBOS = [(lv, st, ac) for lv in LEVELS for st in STATES for ac in ACTIONS]
LEGAL = sorted(TRANSITIONS.keys())
ILLEGAL = [c for c in ALL_COMBOS if c not in TRANSITIONS]


def _ids(combos):
    return ["%s.%s.%s" % c for c in combos]


def force_state(engine, draft_id, level, state, submitted_by="emp-1", lock_version=1):
    """把草稿直接放到指定 (level, state)，供矩阵遍历使用。"""
    with engine.begin() as conn:
        conn.execute(sa.text(
            "UPDATE ai_review_drafts SET level = :lv, state = :st, lock_version = :lk,"
            " submitted_by = :sb, pending_since = :ps WHERE id = :id"),
            {"lv": level, "st": state, "lk": lock_version, "sb": submitted_by,
             "ps": NOW, "id": draft_id})


def _actor_for(level, state, action):
    """L2 pending_approval 的 approve/return/reject 必须是「合规主管」。"""
    if level == "L2" and state == "pending_approval" and action in ("approve", "return", "reject"):
        return "sup-2"
    return "emp-1"


def _comment_for(level, state, action):
    return "已核对，同意" if (level, state, action) in COMMENT_REQUIRED else None


# ---------------------------------------------------------------- 覆盖完整性
def test_matrix_is_216_and_splits_15_201():
    """矩阵规模与切分本身要先立住，否则后面两个参数化用例的「覆盖」是假的。"""
    assert len(LEVELS) == 3
    assert len(STATES) == 8
    assert len(ACTIONS) == 9
    assert len(ALL_COMBOS) == 216
    assert len(LEGAL) == 15, "合法边数量变了要同步改文档与报告"
    assert len(ILLEGAL) == 201
    assert set(LEGAL) | set(ILLEGAL) == set(ALL_COMBOS)
    assert not (set(LEGAL) & set(ILLEGAL))


def test_every_legal_edge_reaches_its_target_state():
    """表里的 to_state 必须自洽：不能出现指向未知状态的边。"""
    for (lv, st, ac), to in TRANSITIONS.items():
        assert lv in LEVELS and st in STATES and ac in ACTIONS
        assert to in STATES


# ---------------------------------------------------------------- 15 条合法边
@pytest.mark.parametrize("combo", LEGAL, ids=_ids(LEGAL))
def test_legal_transition(machine, engine, combo):
    lv, st, ac = combo
    d = MAKER[lv](machine)
    force_state(engine, d["draft_id"], lv, st)
    r = machine.apply(d["draft_id"], ac, actor_id=_actor_for(lv, st, ac),
                      comment=_comment_for(lv, st, ac), now=NOW)
    assert r["to_state"] == target_of(lv, st, ac)
    acts = machine.actions_of(d["draft_id"])
    assert [a["action"] for a in acts] == [ac]
    assert acts[0]["from_state"] == st and acts[0]["to_state"] == r["to_state"]


# ---------------------------------------------------------------- 201 个非法单元
@pytest.mark.parametrize("combo", ILLEGAL, ids=_ids(ILLEGAL))
def test_illegal_transition_returns_invalid_transition(machine, engine, combo):
    lv, st, ac = combo
    d = MAKER[lv](machine)
    force_state(engine, d["draft_id"], lv, st)
    before = machine.get(d["draft_id"])
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], ac, actor_id=_actor_for(lv, st, ac),
                      comment=_comment_for(lv, st, ac), now=NOW)
    assert ei.value.code == "INVALID_TRANSITION"
    # 非法转换不得留下任何痕迹：状态、版本都不动，也不写动作记录
    after = machine.get(d["draft_id"])
    assert after["state"] == before["state"] == st
    assert after["lock_version"] == before["lock_version"]
    assert machine.actions_of(d["draft_id"]) == []
