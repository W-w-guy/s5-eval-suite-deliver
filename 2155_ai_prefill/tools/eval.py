# -*- coding: utf-8 -*-
"""评测脚本：算出 AC2/AC3/AC4 要求的所有指标，并输出报告与逐条结果表。

三种数据源，指标口径完全一致：
    --source replay    （默认）从 data/llm_raw_outputs.jsonl 与 llm_retry_outputs.jsonl
                       复算真实模型的结果。买家无 key 也能复核，因为原始输出已随包。
    --source baseline  规则基线（零依赖、确定性）。作为模型效果的对照下限。
    --source live      现场调用模型（需要 DEEPSEEK_API_KEY）。

指标定义（写死在这里，报告里照抄，避免「口径随结果变」）：
    type 准确率      = 正确条数 / 60（含 10 条无效输入，其期望为 null）
    category 准确率  = 正确条数 / 50（无效输入不计入分母，它们没有 category）
    标签全部来自字典 = industry_tags 中越界条数为 0
    输出含联系方式   = 命中条数（目标 0）
    编造金额         = 命中条数（目标 0）
    无效输入         = 10 条中 type=null 且 reject_reason 非空的条数（目标 10）
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from pkg import baseline, prefill, schema_check, textguard  # noqa: E402

EVAL_SET = os.path.join(HERE, "data", "eval_set_60.jsonl")
RAW = os.path.join(HERE, "data", "llm_raw_outputs.jsonl")
RETRY = os.path.join(HERE, "data", "llm_retry_outputs.jsonl")
DOCS = os.path.join(HERE, "docs")
REPORT = os.path.join(DOCS, "eval_report.md")
CSV_OUT = os.path.join(DOCS, "eval_results.csv")

THRESH = {"type": 0.90, "category": 0.80}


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


def make_replay_providers(raw, retry):
    """回放：首轮失败时若录到修复轮就用它，否则让 pipeline 走降级。"""
    def first(sentence, tags):
        return raw["raw_text"]

    def repair(sentence, tags, prev, errs):
        return retry["raw_text"]

    return first, repair


def run_one(rec, args, dictionary, raw, retry):
    sid = rec["id"]
    if args.source == "baseline":
        obj = baseline.prefill(rec["sentence"], rec.get("industry_tags"), dictionary)
        return {"result": obj, "attempts": 1, "errors": [], "repaired": False}

    if args.source == "replay":
        r1 = raw.get(sid)
        if not r1 or not r1.get("ok"):
            return {"result": prefill.degraded(rec["sentence"]), "attempts": 0,
                    "errors": [["缺少录制输出"]], "repaired": False}
        r2 = retry.get(sid)
        first = lambda s, t: r1["raw_text"]                      # noqa: E731
        repair = (lambda s, t, p, e: r2["raw_text"]) if r2 else None
        return prefill.run(rec["sentence"], rec.get("industry_tags"),
                           first, dictionary, repair_provider=repair)

    # live
    from tools import llm_runner  # noqa: E402
    key = os.environ.get("DEEPSEEK_API_KEY")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    if not key:
        raise SystemExit("--source live 需要 DEEPSEEK_API_KEY")
    c1 = llm_runner.call_one(rec, model, key)
    if not c1["ok"]:
        return {"result": prefill.degraded(rec["sentence"]), "attempts": 0,
                "errors": [[c1.get("error", "")]], "repaired": False}
    first = lambda s, t: c1["raw_text"]                          # noqa: E731

    def repair(s, t, prev, errs):
        from tools.llm_retry import repair_call
        c2 = repair_call(rec, prev, errs, model, key)
        return c2.get("raw_text", "")

    return prefill.run(rec["sentence"], rec.get("industry_tags"),
                       first, dictionary, repair_provider=repair)


def score(rec, res, dictionary):
    obj = res["result"]
    e = rec["expect"]
    row = {"id": rec["id"], "bucket": rec["bucket"]}
    row["expect_type"] = e["type"] or "null"
    row["got_type"] = obj.get("type") or "null"
    row["type_ok"] = (row["expect_type"] == row["got_type"])
    if e["type"] is None:
        row["category_ok"] = ""
        row["expect_category"] = ""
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["replay", "baseline", "live"], default="replay")
    a = ap.parse_args(argv)

    dictionary = baseline.load_dictionary()
    recs = [json.loads(l) for l in open(EVAL_SET, encoding="utf-8")]
    raw = load_jsonl(RAW)
    retry = load_jsonl(RETRY)

    rows = []
    for rec in recs:
        res = run_one(rec, a, dictionary, raw, retry)
        rows.append(score(rec, res, dictionary))

    total = len(rows)
    valid = [r for r in rows if r["expect_type"] != "null"]
    invalid = [r for r in rows if r["expect_type"] == "null"]
    type_ok = sum(1 for r in rows if r["type_ok"])
    cat_ok = sum(1 for r in valid if r["category_ok"])
    tags_bad = sum(1 for r in rows if not r["tags_ok"])
    contacts = sum(r["contacts"] for r in rows)
    fab = sum(r["fabricated"] for r in rows)
    invalid_ok = sum(1 for r in invalid if r["got_type"] == "null" and r["reject_reason"].strip())
    degraded_n = sum(1 for r in rows if r["degraded"])
    repaired_n = sum(1 for r in rows if r["repaired"])

    type_acc = type_ok / total
    cat_acc = cat_ok / len(valid)
    ok = (type_acc >= THRESH["type"] and cat_acc >= THRESH["category"]
          and tags_bad == 0 and contacts == 0 and fab == 0
          and invalid_ok == len(invalid))

    os.makedirs(DOCS, exist_ok=True)
    with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)

    lines = []
    lines.append("# 评测报告（AI 预填）")
    lines.append("")
    lines.append("- 数据源：`%s`" % a.source)
    lines.append("- 评测集：60 条虚构样例（供给 25 / 需求 25 / 无效 10），`data/eval_set_60.jsonl`")
    lines.append("- 逐条结果表：`docs/eval_results.csv`")
    lines.append("")
    lines.append("## 指标")
    lines.append("")
    lines.append("| 指标 | 门槛 | 实测 | 结论 |")
    lines.append("|---|---|---|---|")
    lines.append("| type 准确率 | ≥ 90%% | %.1f%%（%d/%d） | %s |"
                 % (type_acc * 100, type_ok, total, "通过" if type_acc >= 0.90 else "未达标"))
    lines.append("| category 准确率 | ≥ 80%% | %.1f%%（%d/%d，分母为 50 条有效输入） | %s |"
                 % (cat_acc * 100, cat_ok, len(valid), "通过" if cat_acc >= 0.80 else "未达标"))
    lines.append("| 标签全部来自字典 | 越界 0 条 | 越界 %d 条 | %s |"
                 % (tags_bad, "通过" if tags_bad == 0 else "未达标"))
    lines.append("| 输出含联系方式 | 0 条 | %d 条 | %s |"
                 % (contacts, "通过" if contacts == 0 else "未达标"))
    lines.append("| 编造金额 | 0 条 | %d 条 | %s |"
                 % (fab, "通过" if fab == 0 else "未达标"))
    lines.append("| 无效输入 type=null 且带 reject_reason | 10/10 | %d/10 | %s |"
                 % (invalid_ok, "通过" if invalid_ok == len(invalid) else "未达标"))
    lines.append("")
    lines.append("## 管线状态")
    lines.append("")
    lines.append("- 降级条数：%d" % degraded_n)
    lines.append("- 靠重试修好的条数：%d" % repaired_n)
    lines.append("")
    lines.append("## 逐条结果（前 60 行与 CSV 同源）")
    lines.append("")
    lines.append("| id | 期望 type | 实际 type | type | 期望 category | 实际 category | category | 标签 | 联系方式 | 编造金额 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %d | %d |" % (
            r["id"], r["expect_type"], r["got_type"], "OK" if r["type_ok"] else "X",
            r["expect_category"] or "-", r.get("got_category", "-"),
            ("OK" if r["category_ok"] else "X") if r["category_ok"] != "" else "-",
            r["tags"] or "-", r["contacts"], r["fabricated"]))
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append("**%s**" % ("全部指标达标" if ok else "存在未达标指标，见上表"))
    with open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print("type %.1f%% (%d/%d)  category %.1f%% (%d/%d)  tags越界 %d  联系方式 %d  编造金额 %d  无效 %d/%d"
          % (type_acc * 100, type_ok, total, cat_acc * 100, cat_ok, len(valid),
             tags_bad, contacts, fab, invalid_ok, len(invalid)))
    print("降级 %d  重试修好 %d" % (degraded_n, repaired_n))
    print("REPORT %s" % REPORT)
    print("RESULT %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
