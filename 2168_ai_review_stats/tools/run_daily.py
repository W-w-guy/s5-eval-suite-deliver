# -*- coding: utf-8 -*-
"""跑一次日汇总（读 data/drafts.jsonl 灌库后汇总到 ai_review_stats_daily）。

用法：python tools/run_daily.py [--rebuild]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from app import db, stats_daily  # noqa: E402
from migrations import upgrade  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", nargs="*", default=None, help="只重算这些日期")
    a = ap.parse_args(argv)
    db.reset_schema()
    upgrade()
    s = db.get_session()
    try:
        with open(os.path.join(HERE, "data", "drafts.jsonl"), encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    s.add(db.ReviewDraft(**json.loads(line)))
        s.commit()
        n = stats_daily.run_daily(s, dates=a.dates)
        rows = s.query(db.StatsDaily).all()
        print("写入 ai_review_stats_daily  %d 行" % n)
        print("%-12s %-18s %-4s %-8s %-6s %6s %6s %6s" % (
            "date", "feature", "lvl", "model", "sv", "tot", "eff", "p90"))
        for r in sorted(rows, key=lambda x: (x.stat_date, x.feature_code,
                                             x.review_level, x.model)):
            print("%-12s %-18s %-4s %-8s %-6s %6d %6d %6d" % (
                r.stat_date, r.feature_code, r.review_level, r.model,
                r.schema_version, r.n_total, r.n_effective, r.edit_ratio_bp_p90))
    finally:
        s.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
