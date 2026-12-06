# -*- coding: utf-8 -*-
"""AC2：权重之和不为 100 时工具报错退出。

「报错退出」必须是进程级非零退出码（不是抛个异常打印一行继续跑），
且错误信息要指出实际和与各项取值，否则运维看不出错在哪。
"""
import os
import subprocess
import sys

import pytest

import healthscore

from tests.conftest import CONFIGS, DATA, ROOT

PY = sys.executable
SNAPS = os.path.join(DATA, "snapshots_full.jsonl")


def _run(weights_yaml, out):
    return subprocess.run([PY, "-m", "cal", "replay-health",
                           "--weights", weights_yaml, "--snapshots", SNAPS,
                           "--out", out], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)


@pytest.mark.parametrize("name", ["weights_bad_101.yaml", "weights_bad_99.yaml"])
def test_cli_exits_2_on_bad_sum(name, tmp_path):
    out = str(tmp_path / "o.csv")
    p = _run(os.path.join(CONFIGS, name), out)
    assert p.returncode == 2, (p.returncode, p.stdout, p.stderr)
    assert "之和必须为 100" in p.stderr
    assert not os.path.exists(out), "配置非法时不得产出半份结果"


def test_cli_error_message_shows_actual_sum_and_each_weight(tmp_path):
    p = _run(os.path.join(CONFIGS, "weights_bad_101.yaml"), str(tmp_path / "o.csv"))
    assert "当前 101" in p.stderr
    for seg in ("event=31", "interaction=25", "resource=20",
                "opportunity=15", "space=10"):
        assert seg in p.stderr


def test_validate_weights_rejects_float():
    base = dict(event=30, interaction=25, resource=20, opportunity=15, space=10)
    with pytest.raises(healthscore.HealthError) as ei:
        healthscore.validate_weights(dict(base, event=30.5))
    assert "必须是整数" in str(ei.value)


def test_validate_weights_rejects_bool_even_when_sum_is_100():
    """bool 是 int 的子类，必须单独拦。

    ★ 夹具要点：让 True 恰好让权重和等于 100（1+24+30+25+20=100）。
      若用 event=True 配原来的 25/20/15/10，和会变成 71，
      于是被「和不为 100」抢先拦下，bool 检查等于没被测到（实测踩过）。
    """
    w = dict(event=True, interaction=24, resource=30, opportunity=25, space=20)
    assert sum(int(v) for v in w.values()) == 100          # 前置条件：和确实是 100
    with pytest.raises(healthscore.HealthError) as ei:
        healthscore.validate_weights(w)
    assert "必须是整数" in str(ei.value)


def test_validate_weights_rejects_negative():
    with pytest.raises(healthscore.HealthError) as ei:
        healthscore.validate_weights(dict(event=50, interaction=25, resource=20,
                                          opportunity=15, space=-10))
    assert "不能为负" in str(ei.value)


def test_validate_weights_rejects_missing_and_unknown_keys():
    with pytest.raises(healthscore.HealthError) as ei:
        healthscore.validate_weights(dict(event=40, interaction=30, resource=30))
    assert "缺少子项" in str(ei.value)
    with pytest.raises(healthscore.HealthError) as ei2:
        healthscore.validate_weights(dict(event=30, interaction=25, resource=20,
                                          opportunity=15, space=10, bonus=0))
    assert "未知子项" in str(ei2.value)


def test_validate_weights_accepts_zero_weight_items():
    w = healthscore.validate_weights(dict(event=100, interaction=0, resource=0,
                                          opportunity=0, space=0))
    assert sum(w.values()) == 100


def test_bad_policy_and_threshold_types_are_rejected():
    with pytest.raises(healthscore.HealthError):
        healthscore.compute({"company_pid": "x", "snapshot_date": "d",
                             "event": 1, "interaction": 1, "resource": 1,
                             "opportunity": 1, "space": 1},
                            dict(event=30, interaction=25, resource=20,
                                 opportunity=15, space=10), "average")
    with pytest.raises(healthscore.HealthError):
        healthscore.state_of(50, 10, {"active_min": "60"})
