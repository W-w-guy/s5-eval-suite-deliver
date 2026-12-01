# -*- coding: utf-8 -*-
"""评测：30 条虚构不合格样例的一次修复成功率与失败样例清单（AC4）。

「一次修复成功率」的口径（写死在这里，报告照抄，避免口径随结果变）：
    分母 = 30（全部样例）
    分子 = 仅第 1 次修复（同模型）就把输出修成合格的条数
    注意：分母是全部 30 条，包括「输出根本不是 JSON」的 D 桶。
          这些样例也走同一条修复流程，修不回来就是修不回来。
          把 D 桶排除出分母会让成功率虚高，是自欺欺人。

期望值来自 data/bad_samples_30.jsonl 里手写的 fixable_in_one_repair，
不由被测实现生成。报告里会同时给出「期望」与「实测」，两者不一致时要显式标出，
不允许悄悄抹平。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from gateway import repair as R          # noqa: E402
from gateway.types import GwError, Usage  # noqa: E402

SAMPLES = os.path.join(HERE, "data", "bad_samples_30.jsonl")
DOCS = os.path.join(HERE, "docs")
REPORT = os.path.join(DOCS, "repair_report.md")
CSV_OUT = os.path.join(DOCS, "repair_results.csv")
MESSAGES = [{"role": "system", "content": "你是资源发布助手，只输出符合 Schema 的 JSON。"},
            {"role": "user", "content": "我们有一批面向连锁餐饮门店的数字化收银渠道，想找做供应链的合作方"}]


class ReplayProvider:
    """回放样例里预置的「不合格输出」与「修复后输出」。

    第 1 次调用返回样例的 bad_output；之后返回 fixed_output。
    这样 30 条样例可以离线、确定性地跑完整条管线，不需要任何模型。
    """

    def __init__(self, sample):
        self.sample = sample
        self.calls = 0

    def __call__(self, model, messages):
        self.calls += 1
        text = (self.sample["bad_output"] if self.calls == 1
                else self.sample.get("fixed_output") or self.sample["bad_output"])
        return text, Usage(100, 20, 120, False), model


def run_one(sample):
    prov = ReplayProvider(sample)
    pipe = R.RepairPipeline(prov, primary_model="m-primary",
                            fallback_model="m-backup")
    try:
        out = pipe.run(MESSAGES)
        return {"id": sample["id"], "bucket": sample["bucket"],
                "defect": sample["defect"],
                "expect_fixable": sample["fixable_in_one_repair"],
                "ok": True, "repaired_at_step": out["log"].repaired_at_step,
                "attempts": out["log"].attempts,
                "calls_observed": prov.calls,
                "usage_total": out["log"].usage.total_tokens,
                "error": ""}
    except GwError as e:
        return {"id": sample["id"], "bucket": sample["bucket"],
                "defect": sample["defect"],
                "expect_fixable": sample["fixable_in_one_repair"],
                "ok": False, "repaired_at_step": None,
                "attempts": e.detail["attempts"],
                "calls_observed": prov.calls,
                "usage_total": e.detail["usage"]["total_tokens"],
                "error": (e.detail["errors"][-1] if e.detail.get("errors") else [""])[0]}


def main():
    with open(SAMPLES, encoding="utf-8") as f:
        samples = [json.loads(l) for l in f if l.strip()]
    rows = [run_one(s) for s in samples]

    total = len(rows)
    # 「一次修复成功」= 首次修复就修好，即 repaired_at_step == 1
    fixed_first = sum(1 for r in rows if r["ok"] and r["repaired_at_step"] == 1)
    fixed_by_fallback = sum(1 for r in rows if r["ok"] and r["repaired_at_step"] == 2)
    failed = [r for r in rows if not r["ok"]]
    expected_fixable = sum(1 for r in rows if r["expect_fixable"])

    mismatches = [(r["id"], r["expect_fixable"], r["ok"] and r["repaired_at_step"] == 1)
                  for r in rows
                  if r["expect_fixable"] != (r["ok"] and r["repaired_at_step"] == 1)]

    rate = fixed_first * 100.0 / total
    os.makedirs(DOCS, exist_ok=True)

    # CSV
    with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
        cols = ["id", "bucket", "defect", "expect_fixable", "ok",
                "repaired_at_step", "attempts", "calls_observed",
                "usage_total", "error"]
        f.write(",".join(cols) + "\n")
        for r in rows:
            vals = []
            for c in cols:
                v = r[c]
                if isinstance(v, bool):
                    v = "true" if v else "false"
                s = str(v).replace(",", "，")
                vals.append(s)
            f.write(",".join(vals) + "\n")

    L = []
    L.append("# 修复成功率评测报告")
    L.append("")
    L.append("- 样例：`data/bad_samples_30.jsonl`，30 条虚构不合格输出")
    L.append("- 逐条结果：`docs/repair_results.csv`")
    L.append("- 复跑：`python tools/eval_repair.py`")
    L.append("")
    L.append("## 指标")
    L.append("")
    L.append("口径：分母是全部 30 条（含 10 条「输出不是 JSON」的样例），")
    L.append("分子是仅第 1 次修复（同模型）就修成合格的条数。把结构崩坏的样例")
    L.append("排除出分母会让成功率虚高，这里不这么做。")
    L.append("")
    L.append("| 指标 | 数值 |")
    L.append("|---|---|")
    L.append("| 样例总数 | %d |" % total)
    L.append("| **一次修复成功** | **%d / %d = %.1f%%** |" % (fixed_first, total, rate))
    L.append("| 换备用模型后成功 | %d |" % fixed_by_fallback)
    L.append("| 两步都失败（返回 422） | %d |" % len(failed))
    L.append("| 手写期望「可一次修好」的条数 | %d |" % expected_fixable)
    L.append("")
    L.append("## 分桶统计")
    L.append("")
    L.append("| 桶 | 缺陷类型 | 条数 | 一次修复成功 | 成功率 |")
    L.append("|---|---|---|---|---|")
    bucket_desc = {"A": "字段缺失/多余", "B": "类型/枚举越界",
                   "C": "长度越界", "D": "结构崩坏（非 JSON 等）"}
    for b in ("A", "B", "C", "D"):
        sub = [r for r in rows if r["bucket"] == b]
        if not sub:
            continue
        ok = sum(1 for r in sub if r["ok"] and r["repaired_at_step"] == 1)
        L.append("| %s | %s | %d | %d | %.1f%% |"
                 % (b, bucket_desc.get(b, ""), len(sub), ok, ok * 100.0 / len(sub)))
    L.append("")
    L.append("## 失败样例清单")
    L.append("")
    if failed:
        L.append("| id | 桶 | 缺陷 | 关键词 |")
        L.append("|---|---|---|---|")
        for r in failed:
            L.append("| %s | %s | %s | %s |"
                     % (r["id"], r["bucket"], r["defect"],
                        (r["error"] or "")[:60]))
    else:
        L.append("（无）")
    L.append("")
    L.append("## 期望与实测是否一致")
    L.append("")
    if mismatches:
        L.append("有 %d 条与手写期望不一致，逐条列出（不抹平）：" % len(mismatches))
        L.append("")
        L.append("| id | 手写期望可修好 | 实测一次修好 |")
        L.append("|---|---|---|")
        for sid, exp, got in mismatches:
            L.append("| %s | %s | %s |" % (sid, exp, got))
    else:
        L.append("30 条全部与手写期望一致（期望口径：A/B/C 桶应可一次修好，D 桶不应）。")
    L.append("")
    L.append("## 逐条结果")
    L.append("")
    L.append("| id | 桶 | 缺陷 | 期望可修 | 结果 | 第几步修好 | 调用次数 | 用量 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in rows:
        res = "合格" if r["ok"] else "422"
        step = r["repaired_at_step"] if r["repaired_at_step"] is not None else "-"
        L.append("| %s | %s | %s | %s | %s | %s | %d | %d |"
                 % (r["id"], r["bucket"], r["defect"],
                    "是" if r["expect_fixable"] else "否", res, step,
                    r["attempts"], r["usage_total"]))
    with open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")

    print("一次修复成功 %d/%d = %.1f%%" % (fixed_first, total, rate))
    print("换备用模型成功 %d | 两步失败 %d | 期望可修 %d | 期望/实测不一致 %d"
          % (fixed_by_fallback, len(failed), expected_fixable, len(mismatches)))
    print("REPORT %s" % REPORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
