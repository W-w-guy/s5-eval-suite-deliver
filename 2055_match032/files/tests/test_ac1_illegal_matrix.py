# -*- coding: utf-8 -*-
"""AC1：全部非法跳转返回 409（矩阵测试）。

覆盖两份配置 × 全部 (from, to) 组合，逐个断言：
  非法 -> HTTP 409 且 code=ILLEGAL_TRANSITION
  合法 -> 不得是 409（可能是 200，也可能因前置条件/需填原因而 422）
"""
import pytest

from app import service
from opp_engine import Engine, EngineError

from tests.conftest import EMP, both_willing, new_opp, set_stage

CONFIGS = ("matchmaking", "procurement_demo")


def _predicates_all_true(cfg):
    names = set()
    for ts in cfg.transitions.values():
        for t in ts:
            names.update(t.requires)
    return {n: (lambda ctx: True) for n in names}


def test_engine_level_matrix_all_illegal_are_409():
    total = illegal = 0
    for name in CONFIGS:
        cfg = service.load_config(name)
        eng = Engine(cfg, predicates=_predicates_all_true(cfg))
        ctx = {"willingness": {"buyer": True, "seller": True},
               "meetings": [{"note": "demo"}], "closing_record": True, "reason": "demo"}
        for frm in cfg.stages:
            for to in cfg.stages:
                total += 1
                if eng.is_legal(frm, to):
                    try:
                        eng.advance(frm, to, ctx)
                    except EngineError as e:
                        assert e.http != 409, "%s %s->%s 合法却被判 409" % (name, frm, to)
                else:
                    illegal += 1
                    with pytest.raises(EngineError) as ei:
                        eng.advance(frm, to, ctx)
                    assert ei.value.http == 409
                    assert ei.value.code == "ILLEGAL_TRANSITION"
    assert total == 72, total          # 6 阶段 × 6 阶段 × 2 份配置
    assert illegal == 54, illegal      # matchmaking 26 + procurement_demo 28


def test_api_level_matrix_all_illegal_are_409(client):
    cfg = service.load_config("matchmaking")
    pid = new_opp(client)
    cells = illegal = 0
    for frm in cfg.stages:
        for to in cfg.stages:
            cells += 1
            set_stage(pid, frm, both=True, meeting=True, closing=True)
            r = client.post("/api/opps/%s/advance" % pid, headers=EMP,
                            json={"to_stage": to, "reason": "demo"})
            if cfg.transitions.get(frm) and any(t.to == to for t in cfg.transitions.get(frm, ())):
                assert r.status_code != 409, "%s->%s 合法却被判 409: %s" % (frm, to, r.text)
            elif to in cfg.any_stage_exits and frm not in cfg.terminal and frm != to:
                assert r.status_code != 409, "%s->%s 任何阶段出口被误判 409" % (frm, to)
            else:
                illegal += 1
                assert r.status_code == 409, "%s->%s 非法却返回 %s" % (frm, to, r.status_code)
                assert r.json()["code"] == "ILLEGAL_TRANSITION"
    assert cells == 36, cells
    assert illegal == 26, illegal


def test_skip_stage_rejected(client):
    pid = new_opp(client)
    both_willing(client, pid)
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "outcome"})
    assert r.status_code == 409
    assert r.json()["code"] == "ILLEGAL_TRANSITION"
    assert "meeting" in r.json()["detail"]["allowed"]


def test_backward_advance_rejected_and_terminal_locked(client):
    pid = new_opp(client)
    both_willing(client, pid)
    assert client.post("/api/opps/%s/advance" % pid, headers=EMP,
                       json={"to_stage": "meeting"}).status_code == 200
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "follow_up"})
    assert r.status_code == 409
    set_stage(pid, "no_deal")
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP,
                    json={"to_stage": "follow_up", "reason": "x"})
    assert r.status_code == 409
