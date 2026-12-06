# -*- coding: utf-8 -*-
"""AC4：两个主管并发 approve 同一草稿，只有 1 次成功、另 1 次返回版本冲突。

判据要点：
  · 必须**真并发**（两个线程 + Barrier 同时发车），串行调用得到的「第二个失败」
    是因为状态已经变了，那测不到乐观锁。
  · 两个审批人都是合规主管（同 site、都不是起草人、都不是提交人），
    否则失败原因会是权限而不是版本冲突。
  · 断言「恰好 1 条 approve 动作记录」——只断言一个成功一个失败，漏掉了
    「两个都成功写记录但状态只前进一次」这种更隐蔽的错。
  · 每个线程用独立连接（NullPool），不共用同一连接。
"""
from __future__ import annotations

import threading

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

from app.errors import ReviewError
from app.service import ReviewStateMachine, make_engine

from conftest import NOW, make_l2


def _concurrent_machine(engine, iam):
    eng = make_engine(str(engine.url),
                      connect_args={"timeout": 30, "check_same_thread": False},
                      poolclass=NullPool)
    return ReviewStateMachine(eng, iam), eng


def _race(machine, draft_id, version, users):
    """两个线程同时 approve；返回 [(label, user, result_or_code), ...]"""
    barrier = threading.Barrier(len(users))
    out = []
    lock = threading.Lock()

    def worker(user):
        barrier.wait()
        try:
            res = machine.apply(draft_id, "approve", actor_id=user,
                                expect_version=version, now=NOW)
            item = ("ok", user, res)
        except ReviewError as e:            # 业务异常单独捕，避免被当成崩溃
            item = ("err", user, e.code)
        except Exception as e:              # 非业务异常必须显形，不能静默当失败
            item = ("boom", user, "%s: %s" % (type(e).__name__, e))
        with lock:
            out.append(item)

    ts = [threading.Thread(target=worker, args=(u,)) for u in users]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)
    return out


def test_two_supervisors_concurrent_approve_only_one_wins(engine, iam):
    m, eng = _concurrent_machine(engine, iam)
    try:
        d = make_l2(m, actor_id="emp-1", drafter_id="emp-1")
        r = m.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
        lv = r["lock_version"]
        assert m.get(d["draft_id"])["state"] == "pending_approval"

        out = _race(m, d["draft_id"], lv, ["sup-2", "sup-3"])
        kinds = sorted(x[0] for x in out)
        assert kinds == ["err", "ok"], out
        assert [x[2] for x in out if x[0] == "err"] == ["VERSION_CONFLICT"]
        assert not [x for x in out if x[0] == "boom"], out

        # 落库结果：状态只前进一次，版本只 +1
        final = m.get(d["draft_id"])
        assert final["state"] == "effective"
        assert final["lock_version"] == lv + 1

        # 动作记录里 approve 恰好一条（这条能抓出「两个都写记录」的隐蔽错）
        acts = m.actions_of(d["draft_id"])
        approves = [a for a in acts if a["action"] == "approve"]
        assert len(approves) == 1
        assert approves[0]["lock_before"] == lv
        assert approves[0]["lock_after"] == lv + 1
    finally:
        eng.dispose()


def test_sequential_second_approve_also_conflicts(engine, iam):
    """串行补充：第二个用旧版本号再提交，必须报版本冲突而不是「重复审批成功」。"""
    m, eng = _concurrent_machine(engine, iam)
    try:
        d = make_l2(m, actor_id="emp-1", drafter_id="emp-1")
        r = m.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
        lv = r["lock_version"]
        m.apply(d["draft_id"], "approve", actor_id="sup-2", expect_version=lv, now=NOW)
        with pytest.raises(ReviewError) as ei:
            m.apply(d["draft_id"], "approve", actor_id="sup-3", expect_version=lv, now=NOW)
        assert ei.value.code == "VERSION_CONFLICT"
        assert len([a for a in m.actions_of(d["draft_id"]) if a["action"] == "approve"]) == 1
    finally:
        eng.dispose()


def test_draft_level_version_increments_on_every_write(engine, iam):
    """锁版本单调递增：每次合法动作 +1，失败不推进。"""
    m, eng = _concurrent_machine(engine, iam)
    try:
        d = make_l2(m, actor_id="emp-1", drafter_id="emp-1")
        assert m.get(d["draft_id"])["lock_version"] == 1
        r1 = m.apply(d["draft_id"], "edit", actor_id="emp-1", content="改一版", now=NOW)
        assert r1["lock_version"] == 2
        r2 = m.apply(d["draft_id"], "submit_for_approval", actor_id="emp-1", now=NOW)
        assert r2["lock_version"] == 3
        with pytest.raises(ReviewError):
            m.apply(d["draft_id"], "approve", actor_id="emp-1", now=NOW)  # 非主管
        assert m.get(d["draft_id"])["lock_version"] == 3
    finally:
        eng.dispose()
