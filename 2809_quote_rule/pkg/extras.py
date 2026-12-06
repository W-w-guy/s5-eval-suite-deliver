# -*- coding: utf-8 -*-
"""本单特有产物：6 份期望金额 JSON、6 份报价单 PDF、价格规则表 CSV、报价记录。

全部由 pkg/engine.py 与 pkg/quote_service.py 生成，重跑字节一致：
PDF 写入器把 /CreationDate 固定为常量、内容流不压缩、对象顺序固定，
实测同一份输入两次生成的 PDF 字节完全相同（见 verify 的幂等断言）。
"""
import json
import os

import engine as E
import quote_service as QS

RULES_CSV = "data/price_rules_v1.csv"
QUOTES_JSON = "data/quotes.json"


def _dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    return path


def build_rules_rows():
    rows = [["tier", "space_type", "base_monthly_cents", "rule_version"]]
    for t in E.TIERS:
        for s in E.SPACE_TYPES:
            rows.append([t, s, E.BASE[t][s], E.RULE_VERSION])
    rows.append(["", "", "", ""])
    rows.append(["term_months", "term_factor", "", E.RULE_VERSION])
    for m in E.TERMS:
        rows.append([m, str(E.TERM_FACTOR[m]), "", E.RULE_VERSION])
    rows.append(["", "", "", ""])
    rows.append(["pay_method", "pay_factor", "period_months", E.RULE_VERSION])
    for pm in E.PAY_METHODS:
        rows.append([pm, str(E.PAY_FACTOR[pm]), E.PERIOD_MONTHS[pm], E.RULE_VERSION])
    rows.append(["", "", "", ""])
    rows.append(["discount", str(E.QUOTE_DISCOUNT), "valid_days", E.VALID_DAYS])
    return rows


def write_extras(docs_dir):
    root = os.path.dirname(os.path.abspath(docs_dir))
    out = []
    # 价格规则表
    import csv
    p = os.path.join(root, RULES_CSV)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerows(build_rules_rows())
    out.append(p)
    # 6 份期望 JSON + 6 份 PDF + 报价记录
    records = []
    for i, q in enumerate(E.QUOTES, 1):
        req = {"tier": q["tier"], "space_type": q["space_type"], "room_no": q["room_no"],
               "term_months": q["term_months"], "pay_method": q["pay_method"]}
        rec, data = QS.create(req, seq=i)
        rec["quote_id"] = q["id"]
        rec["note"] = q["note"]
        records.append(rec)
        out.append(_dump(os.path.join(root, "data/expected/%s.json" % q["id"].lower()), rec))
        pdfp = os.path.join(root, "data/quotes/%s_%s.pdf" % (q["id"].lower(), rec["quote_no"]))
        os.makedirs(os.path.dirname(pdfp), exist_ok=True)
        with open(pdfp, "wb") as f:
            f.write(data)
        out.append(pdfp)
    out.append(_dump(os.path.join(root, QUOTES_JSON),
                     {"rule_version": E.RULE_VERSION, "records": records}))
    return out
