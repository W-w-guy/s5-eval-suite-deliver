# -*- coding: utf-8 -*-
"""日汇总任务：把 review_draft 按 (日期, feature_code, review_level, model, schema_version)
聚合成 ai_review_stats_daily。

口径（README 第 3 节）：
  采纳率     = 生效数 ÷ (生效 + 驳回 + 撤回 + 过期)
  L0 采纳率  = 标记 adopt 数 ÷ L0 总数        ← 与上一条分开统计，不混算
  四档数量   仅统计「已生效且算过幅度」的草稿（只有它们才有 edit_ratio_bp）
  P50 / P90  最近秩法：排序后取第 ceil(p×n) 个（1 基），n=0 时记 0
  平均复核耗时 仅统计 reviewed_at 有值且 review_minutes 非空的记录
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy import select

from editmetrics import tier_of

from . import db


def _pct(values, p):
    """最近秩法分位数。values 已排序；空返回 0。"""
    if not values:
        return 0
    k = max(1, math.ceil(p * len(values)))
    return values[min(k, len(values)) - 1]


def _mean_int(values):
    if not values:
        return 0
    return int(round(sum(values) / len(values)))


def _day_of(s):
    return str(s)[:10]


def aggregate(rows):
    """纯函数：把草稿行列表聚合成若干 StatsDaily 记录（便于单测手算）。"""
    groups = {}
    for r in rows:
        key = (_day_of(r["submitted_at"]), r["feature_code"], r["review_level"],
               r["model"], r["schema_version"])
        g = groups.setdefault(key, {
            "n_effective": 0, "n_rejected": 0, "n_withdrawn": 0, "n_expired": 0,
            "n_pending": 0, "n_total": 0, "n_adopt_marked": 0, "n_l0_total": 0,
            "t_identical": 0, "t_minor": 0, "t_medium": 0, "t_major": 0,
            "ratios": [], "minutes": [],
        })
        g["n_total"] += 1
        st = r["status"]
        if st == "effective":
            g["n_effective"] += 1
            if r.get("edit_ratio_bp") is not None:
                bp = int(r["edit_ratio_bp"])
                g["ratios"].append(bp)
                g["t_" + tier_of(bp)] += 1
        elif st == "rejected":
            g["n_rejected"] += 1
        elif st == "withdrawn":
            g["n_withdrawn"] += 1
        elif st == "expired":
            g["n_expired"] += 1
        else:
            g["n_pending"] += 1
        if r["review_level"] == "L0":
            g["n_l0_total"] += 1
            if int(r.get("adopt_marked") or 0):
                g["n_adopt_marked"] += 1
        if r.get("review_minutes") is not None and r.get("reviewed_at"):
            g["minutes"].append(int(r["review_minutes"]))

    out = []
    for key in sorted(groups):
        date, feat, lvl, model, sv = key
        g = groups[key]
        ratios = sorted(g["ratios"])
        out.append({
            "stat_date": date, "feature_code": feat, "review_level": lvl,
            "model": model, "schema_version": sv,
            "n_effective": g["n_effective"], "n_rejected": g["n_rejected"],
            "n_withdrawn": g["n_withdrawn"], "n_expired": g["n_expired"],
            "n_pending": g["n_pending"], "n_total": g["n_total"],
            "n_adopt_marked": g["n_adopt_marked"], "n_l0_total": g["n_l0_total"],
            "t_identical": g["t_identical"], "t_minor": g["t_minor"],
            "t_medium": g["t_medium"], "t_major": g["t_major"],
            "n_with_ratio": len(ratios),
            "edit_ratio_bp_mean": _mean_int(ratios),
            "edit_ratio_bp_p50": _pct(ratios, 0.50),
            "edit_ratio_bp_p90": _pct(ratios, 0.90),
            "avg_review_minutes": _mean_int(g["minutes"]),
        })
    return out


def row_dict(r):
    return {
        "submitted_at": r.submitted_at, "feature_code": r.feature_code,
        "review_level": r.review_level, "model": r.model,
        "schema_version": r.schema_version, "status": r.status,
        "edit_ratio_bp": r.edit_ratio_bp, "adopt_marked": r.adopt_marked,
        "reviewed_at": r.reviewed_at, "review_minutes": r.review_minutes,
    }


def run_daily(session, dates=None, org_id=None, rebuild=True):
    """重算指定日期（默认全部）的日汇总，返回写入行数。"""
    q = select(db.ReviewDraft).where(db.ReviewDraft.deleted_at.is_(None))
    if org_id:
        q = q.where(db.ReviewDraft.org_id == org_id)
    rows = [row_dict(r) for r in session.execute(q).scalars().all()]
    if dates:
        keep = set(dates)
        rows = [r for r in rows if _day_of(r["submitted_at"]) in keep]

    aggs = aggregate(rows)
    if rebuild:
        dq = session.query(db.StatsDaily)
        if dates:
            dq = dq.filter(db.StatsDaily.stat_date.in_(list(dates)))
        if org_id:
            dq = dq.filter(db.StatsDaily.org_id == org_id)
        dq.delete(synchronize_session=False)

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for a in aggs:
        session.add(db.StatsDaily(org_id=org_id or "", created_at=now, updated_at=now, **a))
    session.commit()
    return len(aggs)
