# -*- coding: utf-8 -*-
"""生成 20 条虚构复核草稿 + 手算采纳率表。

★ 本脚本**不 import editmetrics / app.stats_daily**：它自己按 README 公式独立算
  edit_ratio_bp 与采纳率，写进 data/drafts.jsonl 与 data/handcalc.json。
  接口结果要与这份手算表逐项一致，AC3 才算证据。

用法：python tools/gen_drafts.py
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")

# 20 条草稿：日期固定 3 天，feature/model/schema_version/level 各若干
SPEC = [
    # (date, feature, level, model, schema_version, status, adopt_marked, review_minutes,
    #  ai 文本叶子, final 文本叶子)
    ("2026-11-01", "contract_extract", "L1", "m-flash", "v1", "effective", 0, 12, "东区示例贸易", "东区示例贸易"),
    ("2026-11-01", "contract_extract", "L1", "m-flash", "v1", "effective", 0, 8, "示例路 1 号", "示例路 2 号"),
    ("2026-11-01", "contract_extract", "L1", "m-flash", "v1", "rejected", 0, 5, "贸易", "贸易"),
    ("2026-11-01", "contract_extract", "L1", "m-flash", "v1", "withdrawn", 0, None, "制造", "制造"),
    ("2026-11-01", "contract_extract", "L1", "m-flash", "v1", "expired", 0, None, "服务", "服务"),
    ("2026-11-01", "contract_extract", "L2", "m-pro", "v1", "effective", 0, 20, "示例路 1 号东区", "示例路 1 号"),
    ("2026-11-01", "contract_extract", "L2", "m-pro", "v1", "effective", 0, 30, "供应链", "供应链管理"),
    ("2026-11-02", "contract_extract", "L1", "m-flash", "v1", "effective", 0, 6, "示例公司", "示例公司"),
    ("2026-11-02", "contract_extract", "L1", "m-flash", "v1", "rejected", 0, 4, "示例公司", "示例公司"),
    ("2026-11-02", "opportunity_note", "L1", "m-flash", "v2", "effective", 0, 10, "初次约见", "初次约见完成"),
    ("2026-11-02", "opportunity_note", "L1", "m-flash", "v2", "effective", 0, 15, "需求匹配", "需求不匹配"),
    ("2026-11-02", "opportunity_note", "L1", "m-flash", "v2", "withdrawn", 0, None, "预算冻结", "预算冻结"),
    ("2026-11-03", "member_profile", "L0", "m-flash", "v1", "effective", 1, 3, "会员甲", "会员甲"),
    ("2026-11-03", "member_profile", "L0", "m-flash", "v1", "effective", 1, 4, "会员乙", "会员乙（新）"),
    ("2026-11-03", "member_profile", "L0", "m-flash", "v1", "effective", 0, 5, "会员丙", "会员丙"),
    ("2026-11-03", "member_profile", "L0", "m-flash", "v1", "expired", 0, None, "会员丁", "会员丁"),
    ("2026-11-03", "member_profile", "L0", "m-flash", "v1", "rejected", 0, 2, "会员戊", "会员戊"),
    ("2026-11-03", "member_profile", "L0", "m-pro", "v1", "effective", 1, 9, "会员己", "会员己"),
    ("2026-11-03", "member_profile", "L1", "m-pro", "v2", "effective", 0, 25, "东区示例制造", "东区示例制造股份有限公司"),
    ("2026-11-03", "member_profile", "L1", "m-pro", "v2", "pending", 0, None, "待复核内容", "待复核内容"),
]

FIELDS = ("name", "address")


# ---- 独立实现的 Levenshtein 与基点换算（不 import 被测模块）----
def lev(a, b):
    if a == b:
        return 0
    if not a or not b:
        return len(a) or len(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def ratio_bp(ai_text, final_text):
    total = lev(ai_text, final_text)
    if total == 0:
        return 0
    if len(ai_text) == 0:
        return 10000
    bp = (2 * total * 10000 + len(ai_text)) // (2 * len(ai_text))
    return min(bp, 10000)


def tier(bp):
    if bp == 0:
        return "identical"
    if bp <= 1000:
        return "minor"
    if bp <= 3000:
        return "medium"
    return "major"


def build():
    drafts = []
    for i, (date, feat, lvl, model, sv, status, adopt, mins, ai, fin) in enumerate(SPEC, 1):
        ai_obj = {"name": ai}
        fin_obj = {"name": fin}
        drafts.append({
            "id": "draft-%02d" % i,
            "org_id": "org-demo", "site_id": "site-east",
            "feature_code": feat, "review_level": lvl, "model": model,
            "schema_version": sv, "status": status,
            "ai_content": json.dumps(ai_obj, ensure_ascii=False, sort_keys=True),
            "final_content": json.dumps(fin_obj, ensure_ascii=False, sort_keys=True),
            "edit_ratio_bp": ratio_bp(ai, fin) if status == "effective" else None,
            "adopt_marked": adopt,
            "submitted_at": date + "T09:00:00+00:00",
            "reviewed_at": (date + "T10:00:00+00:00") if mins is not None else None,
            "review_minutes": mins,
            "created_at": date + "T09:00:00+00:00",
            "created_by": "u-gen", "updated_at": date + "T09:00:00+00:00",
            "deleted_at": None,
        })
    return drafts


def handcalc(drafts):
    """按 README 公式手算「整体 + 各 group_by」的采纳率。"""
    def bucket(rows):
        n_eff = sum(1 for r in rows if r["status"] == "effective")
        n_rej = sum(1 for r in rows if r["status"] == "rejected")
        n_wd = sum(1 for r in rows if r["status"] == "withdrawn")
        n_exp = sum(1 for r in rows if r["status"] == "expired")
        denom = n_eff + n_rej + n_wd + n_exp
        l0 = [r for r in rows if r["review_level"] == "L0"]
        l0_adopt = sum(1 for r in l0 if r["adopt_marked"])
        return {
            "n_effective": n_eff, "n_rejected": n_rej,
            "n_withdrawn": n_wd, "n_expired": n_exp,
            "denominator": denom,
            "adoption_bp": (2 * n_eff * 10000 + denom) // (2 * denom) if denom else 0,
            "l0_total": len(l0), "l0_adopt": l0_adopt,
            "l0_adoption_bp": (2 * l0_adopt * 10000 + len(l0)) // (2 * len(l0)) if l0 else 0,
        }

    out = {"overall": bucket(drafts), "by_feature": {}, "by_model": {},
           "by_schema_version": {}}
    for key, field in (("by_feature", "feature_code"), ("by_model", "model"),
                       ("by_schema_version", "schema_version")):
        for v in sorted({r[field] for r in drafts}):
            out[key][v] = bucket([r for r in drafts if r[field] == v])

    # 四档数量（只统计 effective）
    tiers = {"identical": 0, "minor": 0, "medium": 0, "major": 0}
    ratios = []
    for r in drafts:
        if r["status"] == "effective":
            t = tier(r["edit_ratio_bp"])
            tiers[t] += 1
            ratios.append(r["edit_ratio_bp"])
    out["tiers"] = tiers
    ratios.sort()
    import math
    out["ratios"] = ratios
    out["p50"] = ratios[max(1, math.ceil(0.5 * len(ratios))) - 1] if ratios else 0
    out["p90"] = ratios[max(1, math.ceil(0.9 * len(ratios))) - 1] if ratios else 0
    out["mean"] = int(round(sum(ratios) / len(ratios))) if ratios else 0
    out["n_drafts"] = len(drafts)
    return out


def main():
    os.makedirs(DATA, exist_ok=True)
    drafts = build()
    with open(os.path.join(DATA, "drafts.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for d in drafts:
            f.write(json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n")
    hc = handcalc(drafts)
    with open(os.path.join(DATA, "handcalc.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(hc, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    print("drafts.jsonl   %d 条" % len(drafts))
    print("handcalc.json  整体采纳率 %.2f%%（%d/%d），L0 %.2f%%（%d/%d）" % (
        hc["overall"]["adoption_bp"] / 100, hc["overall"]["n_effective"],
        hc["overall"]["denominator"], hc["overall"]["l0_adoption_bp"] / 100,
        hc["overall"]["l0_adopt"], hc["overall"]["l0_total"]))
    print("四档:", hc["tiers"], "P50=%d P90=%d mean=%d" % (hc["p50"], hc["p90"], hc["mean"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
