# -*- coding: utf-8 -*-
"""性能：4000 对评估集重放耗时 ≤10 秒（端到端墙钟）。

判据要点：
  · 测的是**端到端**（读 JSONL + 打分 + 排序 + 写输出），不是只测计算函数——
    买家关心的是这条命令要等多久；
  · 用真实形态的夹具（单个 4000 行 JSONL），不是 4000 个小文件
    （后者测的是磁盘/杀软而不是代码）；
  · 另配「快不等于对」：抽前 200 行核对 score_bp 与 production_score_bp 相等，
    防止「跑得快是因为什么都没算」；
  · 打印 machine-readable 的一行 `[perf] ...`，供 verify 与正文引用。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUDGET_S = 10.0


def test_4000_pairs_within_10_seconds(tmp_path):
    yaml_text = """weights:
  industry: 30
  region: 20
  scale: 15
  intent: 25
  history: 10
min_display_bp: 4000
"""
    w = tmp_path / "w.yaml"
    w.write_text(yaml_text, encoding="utf-8")
    ev = os.path.join(HERE, "data", "eval_set.jsonl")
    with open(ev, encoding="utf-8") as f:
        n_pairs = sum(1 for l in f if l.strip())
    assert n_pairs == 4000, "评估集应为 4000 对，实际 %d" % n_pairs

    out = tmp_path / "out.jsonl"
    t0 = time.perf_counter()
    p = subprocess.run(
        [sys.executable, "-m", "cal", "--weights", str(w),
         "--eval", ev, "--out", str(out)],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    elapsed = time.perf_counter() - t0
    assert p.returncode == 0, "重放失败：%s" % p.stderr[-500:]
    assert out.exists()

    print("[perf] pairs=%d elapsed=%.2fs budget=%.0fs ratio=%.1f%%"
          % (n_pairs, elapsed, BUDGET_S, elapsed / BUDGET_S * 100))
    assert elapsed <= BUDGET_S, "4000 对重放耗时 %.2fs 超过预算 %.0fs" % (elapsed, BUDGET_S)


def test_output_is_correct_not_just_fast(tmp_path):
    """快不等于对：抽前 200 行，逐行核对 score_bp 与独立实现算出的生产得分。"""
    yaml_text = """weights:
  industry: 30
  region: 20
  scale: 15
  intent: 25
  history: 10
min_display_bp: 4000
"""
    w = tmp_path / "w.yaml"
    w.write_text(yaml_text, encoding="utf-8")
    ev = os.path.join(HERE, "data", "eval_set.jsonl")
    out = tmp_path / "out.jsonl"
    p = subprocess.run(
        [sys.executable, "-m", "cal", "--weights", str(w),
         "--eval", ev, "--out", str(out)],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stderr[-400:]

    produced = {}
    with open(out, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                produced[(r["demand_pid"], r["candidate_pid"])] = r
    assert len(produced) == 4000, "输出应有 4000 行，实际 %d" % len(produced)

    checked = 0
    with open(ev, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            src = json.loads(line)
            got = produced.get((src["demand_pid"], src["candidate_pid"]))
            assert got is not None, "输出缺 %s/%s" % (src["demand_pid"], src["candidate_pid"])
            assert got["score_bp"] == src["production_score_bp"], (
                "%s/%s score_bp 不一致：%s vs %s"
                % (src["demand_pid"], src["candidate_pid"],
                   got["score_bp"], src["production_score_bp"]))
            assert got["rank"] == src["production_rank"]
            checked += 1
            if checked >= 200:
                break
    assert checked == 200


def test_output_columns_complete(eval_rows):
    """输出列必须是工单点名的五项 + 版本号，一个不少。"""
    import matchscore
    ranked = matchscore.rank_candidates(
        eval_rows[:3], weights=matchscore.DEFAULT_WEIGHTS,
        min_display_bp=matchscore.DEFAULT_MIN_DISPLAY_BP)
    row = ranked[0]
    for k in ("candidate_pid", "score_bp", "rank", "above_min_display"):
        assert k in row, "输出缺列：%s" % k
    # demand_pid 与 match_version 由 CLI 层补，这里验模块版本存在
    assert matchscore.VERSION

def test_cli_writes_match_version_matching_module(tmp_path):
    """CLI 输出的每一行 match_version 必须等于 matchscore.VERSION。

    变异 M15 把它写成空串后本用例失败 —— 只断言「模块里有 VERSION」是不够的，
    工单要求的是「把版本号写入输出」。
    """
    import matchscore
    yaml_text = """weights:
  industry: 30
  region: 20
  scale: 15
  intent: 25
  history: 10
min_display_bp: 4000
"""
    w = tmp_path / "w.yaml"
    w.write_text(yaml_text, encoding="utf-8")
    ev = os.path.join(HERE, "data", "eval_set.jsonl")
    out = tmp_path / "out.csv"
    p = subprocess.run(
        [sys.executable, "-m", "cal", "--weights", str(w),
         "--eval", ev, "--out", str(out)],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stderr[-400:]
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",")[-1] == "match_version", lines[0]
    vals = {ln.split(",")[-1] for ln in lines[1:] if ln.strip()}
    assert vals == {matchscore.VERSION}, (
        "输出里的 match_version 应全为 %s，实得 %s" % (matchscore.VERSION, vals))
