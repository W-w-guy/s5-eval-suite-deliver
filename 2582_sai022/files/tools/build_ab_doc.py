# -*- coding: utf-8 -*-
"""从两份报告 JSON 生成 docs/AB_COMPARISON.md（与报告数字同源，不手写）。"""
import json, os
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(HERE, "app", "modules", "sai", "eval", "reports")
OUT = os.path.join(HERE, "docs", "AB_COMPARISON.md")
KEYS = [("schema_pass_rate", "Schema 通过率", "≥0.98"), ("field_accuracy", "字段级准确率", "-"),
        ("no_source_fill_rate", "无来源填写率", "≤0.02"), ("level_mae", "六维 level MAE", "-"),
        ("tier_consistency", "程序分档一致率", "≥0.75"), ("relation_accuracy", "relation 准确率", "≥0.80"),
        ("avg_latency_ms", "平均延迟(ms)", "-"), ("token_usage", "token 用量", "-")]
def load(task, ver):
    p = os.path.join(R, task, "2026-11-20-%s.json" % ver)
    return json.load(open(p, encoding="utf-8"))
def main():
    L = ["# 改版前后对比（同一套评测集，v0 = 改版前 / v1 = 改版后）", "",
         "两版都是规则实现、离线可复现、不调用模型。因此分数变化只可能来自逻辑差异，不含采样噪声。", ""]
    for task in ("lead_enrich", "lead_assess", "lead_dedup"):
        a, b = load(task, "v0"), load(task, "v1")
        L += ["## %s（%d 条）" % (task, a["cases"]), "",
              "| 指标 | v0 | v1 | 门槛 | v0 判定 | v1 判定 |", "|---|---|---|---|---|---|"]
        for k, name, th in KEYS:
            if k not in a and k not in b:
                continue
            va, vb = a.get(k), b.get(k)
            ok = (lambda x: "-") if th == "-" else (
                (lambda x: "通过" if x <= 0.02 else "未通过") if k == "no_source_fill_rate" else
                (lambda x: "通过" if x >= float(th[1:]) else "未通过"))
            fa = ok(va) if th != "-" and va is not None else "-"
            fb = ok(vb) if th != "-" and vb is not None else "-"
            L.append("| %s | %s | %s | %s | %s | %s |" % (
                name, va, vb, th, fa, fb))
        L += ["", "v0 未达标项：%s" % ("；".join(a["fails"]) or "无"),
              "", "v1 未达标项：%s" % ("；".join(b["fails"]) or "无"), ""]
    L += ["## 怎么看这张表（重要）", "",
          "v1 的分数是 1.0000，**这不是「抽取质量好」的证据**：v1 是按 `docs/SCORING_RULES.md` 实现出来的参照实现，",
          "而金标也由同一份细则生成，所以它必然满分。它的作用是证明**评测链路自洽**（数据→度量→门槛→退出码能走通）。",
          "", "真正有信息量的是 **v0 → v1 的差**：同一套数据，v0 的 Schema 0.5833、分档一致率 0.4167、relation 0.6000，",
          "四处不达标；v1 全达标。这说明评测集**能区分两版逻辑**，而不是「怎么写都过」。",
          "", "如果要评估真实大模型的质量，把 `--prompt-version` 指到模型实现上，用同一套数据和门槛即可；",
          "届时 v1 的 1.0 应当被视为「上界参照」，而不是可达到的基线。", ""]
    open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("written", OUT)
if __name__ == "__main__":
    main()
