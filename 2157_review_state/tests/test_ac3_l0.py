# -*- coding: utf-8 -*-
"""AC3：L0 草稿尝试 confirm 或 approve 均失败。

这条的判据不能只写「confirm 抛异常、approve 抛异常」两条 —— 那是抽两个点，
而 L0 的真实约束是「reference 没有任何一条边能到 effective」。
所以下面既测两个点名的动作，也把 L0 的整条矩阵走一遍，断言 effective 不可达。
"""
from __future__ import annotations

import pytest

from app.errors import ReviewError
from app.states import ACTIONS, LEVELS, STATES, TRANSITIONS

from conftest import NOW, make_l0


def test_l0_created_as_reference(machine):
    d = make_l0(machine)
    assert d["level"] == "L0"
    assert d["state"] == "reference"


@pytest.mark.parametrize("action", ["confirm", "approve"])
def test_l0_confirm_and_approve_fail(machine, action):
    d = make_l0(machine)
    with pytest.raises(ReviewError) as ei:
        machine.apply(d["draft_id"], action, actor_id="emp-1", now=NOW)
    assert ei.value.code == "INVALID_TRANSITION"
    assert machine.get(d["draft_id"])["state"] == "reference"


def test_l0_adopt_is_the_only_way_out(machine):
    d = make_l0(machine)
    r = machine.apply(d["draft_id"], "adopt", actor_id="emp-1", now=NOW)
    assert r["to_state"] == "adopted"
    # adopted 不是 effective，且 adopted 是终态：之后任何动作都不合法
    assert machine.get(d["draft_id"])["state"] == "adopted"
    for ac in ACTIONS:
        with pytest.raises(ReviewError) as ei:
            machine.apply(d["draft_id"], ac, actor_id="emp-1", now=NOW)
        assert ei.value.code == "INVALID_TRANSITION"


def test_no_l0_edge_reaches_effective():
    """表级判据：L0 的所有边里，没有任何一条指向 effective。"""
    l0_edges = {k: v for k, v in TRANSITIONS.items() if k[0] == "L0"}
    assert l0_edges, "L0 至少要有 adopt 这一条边"
    assert all(v != "effective" for v in l0_edges.values())
    assert sorted(l0_edges) == [("L0", "reference", "adopt")]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("action", ACTIONS)
def test_l0_full_matrix_cannot_reach_effective(machine, state, action):
    """L0 在任意状态下做任意动作，都不可能落到 effective（覆盖 L0 的 72 个单元）。"""
    from test_ac1_transitions import force_state
    d = make_l0(machine)
    force_state(machine.engine, d["draft_id"], "L0", state)
    if (("L0", state, action) in TRANSITIONS):
        r = machine.apply(d["draft_id"], action, actor_id="emp-1", now=NOW)
        assert r["to_state"] != "effective"
        assert machine.get(d["draft_id"])["state"] != "effective"
    else:
        with pytest.raises(ReviewError) as ei:
            machine.apply(d["draft_id"], action, actor_id="emp-1", now=NOW)
        assert ei.value.code == "INVALID_TRANSITION"
        # 被拒时状态必须原地不动（等于夹具强设的那个状态）。
        # 注意这里不能写「最终状态 != effective」：夹具会把 state 强设成任意值
        # （包括 effective，用来证明「即使是 effective 也不可能由 L0 动作产生」），
        # 那种写法在 state=effective 的参数上必然自相矛盾。
        assert machine.get(d["draft_id"])["state"] == state
