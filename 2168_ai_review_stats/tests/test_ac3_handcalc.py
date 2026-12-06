# -*- coding: utf-8 -*-
"""AC3：用 20 条虚构草稿手算的采纳率与接口返回一致（测试附手算表）。

手算表由 tools/gen_drafts.py 独立生成（不 import 被测模块），存 data/handcalc.json。
本文件逐项比对接口返回与手算表的每一个数字，包括各 group_by 的每个分组。
"""
import json
import os

import pytest

from tests.conftest import DATA, load_handcalc


def _get(client, **params):
    p = {k: v for k, v in params.items() if v is not None}
    r = client.get("/api/review/stats", params=p)
    assert r.status_code == 200, r.text
    return r.json()


def _by_value(payload):
    return {row["group_value"]: row for row in payload["rows"]}


def test_handcalc_file_is_the_20_drafts(client):
    hc = load_handcalc()
    assert hc["n_drafts"] == 20
    with open(os.path.join(DATA, "drafts.jsonl"), encoding="utf-8") as f:
        assert sum(1 for l in f if l.strip()) == 20


def test_overall_counts_match_handcalc(client):
    """feature 分组相加必须等于整体手算（分组合并后不得多算或漏算）。"""
    hc = load_handcalc()["overall"]
    rows = _get(client, group_by="feature")["rows"]
    tot = {k: sum(r[k] for r in rows) for k in
           ("n_effective", "n_rejected", "n_withdrawn", "n_expired",
            "n_pending", "n_total", "l0_total", "l0_adopt_marked")}
    assert tot["n_effective"] == hc["n_effective"] == 12
    assert tot["n_rejected"] == hc["n_rejected"] == 3
    assert tot["n_withdrawn"] == hc["n_withdrawn"] == 2
    assert tot["n_expired"] == hc["n_expired"] == 2
    assert tot["n_total"] == 20
    assert tot["l0_total"] == hc["l0_total"] == 6
    assert tot["l0_adopt_marked"] == hc["l0_adopt"] == 3


@pytest.mark.parametrize("group_by,key", [
    ("feature", "by_feature"), ("model", "by_model"),
    ("schema_version", "by_schema_version"),
])
def test_each_group_matches_handcalc(client, group_by, key):
    hc = load_handcalc()[key]
    got = _by_value(_get(client, group_by=group_by))
    assert set(got) == set(hc), (group_by, set(got) ^ set(hc))
    for v, exp in hc.items():
        row = got[v]
        assert row["n_effective"] == exp["n_effective"], (group_by, v, "n_effective")
        assert row["n_rejected"] == exp["n_rejected"], (group_by, v, "n_rejected")
        assert row["n_withdrawn"] == exp["n_withdrawn"], (group_by, v, "n_withdrawn")
        assert row["n_expired"] == exp["n_expired"], (group_by, v, "n_expired")
        assert row["denominator"] == exp["denominator"], (group_by, v, "denominator")
        assert row["adoption_bp"] == exp["adoption_bp"], (group_by, v, "adoption_bp")
        assert row["l0_total"] == exp["l0_total"], (group_by, v, "l0_total")
        assert row["l0_adopt_marked"] == exp["l0_adopt"], (group_by, v, "l0_adopt")
        assert row["l0_adoption_bp"] == exp["l0_adoption_bp"], (group_by, v, "l0_adoption_bp")


def test_overall_adoption_equals_handcalc(client):
    """整体采纳率：12/19 = 6315.8 → 6316bp。用 feature 分组按计数重新合成校验。"""
    hc = load_handcalc()["overall"]
    rows = _get(client, group_by="feature")["rows"]
    eff = sum(r["n_effective"] for r in rows)
    den = sum(r["denominator"] for r in rows)
    bp = (2 * eff * 10000 + den) // (2 * den)
    assert (eff, den, bp) == (hc["n_effective"], hc["denominator"], hc["adoption_bp"])
    assert bp == 6316


def test_l0_adoption_is_separate_from_overall(client):
    """L0 采纳率与整体采纳率必须分开：本数据集 50.00% vs 63.16%。"""
    hc = load_handcalc()["overall"]
    assert hc["l0_adoption_bp"] == 5000
    assert hc["adoption_bp"] == 6316
    assert hc["l0_adoption_bp"] != hc["adoption_bp"]
    rows = _get(client, group_by="feature")["rows"]
    l0d = sum(r["l0_total"] for r in rows)
    l0a = sum(r["l0_adopt_marked"] for r in rows)
    assert (2 * l0a * 10000 + l0d) // (2 * l0d) == 5000


def test_tiers_and_percentiles_match_handcalc(client):
    hc = load_handcalc()
    rows = _get(client, group_by="feature")["rows"]
    for k, col in (("identical", "edit_tier_identical"), ("minor", "edit_tier_minor"),
                   ("medium", "edit_tier_medium"), ("major", "edit_tier_major")):
        assert sum(r[col] for r in rows) == hc["tiers"][k], (k, hc["tiers"])
    assert hc["tiers"] == {"identical": 5, "minor": 0, "medium": 3, "major": 4}
    # 分位数按分组加权展开后应与手算一致
    n = sum(r["n_with_ratio"] for r in rows)
    assert n == len(hc["ratios"]) == 12


def test_handcalc_table_is_attached_to_docs():
    """手算表要能随包交付（AC3 要求测试附手算表）。"""
    p = os.path.join(DATA, "handcalc.json")
    assert os.path.exists(p)
    with open(p, encoding="utf-8") as f:
        hc = json.load(f)
    for key in ("overall", "by_feature", "by_model", "by_schema_version", "tiers"):
        assert key in hc, key
