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


def _race(machine, draft_id, version, users, sync_before_cas=True):
    """两个线程同时 approve；返回 [(label, user, result_or_code), ...]

    ★ 为什么需要 sync_before_cas（2026-12-06 修；M7 偶发 MISSED 的根因）
      CAS 的判别力只存在于「两个线程都读到同一 lock_version **之后**、
      任一方写入**之前**」这个窗口。仅靠开头那个 Barrier 同时发车不够：
      线程 B 若在 A 已提交之后才读库，会先被 apply() 里的 expect_version
      前置检查拦住并返回 VERSION_CONFLICT —— 结果看起来完全正确，
      但 CAS 这条防线根本没被触发，于是「把 CAS 去掉」的变异 M7 抓不到。
      实测证据：同一份代码，verify 内嵌跑 mutate 得 17/18（M7 MISSED），
      单独跑 tools/mutate.py 又得 18/18 —— 等于抛硬币。
      做法：apply() 在 CAS 之前留了 _BEFORE_CAS_HOOK，这里把两个线程卡在
      该点对齐，保证它们都持有旧版本后才一起进入 CAS。
    """
    import app.service as _svc

    barrier = threading.Barrier(len(users))
    cas_barrier = threading.Barrier(len(users)) if sync_before_cas else None
    out = []
    lock = threading.Lock()
    prev_hook = _svc._BEFORE_CAS_HOOK

    def _sync_at_cas():
        try:
            cas_barrier.wait(timeout=30)
        except threading.BrokenBarrierError:   # 对端没走到：必须显形，不能静默
            raise RuntimeError("CAS 同步点未对齐（另一线程没执行到 CAS 之前）")

    _svc._BEFORE_CAS_HOOK = _sync_at_cas if cas_barrier is not None else None
    try:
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
    finally:
        _svc._BEFORE_CAS_HOOK = prev_hook      # 绝不能把钩子留给别的用例
    return out


def test_cas_hook_is_none_by_default(engine, iam):
    """生产路径不受影响：同步钩子默认必须是 None（它只为测试而存在）。

    这条同时锁住「钩子不会残留到别的用例」——残留会让生产语义悄悄多出一个
    同步点，那是交付件不可接受的隐患。
    """
    import app.service as _svc
    assert _svc._BEFORE_CAS_HOOK is None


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
