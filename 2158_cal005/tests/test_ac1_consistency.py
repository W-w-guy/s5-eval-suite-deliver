# -*- coding: utf-8 -*-
"""AC1：用生产当前权重重算，与原 health_score 差值为 0 的行占 100%。

三条独立路径互相对照：
  A) 快照里的 health_score 由 tools/gen_fixtures.py 独立算出（不 import healthscore）
  B) 重算工具经 healthscore.compute 复现
  C) 本文件里的手算金标准（GOLDEN，字面量写在断言里）
任一条对不上都说明口径有分歧。
"""
import csv
import json
import os
import subprocess
import sys

import pytest

import healthscore

from tests.conftest import CONFIGS, DATA, PROD_W, ROOT, snap

PY = sys.executable

# 手算金标准：(名称, 快照子项, 权重, 策略, 期望 score)
# 权重依次 event/interaction/resource/opportunity/space；cap = 40/50/20/10/30
GOLDEN = [
    ("全部打满", dict(event=40, interaction=50, resource=20, opportunity=10, space=30),
     dict(event=30, interaction=25, resource=20, opportunity=15, space=10), "zero", 100),
    ("全部清零", dict(event=0, interaction=0, resource=0, opportunity=0, space=0),
     dict(event=30, interaction=25, resource=20, opportunity=15, space=10), "zero", 0),
    ("只有事件半满", dict(event=20, interaction=0, resource=0, opportunity=0, space=0),
     dict(event=30, interaction=25, resource=20, opportunity=15, space=10), "zero", 15),
    ("resource 缺失·zero", dict(event=40, interaction=50, resource=None,
                                opportunity=10, space=30),
     dict(event=30, interaction=25, resource=20, opportunity=15, space=10), "zero", 80),
    ("resource 缺失·renormalize", dict(event=40, interaction=50, resource=None,
                                       opportunity=10, space=30),
     dict(event=30, interaction=25, resource=20, opportunity=15, space=10),
     "renormalize", 100),
    # 12.5 → 13（Python round(12.5) 会给 12，正好抓住银行家舍入）
    ("12.5 半进位", dict(event=10, interaction=0, resource=None,
                         opportunity=None, space=None),
     dict(event=50, interaction=50, resource=0, opportunity=0, space=0), "zero", 13),
    # 16.5 → 17（Python round(16.5) 会给 16）
    ("16.5 半进位", dict(event=10, interaction=4, resource=None,
                         opportunity=None, space=None),
     dict(event=50, interaction=50, resource=0, opportunity=0, space=0), "zero", 17),
    # 超过 cap 必须截顶到 100，不能算成 250
    ("超 cap 截顶", dict(event=100, interaction=0, resource=None,
                         opportunity=None, space=None),
     dict(event=100, interaction=0, resource=0, opportunity=0, space=0), "zero", 100),
]


@pytest.mark.parametrize("name,subs,weights,policy,expect", GOLDEN,
                         ids=[g[0] for g in GOLDEN])
def test_golden_hand_computed(name, subs, weights, policy, expect):
    r = healthscore.compute(snap(**subs), weights, policy)
    assert r["score"] == expect, "%s：得到 %s 期望 %s" % (name, r["score"], expect)


def test_round_half_up_differs_from_python_round():
    """这两条用例专门区分口径：若改成 round()，两条都会变 12/16。"""
    w = dict(event=50, interaction=50, resource=0, opportunity=0, space=0)
    a = healthscore.compute(snap(event=10, interaction=0), w, "zero")
    b = healthscore.compute(snap(event=10, interaction=4), w, "zero")
    assert (a["score"], b["score"]) == (13, 17)
    assert (round(12.5), round(16.5)) == (12, 16)      # 银行家舍入会得到不同结果


def _replay(weights_yaml, snapshots, out):
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", weights_yaml, "--snapshots", snapshots,
                        "--out", out], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def test_replay_matches_all_rows_full(tmp_path):
    out = str(tmp_path / "o.csv")
    rc, log = _replay(os.path.join(CONFIGS, "weights_production.yaml"),
                      os.path.join(DATA, "snapshots_full.jsonl"), out)
    assert rc == 0, log
    snaps = [json.loads(l) for l in open(os.path.join(DATA, "snapshots_full.jsonl"),
                                         encoding="utf-8")]
    got = {r["company_pid"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}
    diff = [(s["company_pid"], s["health_score"], got[s["company_pid"]]["score"])
            for s in snaps if int(got[s["company_pid"]]["score"]) != s["health_score"]]
    assert len(snaps) == 200
    assert diff == []
    assert len(got) == len(snaps)


def test_replay_matches_all_rows_missing(tmp_path):
    """含缺失子项的样本也必须 0 差异（生产默认 zero 口径）。"""
    out = str(tmp_path / "m.csv")
    rc, log = _replay(os.path.join(CONFIGS, "weights_production.yaml"),
                      os.path.join(DATA, "snapshots_missing.jsonl"), out)
    assert rc == 0, log
    snaps = [json.loads(l) for l in open(os.path.join(DATA, "snapshots_missing.jsonl"),
                                         encoding="utf-8")]
    got = {r["company_pid"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}
    diff = [(s["company_pid"], s["health_score"], got[s["company_pid"]]["score"])
            for s in snaps if int(got[s["company_pid"]]["score"]) != s["health_score"]]
    assert diff == [], diff[:5]
    sdiff = [(s["company_pid"], s["health_state"], got[s["company_pid"]]["state"])
             for s in snaps if got[s["company_pid"]]["state"] != s["health_state"]]
    assert sdiff == [], sdiff[:5]


def test_replay_uses_production_module_not_a_copy(tmp_path):
    """重算结果必须与直接调 healthscore.compute 逐行相同（证明是同一实现）。"""
    out = str(tmp_path / "v.csv")
    rc, log = _replay(os.path.join(CONFIGS, "weights_production.yaml"),
                      os.path.join(DATA, "snapshots_full.jsonl"), out)
    assert rc == 0
    snaps = [json.loads(l) for l in open(os.path.join(DATA, "snapshots_full.jsonl"),
                                         encoding="utf-8")]
    got = {r["company_pid"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}
    for s in snaps:
        direct = healthscore.compute(s, dict(PROD_W), "zero")
        assert int(got[s["company_pid"]]["score"]) == direct["score"]
        assert got[s["company_pid"]]["engine_version"] == healthscore.VERSION


def test_engine_version_written_to_output(tmp_path):
    out = str(tmp_path / "p.parquet")
    try:
        import pyarrow.parquet as pq
    except ImportError:
        pytest.skip("未安装 pyarrow，parquet 断言不适用（CSV 路径另有断言）")
    rc, log = _replay(os.path.join(CONFIGS, "weights_production.yaml"),
                      os.path.join(DATA, "snapshots_full.jsonl"), out)
    assert rc == 0, log
    t = pq.read_table(out)
    assert t.schema.metadata[b"healthscore_version"] == healthscore.VERSION.encode()
    assert set(t.column_names) >= {"company_pid", "snapshot_date", "score", "state",
                                   "engine_version"}
    assert set(t.column("engine_version").to_pylist()) == {healthscore.VERSION}
