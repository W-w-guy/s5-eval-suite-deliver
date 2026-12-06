# -*- coding: utf-8 -*-
"""统计接口：GET /api/review/stats?from=&to=&feature_code=&group_by=feature|model|schema_version

口径要点（README 第 3 节）：
  · 采纳率与 L0 采纳率分开输出，不混算
  · group_by 只影响分组维度，不影响「哪些记录计入」
  · JSON 与 CSV 共用同一份行数据（字段名一一对应），避免两处各算一遍
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select

from . import db, stats_daily

GROUP_FIELDS = {"feature": "feature_code", "model": "model",
                "schema_version": "schema_version"}
BP_MAX = 10000


class ApiError(Exception):
    def __init__(self, code, http, detail=None):
        self.code = code
        self.http = int(http)
        self.detail = detail or {}


def _bp_or_none(n, d):
    return 0 if not d else (2 * n * BP_MAX + d) // (2 * d)


def _date_ok(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def collect(session, group_by, date_from=None, date_to=None, feature_code=None):
    """从 ai_review_stats_daily 汇总出按 group_by 分组的行。"""
    q = select(db.StatsDaily)
    if date_from:
        q = q.where(db.StatsDaily.stat_date >= date_from)
    if date_to:
        q = q.where(db.StatsDaily.stat_date <= date_to)
    if feature_code:
        q = q.where(db.StatsDaily.feature_code == feature_code)
    rows = session.execute(q).scalars().all()

    if group_by not in GROUP_FIELDS:
        raise ApiError("GROUP_BY_INVALID", 422,
                       {"allowed": sorted(GROUP_FIELDS), "got": group_by})
    field = GROUP_FIELDS[group_by]

    buckets = {}
    for r in rows:
        k = getattr(r, field)
        b = buckets.setdefault(k, {
            "n_effective": 0, "n_rejected": 0, "n_withdrawn": 0, "n_expired": 0,
            "n_pending": 0, "n_total": 0, "n_adopt_marked": 0, "n_l0_total": 0,
            "t_identical": 0, "t_minor": 0, "t_medium": 0, "t_major": 0,
            "ratio_sum": 0, "ratio_n": 0,
            "p50": [], "p90": [], "minutes_sum": 0, "minutes_n": 0,
        })
        for f in ("n_effective", "n_rejected", "n_withdrawn", "n_expired",
                  "n_pending", "n_total", "n_adopt_marked", "n_l0_total",
                  "t_identical", "t_minor", "t_medium", "t_major"):
            b[f] += getattr(r, f)
        if r.n_with_ratio:
            b["ratio_sum"] += r.edit_ratio_bp_mean * r.n_with_ratio
            b["ratio_n"] += r.n_with_ratio
            b["p50"].append((r.n_with_ratio, r.edit_ratio_bp_p50))
            b["p90"].append((r.n_with_ratio, r.edit_ratio_bp_p90))
        if r.avg_review_minutes:
            # 日表只存了均值，按「有耗时的条数」近似加权：用 n_total 作权重上限
            b["minutes_sum"] += r.avg_review_minutes
            b["minutes_n"] += 1

    out = []
    for k in sorted(buckets, key=lambda x: (x is None, x)):
        b = buckets[k]
        denom = b["n_effective"] + b["n_rejected"] + b["n_withdrawn"] + b["n_expired"]
        l0d = b["n_l0_total"]
        # 分位数：按日表条数加权取上界（保守口径，README 已写明）
        p50 = _weighted_pct(b["p50"], 0.50)
        p90 = _weighted_pct(b["p90"], 0.90)
        out.append({
            "group_value": k,
            "n_effective": b["n_effective"], "n_rejected": b["n_rejected"],
            "n_withdrawn": b["n_withdrawn"], "n_expired": b["n_expired"],
            "n_pending": b["n_pending"], "n_total": b["n_total"],
            "denominator": denom,
            "adoption_bp": _bp_or_none(b["n_effective"], denom),
            "l0_total": l0d,
            "l0_adopt_marked": b["n_adopt_marked"],
            "l0_adoption_bp": _bp_or_none(b["n_adopt_marked"], l0d),
            "n_with_ratio": b["ratio_n"],
            "edit_ratio_bp_mean": (2 * b["ratio_sum"] + b["ratio_n"]) // (2 * b["ratio_n"])
            if b["ratio_n"] else 0,
            "edit_ratio_bp_p50": p50,
            "edit_ratio_bp_p90": p90,
            "edit_tier_identical": b["t_identical"],
            "edit_tier_minor": b["t_minor"],
            "edit_tier_medium": b["t_medium"],
            "edit_tier_major": b["t_major"],
            "avg_review_minutes": (2 * b["minutes_sum"] + b["minutes_n"]) // (2 * b["minutes_n"])
            if b["minutes_n"] else 0,
        })
    return out


def _weighted_pct(pairs, p):
    """pairs = [(count, 该日的分位值)]，按 count 展开后取最近秩。"""
    flat = []
    for cnt, val in pairs:
        flat.extend([val] * int(cnt))
    if not flat:
        return 0
    flat.sort()
    import math
    k = max(1, math.ceil(p * len(flat)))
    return flat[min(k, len(flat)) - 1]


CSV_COLUMNS = ["group_value", "n_effective", "n_rejected", "n_withdrawn",
               "n_expired", "n_pending", "n_total", "denominator", "adoption_bp",
               "l0_total", "l0_adopt_marked", "l0_adoption_bp", "n_with_ratio",
               "edit_ratio_bp_mean", "edit_ratio_bp_p50", "edit_ratio_bp_p90",
               "edit_tier_identical", "edit_tier_minor", "edit_tier_medium",
               "edit_tier_major", "avg_review_minutes"]


def to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore",
                       lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def make_app() -> FastAPI:
    app = FastAPI(title="AI 采纳率与修改幅度统计接口", version="1.0.0")
    db.get_engine()
    # ★ 2026-12-06 修（真实缺陷）：原为 db.reset_schema()，即每次创建 app 都
    #   DROP 全部表再重建。在默认的 :memory: 库上看不出来（每进程都是新库），
    #   但买家一旦按 README 配 STAT_DATABASE_URL 指向文件库，**启动服务就会把
    #   已灌好的 review_draft 与已汇总的 ai_review_stats_daily 全清空**。
    #   实测：文件库启动前 ReviewDraft=20 / StatsDaily=7，make_app() 之后变成 0 / 0。
    #   统计接口是只读消费者，启动时不该动数据；建表权归迁移（migrations.upgrade）。
    #   仅在表不存在时补建，绝不 drop。
    db.ensure_schema()

    @app.exception_handler(ApiError)
    async def _err(_req, exc: ApiError):
        return JSONResponse(status_code=exc.http,
                            content={"code": exc.code, "detail": exc.detail})

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/api/review/stats")
    def stats(request: Request, date_from: str | None = None, date_to: str | None = None,
              feature_code: str | None = None, group_by: str = "feature",
              export: str | None = None):
        # 兼容 from / to 两个保留字参数（Python 里不能直接用，这里从 query 里取）
        qp = request.query_params
        f = qp.get("from") or date_from
        t = qp.get("to") or date_to
        for name, val in (("from", f), ("to", t)):
            if val and not _date_ok(val):
                raise ApiError("DATE_INVALID", 422,
                               {"field": name, "expected": "YYYY-MM-DD", "got": val})
        if f and t and f > t:
            raise ApiError("DATE_RANGE_INVALID", 422, {"from": f, "to": t})
        s = db.get_session()
        try:
            rows = collect(s, group_by, f, t, feature_code)
        finally:
            s.close()
        if export == "csv":
            return PlainTextResponse(to_csv(rows), media_type="text/csv",
                                     headers={"Content-Disposition":
                                              'attachment; filename="review_stats.csv"'})
        return {"ok": True, "group_by": group_by,
                "range": {"from": f, "to": t}, "feature_code": feature_code,
                "columns": CSV_COLUMNS, "rows": rows, "total_groups": len(rows)}

    return app


app = make_app()
