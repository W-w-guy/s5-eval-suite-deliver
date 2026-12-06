# -*- coding: utf-8 -*-
"""日汇总口径的定向用例（AC3 的补充）。

主手算表（20 条）覆盖面有限，这几条专门造出：
  · 分位数在「最近秩 ceil」与「向下取整」下结果不同
  · P90 与 P95 结果不同
  · 非生效记录即便带 edit_ratio_bp 也不得计入四档
  · 重算两次不产生重复行、且不累加
"""
import json

import pytest

from app import db, stats_daily


def _draft(**kw):
    base = dict(
        id="d-x", org_id="org-demo", site_id="site-east",
        feature_code="f1", review_level="L1", model="m1", schema_version="v1",
        status="effective", ai_content='{"a": "x"}', final_content='{"a": "x"}',
        edit_ratio_bp=0, adopt_marked=0,
        submitted_at="2026-12-01T09:00:00+00:00",
        reviewed_at="2026-12-01T10:00:00+00:00", review_minutes=5,
        created_at="2026-12-01T09:00:00+00:00", created_by="u", updated_at="",
        deleted_at=None,
    )
    base.update(kw)
    return base


def test_p90_is_not_p95_needle():
    """10 个值时：最近秩 P90 取第 9 个，P95 取第 10 个——两者必须不同。"""
    ratios = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    rows = [_draft(id="d%02d" % i, edit_ratio_bp=r) for i, r in enumerate(ratios)]
    agg = stats_daily.aggregate([stats_daily.row_dict(
        type("R", (), r)) for r in rows])
    assert len(agg) == 1
    a = agg[0]
    assert a["n_with_ratio"] == 10
    assert a["edit_ratio_bp_p90"] == 900, a["edit_ratio_bp_p90"]
    assert a["edit_ratio_bp_p50"] == 500
    assert a["edit_ratio_bp_p90"] != 1000    # P95 才会是 1000


def test_percentile_rank_uses_ceil_not_floor():
    """4 个值、p=0.90：ceil(3.6)=4 → 第 4 个；floor(3.6)=3 → 第 3 个。必须取第 4 个。"""
    ratios = [10, 20, 30, 40]
    rows = [_draft(id="e%d" % i, edit_ratio_bp=r) for i, r in enumerate(ratios)]
    a = stats_daily.aggregate([stats_daily.row_dict(type("R", (), r)) for r in rows])[0]
    assert a["edit_ratio_bp_p90"] == 40, a["edit_ratio_bp_p90"]
    # p50 在 4 个值上：ceil(2.0)=2 → 第 2 个
    assert a["edit_ratio_bp_p50"] == 20


def test_non_effective_with_ratio_not_counted_in_tiers():
    """带 edit_ratio_bp 但状态不是 effective 的记录，不得进四档与分位数。"""
    rows = [
        _draft(id="a", status="effective", edit_ratio_bp=0),
        _draft(id="b", status="effective", edit_ratio_bp=500),
        _draft(id="c", status="rejected", edit_ratio_bp=9000),   # 有值但不该计入
        _draft(id="d", status="withdrawn", edit_ratio_bp=9000),
        _draft(id="e", status="expired", edit_ratio_bp=9000),
    ]
    a = stats_daily.aggregate([stats_daily.row_dict(type("R", (), r)) for r in rows])[0]
    assert a["t_identical"] + a["t_minor"] + a["t_medium"] + a["t_major"] == 2
    assert a["t_major"] == 0, "非生效记录不得把 major 撑起来"
    assert a["n_with_ratio"] == 2
    assert a["edit_ratio_bp_p90"] == 500
    assert a["edit_ratio_bp_mean"] == 250


def test_rebuild_is_idempotent():
    """同一批数据重算两次，行数不变、计数不翻倍。

    先把 fixture 灌的 20 条清掉，只留本用例自己造的 3 条，
    否则会读到 8 个分组（fixture 那批），断言变成 8 == 1。
    """
    s = db.get_session()
    try:
        s.query(db.StatsDaily).delete()
        s.query(db.ReviewDraft).delete()
        for i in range(3):
            s.add(db.ReviewDraft(**_draft(id="r%d" % i, edit_ratio_bp=100 * i)))
        s.commit()
        n1 = stats_daily.run_daily(s)
        n2 = stats_daily.run_daily(s)
        assert n1 == n2 == 1
        rows = s.query(db.StatsDaily).all()
        assert len(rows) == 1, "重算必须重建而不是累加"
        assert rows[0].n_total == 3
    finally:
        s.close()


def test_withdrawn_counted_in_denominator_not_effective():
    """撤回必须进分母：3 生效 + 1 撤回 → 75.00%，不是 100%。"""
    rows = [
        _draft(id="a", status="effective"), _draft(id="b", status="effective"),
        _draft(id="c", status="effective"), _draft(id="d", status="withdrawn"),
    ]
    a = stats_daily.aggregate([stats_daily.row_dict(type("R", (), r)) for r in rows])[0]
    assert a["n_effective"] == 3 and a["n_withdrawn"] == 1
    den = a["n_effective"] + a["n_rejected"] + a["n_withdrawn"] + a["n_expired"]
    assert den == 4
    assert (2 * a["n_effective"] * 10000 + den) // (2 * den) == 7500


def test_l0_adoption_uses_l0_total_not_overall():
    """L0 采纳率分母是 L0 总数，不是全部记录数。"""
    rows = [
        _draft(id="a", review_level="L0", adopt_marked=1),
        _draft(id="b", review_level="L0", adopt_marked=0),
        _draft(id="c", review_level="L1", adopt_marked=1),
        _draft(id="d", review_level="L2", adopt_marked=1),
    ]
    a = stats_daily.aggregate([stats_daily.row_dict(type("R", (), r)) for r in rows])[0]
    assert a["n_l0_total"] == 2 and a["n_adopt_marked"] == 1
    assert (2 * 1 * 10000 + 2) // (2 * 2) == 5000      # 50%，不是 3/4=75%
