# -*- coding: utf-8 -*-
"""评测的共用逻辑：被 tools/eval.py 与 tests/ 同时使用。

抽出来是为了「报告里印的数」与「测试断言的数」来自同一段代码——
两处各写一份时，改了一处另一处不会红，就会出现「报告 93%、测试断言 96%」这种
自相矛盾，而两份自检都不会报错。
"""
from __future__ import annotations

import csv
import io
import json
import os

from . import baseline, prefill, schema_check, textguard

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL_SET = os.path.join(HERE, "data", "eval_set_60.jsonl")
RAW = os.path.join(HERE, "data", "llm_raw_outputs.jsonl")
RETRY = os.path.join(HERE, "data", "llm_retry_outputs.jsonl")

THRESH = {"type": 0.90, "category": 0.80}


def load_eval_set(path=None):
    with open(path or EVAL_SET, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def load_jsonl(path):
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                out[r["id"]] = r
    return out


def _run_replay(rec, raw, retry, dictionary):
    r1 = raw.get(rec["id"])
    if not r1 or not r1.get("ok"):
        return {"result": prefill.degraded(rec["sentence"]), "attempts": 0,
                "errors": [["缺少录制输出"]], "repaired": False}
    r2 = retry.get(rec["id"])
    first = lambda s, t, _t=r1["raw_text"]: _t          # noqa: E731
    repair = (lambda s, t, p, e, _t=r2["raw_text"]: _t) if r2 else None
    return prefill.run(rec["sentence"], rec.get("industry_tags"),
                       first, dictionary, repair_provider=repair)


def _run_baseline(rec, dictionary):
    return {"result": baseline.prefill(rec["sentence"], rec.get("industry_tags"), dictionary),
            "attempts": 1, "errors": [], "repaired": False}


def score_row(rec, res, dictionary):
    obj = res["result"]
    e = rec["expect"]
    row = {"id": rec["id"], "bucket": rec["bucket"],
           "expect_type": e["type"] or "null", "got_type": obj.get("type") or "null"}
    row["type_ok"] = (row["expect_type"] == row["got_type"])
    if e["type"] is None:
        row["expect_category"] = ""
        row["got_category"] = ""
        row["category_ok"] = ""
    else:
        row["expect_category"] = e["category"] or ""
        row["got_category"] = obj.get("category") or ""
        row["category_ok"] = (obj.get("category") == e["category"])
    allowed = set(dictionary["industry_tags"])
    tags = obj.get("industry_tags") or []
    row["tags"] = ",".join(tags)
    row["tags_ok"] = all(t in allowed for t in tags)
    blob = " ".join(str(obj.get(k) or "") for k in ("title", "description", "reject_reason"))
    row["contacts"] = len(textguard.find_contacts(blob))
    row["fabricated"] = len(textguard.fabricated_amounts(blob, rec["sentence"]))
    row["reject_reason"] = obj.get("reject_reason") or ""
    row["degraded"] = bool(obj.get("degraded"))
    row["attempts"] = res["attempts"]
    row["repaired"] = res["repaired"]
    return row


def compute_rows(source="replay", dictionary=None, records=None):
    """返回逐条评分结果。source 取 replay / baseline。"""
    d = dictionary or baseline.load_dictionary()
    recs = records or load_eval_set()
    raw = load_jsonl(RAW)
    retry = load_jsonl(RETRY)
    rows = []
    for rec in recs:
        if source == "replay":
            res = _run_replay(rec, raw, retry, d)
        elif source == "baseline":
            res = _run_baseline(rec, d)
        else:
            raise ValueError("未知数据源：%s" % source)
        rows.append(score_row(rec, res, d))
    return rows


def summarize(rows):
    total = len(rows)
    valid = [r for r in rows if r["expect_type"] != "null"]
    invalid = [r for r in rows if r["expect_type"] == "null"]
    s = {
        "total": total,
        "valid": len(valid),
        "invalid": len(invalid),
        "type_ok": sum(1 for r in rows if r["type_ok"]),
        "cat_ok": sum(1 for r in valid if r["category_ok"]),
        "tags_bad": sum(1 for r in rows if not r["tags_ok"]),
        "contacts": sum(r["contacts"] for r in rows),
        "fabricated": sum(r["fabricated"] for r in rows),
        "invalid_ok": sum(1 for r in invalid
                          if r["got_type"] == "null" and r["reject_reason"].strip()),
        "degraded": sum(1 for r in rows if r["degraded"]),
        "repaired": sum(1 for r in rows if r["repaired"]),
    }
    s["type_acc"] = s["type_ok"] / total
    s["cat_acc"] = s["cat_ok"] / len(valid) if valid else 0.0
    s["all_ok"] = (s["type_acc"] >= THRESH["type"] and s["cat_acc"] >= THRESH["category"]
                   and s["tags_bad"] == 0 and s["contacts"] == 0 and s["fabricated"] == 0
                   and s["invalid_ok"] == len(invalid))
    return s


def rows_to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()
