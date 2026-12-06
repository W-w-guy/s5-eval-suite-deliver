# -*- coding: utf-8 -*-
"""AC2：权重合计不为 1 或单项超过 0.5 时工具报错退出（测试通过）。

判据要点：
  · 「报错退出」判的是**进程级非零退出码**（2 = 配置非法），不是抛异常打一行字；
  · 且**不产出任何结果文件** —— 否则买家会拿到半份报告；
  · 两类违规各测：合计不为 1（105 / 95，且每项都是合法步长，确保被拦的原因就是合计）、
    单项超过 0.5（55，合计凑成 100，确保被拦的原因就是单项）；
  · 归因断言：错误信息里必须点明是「合计」还是「单项」，防止一种规则顺带拦住另一种。
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

import matchscore

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

YAML_BAD_SUM_105 = """weights:
  industry: 35
  region: 20
  scale: 15
  intent: 25
  history: 10
"""

YAML_BAD_SUM_95 = """weights:
  industry: 30
  region: 20
  scale: 15
  intent: 20
  history: 10
"""

# 合计正好 100，但 industry 单项 55 > 50
YAML_BAD_SINGLE = """weights:
  industry: 55
  region: 15
  scale: 10
  intent: 10
  history: 10
"""

YAML_OK = """weights:
  industry: 30
  region: 20
  scale: 15
  intent: 25
  history: 10
min_display_bp: 4000
"""


def _run_cli(tmp_path, yaml_text, out_name="out.csv"):
    w = tmp_path / "w.yaml"
    w.write_text(yaml_text, encoding="utf-8")
    ev = tmp_path / "eval.jsonl"
    ev.write_text(
        '{"demand_pid": "d-1", "candidate_pid": "c-1", '
        '"features": {"industry": 80, "region": 70, "scale": 60, "intent": 50, "history": 40}}\n',
        encoding="utf-8")
    out = tmp_path / out_name
    p = subprocess.run(
        [sys.executable, "-m", "cal", "--weights", str(w),
         "--eval", str(ev), "--out", str(out)],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p, out


# ids 必须简短：否则 pytest 会把整段 YAML（含换行）塞进用例 id，
# verify 日志里那一行就被拆成多行，正文无法逐字引用（A10 会判手写假证据）。
@pytest.mark.parametrize("yaml_text,total", [
    (YAML_BAD_SUM_105, 105),
    (YAML_BAD_SUM_95, 95),
], ids=["sum105", "sum95"])
def test_bad_weight_sum_exits_2_and_writes_nothing(tmp_path, yaml_text, total):
    """合计不为 1 → 退出码 2、错误信息点明合计、不产出结果文件。"""
    p, out = _run_cli(tmp_path, yaml_text)
    assert p.returncode == 2, "期望退出码 2，实得 %s；stderr=%s" % (p.returncode, p.stderr[:300])
    assert "合计" in p.stderr, "错误信息应点明合计：%s" % p.stderr[:200]
    assert str(total) in p.stderr, "错误信息应含实际合计 %d：%s" % (total, p.stderr[:200])
    assert not out.exists(), "配置非法时不得产出结果文件（避免拿到半份报告）"


def test_single_weight_over_half_exits_2(tmp_path):
    """单项超过 0.5（55 > 50）→ 退出码 2、错误信息点明单项、不产出结果文件。"""
    p, out = _run_cli(tmp_path, YAML_BAD_SINGLE)
    assert p.returncode == 2, "期望退出码 2，实得 %s；stderr=%s" % (p.returncode, p.stderr[:300])
    assert "0–50" in p.stderr or "0-50" in p.stderr, "错误信息应点明单项范围：%s" % p.stderr[:200]
    assert "industry" in p.stderr, "错误信息应点明是哪一项：%s" % p.stderr[:200]
    assert not out.exists()


def test_error_message_lists_every_weight_on_bad_sum(tmp_path):
    """合计不为 1 时，错误信息要列出五项取值，便于直接定位改哪个。"""
    p, _ = _run_cli(tmp_path, YAML_BAD_SUM_105)
    for k in matchscore.FEATURES:
        assert k in p.stderr, "错误信息缺 %s 的取值：%s" % (k, p.stderr[:300])


@pytest.mark.parametrize("bad,reason", [
    # ★ 每条都必须让『目标规则』成为唯一拦截点，否则归因是错的（变异 M07/M08 曾漏抓）
    # float 但值是整数：合计 100.0、步长也过，只能被「必须整数」拦住
    ({"industry": 30.0, "region": 20.0, "scale": 15.0, "intent": 25.0, "history": 10.0}, "整数"),
    # bool 用 False（若当 0 算，合计 0+25+25+30+20 = 100、步长全过），只能被 bool 检查拦住
    ({"industry": False, "region": 25, "scale": 25, "intent": 30, "history": 20}, "整数"),
    ({"industry": -5, "region": 40, "scale": 20, "intent": 30, "history": 15}, "0–50"),
    ({"industry": 28, "region": 22, "scale": 15, "intent": 25, "history": 10}, "步长"),
], ids=["float", "bool", "negative", "step"])
def test_validate_weights_rejects_malformed(bad, reason):
    """小数 / bool / 负数 / 步长不合规 一律拒绝，且错误信息点明原因。

    每条用例都刻意让『目标规则』成为唯一拦截点：
    若过滤顺序变了或目标检查被删，这些用例必须失败，而不是被别的规则顺带拦住。
    """
    with pytest.raises(matchscore.MatchError) as ei:
        matchscore.validate_weights(bad)
    assert reason in str(ei.value), "错误信息应含『%s』：%s" % (reason, ei.value)


def test_feature_out_of_range_is_rejected():
    """特征值超出 0..100 必须拒绝（否则分数会越过 10000 上限）。"""
    feats = {"industry": 101, "region": 70, "scale": 60, "intent": 50, "history": 40}
    with pytest.raises(matchscore.MatchError) as ei:
        matchscore.compute(feats)
    assert "0..100" in str(ei.value), str(ei.value)
    neg = {"industry": -1, "region": 70, "scale": 60, "intent": 50, "history": 40}
    with pytest.raises(matchscore.MatchError):
        matchscore.compute(neg)


def test_validate_weights_rejects_missing_and_unknown_keys():
    miss = {"industry": 30, "region": 20, "scale": 15, "intent": 35}
    with pytest.raises(matchscore.MatchError) as e1:
        matchscore.validate_weights(miss)
    assert "缺少" in str(e1.value)
    extra = {"industry": 30, "region": 20, "scale": 15, "intent": 25,
             "history": 5, "bogus": 5}
    with pytest.raises(matchscore.MatchError) as e2:
        matchscore.validate_weights(extra)
    assert "未知" in str(e2.value)


def test_valid_config_succeeds(tmp_path):
    """正向对照：合法配置必须成功，否则上面的「该拦的都拦」可能是恒拦截。"""
    p, out = _run_cli(tmp_path, YAML_OK)
    assert p.returncode == 0, "合法配置应成功：%s" % p.stderr[:300]
    assert out.exists()
    body = out.read_text(encoding="utf-8")
    assert "demand_pid" in body and "match_version" in body
