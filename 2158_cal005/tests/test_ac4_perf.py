# -*- coding: utf-8 -*-
"""AC4：10 万行快照重算耗时 ≤ 60 秒。

判据用端到端墙钟（含读文件、计算、写 parquet），不是只测计算函数——
买家关心的是「跑这条命令要等多久」。性能夹具若缺失就现场生成。
"""
import os
import subprocess
import sys
import time

import pytest

from tests.conftest import CONFIGS, DATA, ROOT

PY = sys.executable
PERF = os.path.join(DATA, "snapshots_perf.jsonl")
BUDGET = 60.0
ROWS = 100000


@pytest.fixture(scope="module")
def perf_fixture():
    if not os.path.exists(PERF):
        p = subprocess.run([PY, "tools/gen_fixtures.py", "--perf"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=1800)
        assert p.returncode == 0, p.stderr
    with open(PERF, encoding="utf-8") as f:
        n = sum(1 for line in f if line.strip())
    assert n == ROWS
    return PERF


def test_100k_rows_within_budget(perf_fixture, tmp_path):
    out = str(tmp_path / "perf.parquet")
    t0 = time.perf_counter()
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_production.yaml"),
                        "--snapshots", perf_fixture, "--out", out],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    elapsed = time.perf_counter() - t0
    assert p.returncode == 0, p.stderr
    assert "%d 行" % ROWS in p.stdout
    assert os.path.getsize(out) > 0
    print("\n[perf] rows=%d elapsed=%.2fs budget=%.0fs ratio=%.1f%%"
          % (ROWS, elapsed, BUDGET, elapsed / BUDGET * 100))
    assert elapsed <= BUDGET, "耗时 %.2f 秒超过预算 %.0f 秒" % (elapsed, BUDGET)


def test_perf_output_is_correct_not_just_fast(perf_fixture, tmp_path):
    """性能夹具里每行都带独立算出的 health_score，抽 2000 行核对。"""
    import csv
    import json
    out = str(tmp_path / "perf2.csv")
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_production.yaml"),
                        "--snapshots", perf_fixture, "--out", out, "--limit", "2000"],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    assert p.returncode == 0, p.stderr
    snaps = []
    with open(perf_fixture, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 2000:
                break
            snaps.append(json.loads(line))
    got = {r["company_pid"]: int(r["score"]) for r in csv.DictReader(open(out, encoding="utf-8"))}
    diff = [s["company_pid"] for s in snaps if got[s["company_pid"]] != s["health_score"]]
    assert diff == [], diff[:5]
