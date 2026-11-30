# -*- coding: utf-8 -*-
"""AC4：同一引擎用另一份虚构的六阶段配置也能跑通（阶段名完全不同）。"""
import json
import os

import pytest

from app import service
from opp_engine import Engine, EngineError, SpecError, load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(ROOT, "configs", "procurement_demo.json")


def _preds(cfg):
    names = set()
    for ts in cfg.transitions.values():
        for t in ts:
            names.update(t.requires)
    return {n: (lambda ctx: True) for n in names}


def test_demo_config_loads_and_has_six_stages():
    cfg = load(json.load(open(DEMO, encoding="utf-8")))
    assert len(cfg.stages) == 6
    assert cfg.stages == ("intake", "scoping", "quoting", "review", "awarded", "parked")
    assert cfg.reopen_days == 30            # 与撮合配置的 90 天不同，证明是配置驱动
    assert service.load_config("matchmaking").reopen_days == 90


def test_demo_config_full_path_runs_on_same_engine():
    cfg = load(json.load(open(DEMO, encoding="utf-8")))
    eng = Engine(cfg, predicates=_preds(cfg))
    stage = cfg.entry
    for to in ("scoping", "quoting", "review", "awarded"):
        stage = eng.advance(stage, to, {})
    assert stage == "awarded"
    assert eng.allowed_targets(stage) == ()          # 终态无出口


def test_demo_config_rejects_matchmaking_stage_names():
    cfg = load(json.load(open(DEMO, encoding="utf-8")))
    eng = Engine(cfg, predicates=_preds(cfg))
    with pytest.raises(EngineError) as ei:
        eng.advance("intake", "meeting", {})
    assert ei.value.http == 409 and ei.value.code == "ILLEGAL_TRANSITION"


def test_demo_reopen_window_is_30_days():
    cfg = service.load_config("procurement_demo")
    eng = service.engine_for("procurement_demo")
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert eng.reopen("parked", (now - timedelta(days=30)).isoformat(), now) == "intake"
    with pytest.raises(EngineError) as ei:
        eng.reopen("parked", (now - timedelta(days=31)).isoformat(), now)
    assert ei.value.code == "REOPEN_WINDOW_EXPIRED"


def test_bad_config_is_rejected():
    base = json.load(open(DEMO, encoding="utf-8"))
    bad = dict(base, entry="nope")
    with pytest.raises(SpecError):
        load(bad)
    bad2 = dict(base, any_stage_exits=["parked", "ghost"])
    with pytest.raises(SpecError):
        load(bad2)


def test_unknown_terminal_stage_is_rejected():
    base = json.load(open(DEMO, encoding="utf-8"))
    with pytest.raises(SpecError):
        load(dict(base, terminal=["awarded", "ghost"]))


def test_self_loop_transition_is_rejected():
    """自环必须被自环规则拦下，而不是凑巧被「不可达阶段」拦下。

    所以自环加在一个仍有正常出边的阶段上（quoting 原本就有 ->review），
    这样全图依然可达，唯一能报错的就是自环检查本身。
    """
    base = json.load(open(DEMO, encoding="utf-8"))
    bad = dict(base)
    bad["transitions"] = dict(base["transitions"])
    bad["transitions"]["quoting"] = [{"to": "quoting"}, {"to": "review", "requires": ["quotes_received"]}]
    with pytest.raises(SpecError) as ei:
        load(bad)
    assert "自环" in str(ei.value)


def test_unreachable_stage_is_rejected():
    base = json.load(open(DEMO, encoding="utf-8"))
    bad = dict(base, stages=["intake", "scoping", "quoting", "review", "awarded", "parked", "island"])
    with pytest.raises(SpecError):
        load(bad)
