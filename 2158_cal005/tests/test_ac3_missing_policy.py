# -*- coding: utf-8 -*-
"""AC3：missing_policy 两种取值在缺失子项样本上的结果符合 README 公式。

README 公式：
  zero        score = Σ_i (w_i/100) · norm_i        缺失子项 norm_i = 0，权重留在它身上
  renormalize score = Σ_{i∈A} (w_i/Σ_{j∈A} w_j) · norm_i   A = 有值的子项
                             （A 为空则 score = 0）
  norm_i = min(100, raw_i / cap_i · 100)，cap = event 40 / interaction 50 /
           resource 20 / opportunity 10 / space 30
"""
import csv
import os
import subprocess
import sys
from fractions import Fraction

import pytest

import healthscore

from tests.conftest import CONFIGS, DATA, ROOT, snap

PY = sys.executable
PROD = dict(event=30, interaction=25, resource=20, opportunity=15, space=10)


def _replay(policy, tmp_path):
    out = str(tmp_path / ("%s.csv" % policy))
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_%s_policy.yaml" % policy),
                        "--snapshots", os.path.join(DATA, "snapshots_missing.jsonl"),
                        "--out", out], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    assert p.returncode == 0, p.stderr
    return {r["company_pid"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    d = tmp_path_factory.mktemp("policy")
    return {"zero": _replay("zero", d), "renormalize": _replay("renormalize", d)}


# 4 条定向缺失样本，期望值按 README 公式手算（字面量，不读实现）
# cp-miss-00 缺 resource，其余打满 → zero: 30+25+0+15+10 = 80；renorm: 100（权重 80/80）
# cp-miss-01 缺 resource、space      → zero: 30+25+0+15+0 = 70；renorm: 100（70/70）
# cp-miss-02 五项全缺                → 两种都是 0
# cp-miss-03 缺 interaction，其余打满 → zero: 30+0+20+15+10 = 75；renorm: 100（75/75）
EXPECT = {
    "cp-miss-00": (80, 100),
    "cp-miss-01": (70, 100),
    "cp-miss-02": (0, 0),
    "cp-miss-03": (75, 100),
}


@pytest.mark.parametrize("pid", sorted(EXPECT))
def test_two_policies_on_targeted_missing_samples(both, pid):
    ez, er = EXPECT[pid]
    assert int(both["zero"][pid]["score"]) == ez, (pid, both["zero"][pid]["score"], ez)
    assert int(both["renormalize"][pid]["score"]) == er, \
        (pid, both["renormalize"][pid]["score"], er)


def test_renormalize_reallocates_weights_exactly():
    """cp-miss-03 缺 interaction：resource 权重 20/75，贡献 = 20/75*100 = 26.67"""
    r = healthscore.compute(snap(event=40, interaction=None, resource=20,
                                 opportunity=10, space=30), PROD, "renormalize")
    assert r["contrib"]["resource"] == Fraction(20, 75) * 100
    assert round(float(r["contrib"]["resource"]), 2) == 26.67
    assert r["score"] == 100


def test_zero_policy_keeps_weight_on_missing_item():
    """zero 口径下缺失项的贡献恒为 0，且不从别人的权重里补。"""
    r = healthscore.compute(snap(event=40, interaction=50, resource=None,
                                 opportunity=10, space=30), PROD, "zero")
    assert r["contrib"]["resource"] == 0
    assert r["score_exact"] == Fraction(30 + 25 + 15 + 10)
    assert r["score"] == 80
    assert r["missing"] == ["resource"]


def test_all_missing_under_renormalize_is_zero_not_error():
    r = healthscore.compute(snap(), PROD, "renormalize")
    assert r["score"] == 0
    assert r["missing"] == list(healthscore.SUBITEMS)
    assert all(v == 0 for v in r["contrib"].values())


def test_zero_weight_items_under_renormalize_do_not_break():
    """可用子项权重和为 0 时不能除零。"""
    w = dict(event=0, interaction=0, resource=0, opportunity=0, space=100)
    r = healthscore.compute(snap(event=40, interaction=50, space=30), w, "renormalize")
    assert r["score"] == 100          # 只有 space 有权重且打满
    w2 = dict(event=0, interaction=0, resource=0, opportunity=0, space=100)
    r2 = healthscore.compute(snap(event=40), w2, "renormalize")
    assert r2["score"] == 0           # 唯一有权的子项缺失 → 0，不抛异常


def test_states_follow_thresholds():
    # silent: 天数够久且分数够低
    assert healthscore.state_of(40, 60) == "silent"
    assert healthscore.state_of(40, 59) == "warm"
    assert healthscore.state_of(41, 60) == "warm"
    # active: 分数够高（不看天数）
    assert healthscore.state_of(60, 0) == "active"
    assert healthscore.state_of(60, 999) == "active"
    assert healthscore.state_of(59, 10) == "warm"
    # 自定义阈值生效
    assert healthscore.state_of(55, 10, {"active_min": 50}) == "active"


def test_silent_wins_over_active_when_thresholds_overlap():
    """阈值重叠时（active_min <= silent_max），silent 必须优先。

    默认阈值下 active(>=60) 与 silent(<=40) 不可能同时成立，所以顺序看不出来；
    这条用重叠阈值造出「两个条件同时成立」的输入，专门锁住 silent 优先这条口径。
    """
    t = {"active_min": 40, "silent_max": 50, "silent_days": 30}
    assert healthscore.state_of(45, 40, t) == "silent"      # 两者都成立 → silent
    assert healthscore.state_of(45, 29, t) == "active"      # 天数不够 → active
    assert healthscore.state_of(55, 40, t) == "active"      # 分数超 silent_max → active


def test_missing_days_since_active_is_error():
    with pytest.raises(healthscore.HealthError) as ei:
        healthscore.replay_row({"company_pid": "cp-x", "snapshot_date": "2026-06-01",
                                "event": 10}, PROD, "zero")
    assert "days_since_active" in str(ei.value)


def test_sqlite_source_supported(tmp_path):
    """--snapshots 支持 sqlite://<path>#<table>（工单写的是「路径或表」）。"""
    import json
    import sqlite3
    snaps = [json.loads(l) for l in
             open(os.path.join(DATA, "snapshots_full.jsonl"), encoding="utf-8")][:30]
    dbp = str(tmp_path / "s.db")
    conn = sqlite3.connect(dbp)
    cols = ["company_pid", "snapshot_date", "days_since_active", "health_score",
            "event", "interaction", "resource", "opportunity", "space"]
    conn.execute('CREATE TABLE snapshots (%s)' % ",".join(
        "%s INTEGER" % c if c in ("days_since_active", "health_score", "event",
                                  "interaction", "resource", "opportunity", "space")
        else "%s TEXT" % c for c in cols))
    conn.executemany('INSERT INTO snapshots VALUES (%s)' % ",".join("?" * len(cols)),
                     [tuple(s.get(c) for c in cols) for s in snaps])
    conn.commit()
    conn.close()

    out = str(tmp_path / "o.csv")
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_production.yaml"),
                        "--snapshots", "sqlite://%s#snapshots" % dbp, "--out", out],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    assert p.returncode == 0, p.stderr
    got = {r["company_pid"]: int(r["score"]) for r in csv.DictReader(open(out, encoding="utf-8"))}
    assert len(got) == 30
    for s in snaps:
        assert got[s["company_pid"]] == s["health_score"]


def test_snapshot_missing_required_column_is_data_error(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"snapshot_date": "2026-06-01", "event": 10}\n', encoding="utf-8")
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_production.yaml"),
                        "--snapshots", str(bad), "--out", str(tmp_path / "o.csv")],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    assert p.returncode == 3
    assert "company_pid" in p.stderr


def test_csv_source_restores_empty_as_missing(tmp_path):
    """CSV 里缺失子项是空串，必须还原成 None，否则会当成「有值但为 0」。

    差别在 renormalize 口径下很明显：空串若被当成 0，
    该子项会占着权重参与重分配（norm=0），分数被压低；
    正确做法是把它排除出可用集合。
    """
    import csv as _csv
    import json
    snaps = [json.loads(l) for l in
             open(os.path.join(DATA, "snapshots_missing.jsonl"), encoding="utf-8")]
    cols = (["company_pid", "snapshot_date", "days_since_active", "health_score"]
            + list(healthscore.SUBITEMS))
    csv_path = str(tmp_path / "m.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for s in snaps:
            row = {c: ("" if s.get(c) is None else s.get(c)) for c in cols}
            w.writerow(row)

    out = str(tmp_path / "o.csv")
    p = subprocess.run([PY, "-m", "cal", "replay-health",
                        "--weights", os.path.join(CONFIGS, "weights_zero_policy.yaml"),
                        "--snapshots", csv_path, "--out", out],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    assert p.returncode == 0, p.stderr
    got = {r["company_pid"]: int(r["score"]) for r in _csv.DictReader(open(out, encoding="utf-8"))}
    bad = [(s["company_pid"], s["health_score"], got[s["company_pid"]])
           for s in snaps if got[s["company_pid"]] != s["health_score"]]
    assert bad == [], bad[:5]

    # renormalize 下更能暴露「空串当 0」：cp-miss-00 正确应为 100
    out2 = str(tmp_path / "o2.csv")
    p2 = subprocess.run([PY, "-m", "cal", "replay-health",
                         "--weights", os.path.join(CONFIGS, "weights_renormalize_policy.yaml"),
                         "--snapshots", csv_path, "--out", out2],
                        cwd=ROOT, capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=600)
    assert p2.returncode == 0, p2.stderr
    got2 = {r["company_pid"]: int(r["score"]) for r in _csv.DictReader(open(out2, encoding="utf-8"))}
    assert got2["cp-miss-00"] == 100, got2["cp-miss-00"]
    assert got2["cp-miss-03"] == 100, got2["cp-miss-03"]
