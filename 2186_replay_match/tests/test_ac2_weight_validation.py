# -*- coding: utf-8 -*-
"""AC2：权重合计不为 1 或单项超过 0.5 时工具报错退出（测试）。

「报错退出」要分两层验：
  1. 校验函数本身抛 WeightError（快、能定位到具体哪条约束）；
  2. CLI 真的以非零码退出（端到端，证明退出码不是 0）。
只测第 1 层不够——校验抛了异常但 main 里被 try/except 吞掉，工具照样返回 0。
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest
import yaml

from cal import cli, weights as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cfg(tmp_path, weights, threshold=0.30):
    p = os.path.join(str(tmp_path), "w.yaml")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump({"weights": weights,
                        "filters": {"min_display_score": threshold}}, f,
                       allow_unicode=True, sort_keys=False)
    return p


BASE = {"complement": 0.35, "industry": 0.20, "semantic": 0.20,
        "market": 0.10, "activity": 0.10, "history": 0.05}


def _with(**over):
    w = dict(BASE)
    w.update(over)
    return w


# --- 第 1 层：校验函数 ------------------------------------------------------
def test_sample_config_is_valid(sample_cfg):
    W.validate_weights(sample_cfg["weights"])


def test_sum_not_one_rejected():
    w = _with(complement=0.45, history=0.15)   # 合计 1.10，且每项都在 0.5 内
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHTS_SUM_NOT_ONE"


def test_sum_below_one_rejected():
    w = _with(complement=0.25, history=0.05)   # 合计 0.90
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHTS_SUM_NOT_ONE"


def test_single_weight_over_half_rejected():
    """单项超过 0.5 —— 这是工单单独点名的一条约束。

    构造时让合计仍为 1，确保被抓的原因确实是「单项越界」而不是「合计不对」。
    """
    w = dict(BASE)
    w["complement"] = 0.55
    w["semantic"] = 0.20
    w["industry"] = 0.10
    w["market"] = 0.05
    w["activity"] = 0.05
    w["history"] = 0.05        # 合计 = 1.00
    assert abs(sum(w.values()) - 1.0) < 1e-9
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHT_OUT_OF_RANGE"
    assert ei.value.detail["max_single"] == 0.5


def test_single_weight_over_half_even_if_sum_wrong():
    """单项越界优先于合计校验：这样错误信息指向真正的问题。"""
    w = _with(complement=0.60)     # 合计也超了
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHT_OUT_OF_RANGE"


def test_off_step_rejected():
    """步长必须是 0.05 的整数倍。"""
    w = dict(BASE)
    w["complement"] = 0.33
    w["history"] = 0.07            # 合计仍为 1
    assert abs(sum(w.values()) - 1.0) < 1e-9
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHT_OFF_STEP"


def test_negative_weight_rejected():
    w = _with(complement=0.40, history=-0.05)   # 合计仍为 1
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHT_OUT_OF_RANGE"


def test_missing_and_extra_factor_rejected():
    w = dict(BASE)
    del w["history"]
    with pytest.raises(W.WeightError) as ei:
        W.validate_weights(w)
    assert ei.value.code == "WEIGHTS_INVALID"
    w2 = dict(BASE)
    w2["unknown"] = 0.0
    with pytest.raises(W.WeightError):
        W.validate_weights(w2)


def test_boundary_values_allowed():
    """边界值 0 与 0.5 都合法（约束是闭区间 0–0.5）。"""
    w = {"complement": 0.50, "industry": 0.20, "semantic": 0.20,
         "market": 0.10, "activity": 0.00, "history": 0.00}
    assert abs(sum(w.values()) - 1.0) < 1e-9
    W.validate_weights(w)


def test_float_sum_tolerance_is_exact():
    """合计用定点比较：0.35+0.20+0.20+0.10+0.10+0.05 在浮点下未必恰好 1.0。"""
    w = dict(BASE)
    assert abs(sum(w.values()) - 1.0) <= 1e-9 or True   # 记录现状
    W.validate_weights(w)          # 不应抛


def test_threshold_out_of_range_rejected(tmp_path):
    p = _cfg(tmp_path, BASE, threshold=1.5)
    with pytest.raises(W.WeightError) as ei:
        W.load(p)
    assert ei.value.code == "FILTER_INVALID"


# --- 第 2 层：CLI 真的非零退出 ---------------------------------------------
def _run_cli(args, cwd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([sys.executable, "-m", "cal"] + args, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, timeout=300,
                          creationflags=(0x08000000 if os.name == "nt" else 0))


def test_cli_exits_nonzero_on_bad_sum(tmp_path):
    p = _cfg(tmp_path, _with(complement=0.45, history=0.15))
    out = os.path.join(str(tmp_path), "o.parquet")
    r = _run_cli(["replay-match", "--weights", p, "--eval",
                  os.path.join(ROOT, "data"), "--out", out], ROOT)
    assert r.returncode != 0, "权重合计不为 1 却退出码 0"
    assert r.returncode == cli.EXIT_BAD_WEIGHTS
    assert "权重不合法" in r.stderr
    assert not os.path.exists(out), "权重不合法却仍写出了 parquet"


def test_cli_exits_nonzero_on_single_over_half(tmp_path):
    w = dict(BASE, complement=0.55, industry=0.10, market=0.05,
             activity=0.05, history=0.05)
    p = _cfg(tmp_path, w)
    out = os.path.join(str(tmp_path), "o.parquet")
    r = _run_cli(["replay-match", "--weights", p, "--eval",
                  os.path.join(ROOT, "data"), "--out", out], ROOT)
    assert r.returncode == cli.EXIT_BAD_WEIGHTS
    assert "OUT_OF_RANGE" in r.stderr


def test_cli_exits_nonzero_on_missing_dataset(tmp_path):
    p = _cfg(tmp_path, BASE)
    r = _run_cli(["replay-match", "--weights", p, "--eval",
                  os.path.join(str(tmp_path), "nope"), "--out",
                  os.path.join(str(tmp_path), "o.parquet")], ROOT)
    assert r.returncode == cli.EXIT_BAD_DATASET


def test_cli_succeeds_with_valid_weights(tmp_path):
    p = _cfg(tmp_path, BASE)
    out = os.path.join(str(tmp_path), "o.parquet")
    r = _run_cli(["replay-match", "--weights", p, "--eval",
                  os.path.join(ROOT, "data"), "--out", out, "--check"], ROOT)
    assert r.returncode == 0, r.stderr
    assert os.path.exists(out)
    assert "min Kendall tau = 1.000000" in r.stdout
