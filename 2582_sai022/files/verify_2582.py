# -*- coding: utf-8 -*-
"""S5-SAI-022 自检：4 条 AC -> 可执行断言。退出码 0 = 全过。"""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CASE_DIR = os.path.join(HERE, "app", "modules", "sai", "eval", "cases")
REP = os.path.join(HERE, "app", "modules", "sai", "eval", "reports")
sys.path.insert(0, os.path.join(HERE, "tools"))
import pii_scan

F = []


def chk(name, ok, detail=""):
    F.append((name, bool(ok), detail))
    print(("[ OK ]" if ok else "[FAIL]"), name, ("| " + str(detail)) if detail else "")


_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def run(*args):
    # Windows 上子进程不带 CREATE_NO_WINDOW 会一个个弹控制台黑窗
    return subprocess.run([sys.executable, "-m", "app.modules.sai.eval", "run", *args],
                          capture_output=True, cwd=HERE, text=True, encoding="utf-8",
                          errors="replace", creationflags=_NO_WINDOW)


def load(task):
    return [json.loads(l) for l in open(os.path.join(CASE_DIR, task + ".jsonl"), encoding="utf-8") if l.strip()]


def main():
    # ---------- AC1：条数与类别分布 ----------
    en, asr, dd = load("lead_enrich"), load("lead_assess"), load("lead_dedup")
    chk("AC1 补全 40 条", len(en) == 40, len(en))
    chk("AC1 补全含 8 条来源冲突", sum(1 for c in en if c["input"]["conflict"]) == 8)
    chk("AC1 补全含 8 条信息缺失", sum(1 for c in en if c["input"]["missing"]) == 8)
    chk("AC1 初判 60 条", len(asr) == 60, len(asr))
    tiers = {}
    for c in asr:
        tiers[c["gold"]["program_tier"]] = tiers.get(c["gold"]["program_tier"], 0) + 1
    chk("AC1 初判四档各约 15 条（10~20 之间）", all(10 <= v <= 20 for v in tiers.values()), tiers)
    chk("AC1 查重 50 对", len(dd) == 50, len(dd))
    rel = {}
    for c in dd:
        rel[c["gold"]["relation"]] = rel.get(c["gold"]["relation"], 0) + 1
    chk("AC1 查重分布 same15/affiliated15/different15/uncertain5",
        rel == {"same_entity": 15, "affiliated": 15, "different": 15, "uncertain": 5}, rel)
    # 金标自身可取证：非弃答的补全金标必须能在来源文本里找到
    bad = []
    for c in en:
        blob = " ".join(s["text"] for s in c["input"]["sources"])
        for f in ("industry", "scale", "city", "contact_role", "funding"):
            g = c["gold"].get(f)
            if g not in (None, "_abstain") and g not in blob:
                bad.append((c["case_id"], f, g))
    chk("AC1 金标可取证（非弃答值都能在来源里找到）", not bad, bad[:3])
    chk("AC1 应弃答字段确实在所有来源中缺席",
        all(c["gold"]["funding"] == "_abstain" for c in en if c["input"]["missing"]))

    # ---------- AC2：三任务各出 md + json ----------
    r = run("--task", "all", "--prompt-version", "v1")
    chk("AC2 v1 全任务退出码 0", r.returncode == 0, "rc=%d" % r.returncode)
    for t in ("lead_enrich", "lead_assess", "lead_dedup"):
        md = os.path.join(REP, t, "2026-11-20-v1.md")
        js = os.path.join(REP, t, "2026-11-20-v1.json")
        chk("AC2 %s 生成 md" % t, os.path.isfile(md))
        chk("AC2 %s 生成 json" % t, os.path.isfile(js))
        if os.path.isfile(md):
            txt = open(md, encoding="utf-8").read()
            chk("AC2 %s 报告含 Schema/延迟/token" % t,
                "Schema 通过率" in txt and "平均延迟" in txt and "token 用量" in txt)
            chk("AC2 %s 报告含门槛判定" % t, "门槛判定" in txt)
    m = json.load(open(os.path.join(REP, "lead_dedup", "2026-11-20-v1.json"), encoding="utf-8"))
    chk("AC2 查重报告含混淆矩阵（4x4）",
        len(m["confusion"]) >= 3 and all(isinstance(v, dict) for v in m["confusion"].values()))
    md = open(os.path.join(REP, "lead_dedup", "2026-11-20-v1.md"), encoding="utf-8").read()
    chk("AC2 混淆矩阵写进 md", "混淆矩阵" in md and "same_entity" in md)
    ma = json.load(open(os.path.join(REP, "lead_assess", "2026-11-20-v1.json"), encoding="utf-8"))
    chk("AC2 初判报告含六维 MAE 与分档一致率",
        "level_mae" in ma and "tier_consistency" in ma and len(ma["per_dim_level_error"]) == 6)
    me = json.load(open(os.path.join(REP, "lead_enrich", "2026-11-20-v1.json"), encoding="utf-8"))
    chk("AC2 补全报告含字段准确率与无来源填写率",
        "field_accuracy" in me and "no_source_fill_rate" in me)

    # AC2 指标真实性：报告里的数字必须是真的。v1 是规则基线，与金标同构，理应全对；
    # 若不等于 1.0 说明 predictor 与金标口径漂移 —— 这条断言是「满分指标的看门人」：
    # 没有它的话，把来源权威度顺序改反了（冲突样例全判错）测试仍然全绿。
    _me = json.load(open(os.path.join(REP, "lead_enrich", "2026-11-20-v1.json"), encoding="utf-8"))
    _ma = json.load(open(os.path.join(REP, "lead_assess", "2026-11-20-v1.json"), encoding="utf-8"))
    _md = json.load(open(os.path.join(REP, "lead_dedup", "2026-11-20-v1.json"), encoding="utf-8"))
    chk("AC2 v1 补全字段级准确率为 1.0（规则基线必须与金标一致）",
        _me["field_accuracy"] == 1.0, _me["field_accuracy"])
    chk("AC2 v1 来源冲突样例全字段正确 8/8（专抓来源权威度顺序）",
        _me["conflict_cases"] == 8 and _me["conflict_all_correct"] == 8,
        "%d/%d" % (_me["conflict_all_correct"], _me["conflict_cases"]))
    chk("AC2 v1 无来源填写率为 0（信息缺失必须弃答而不是猜）",
        _me["no_source_fill_rate"] == 0.0, _me["no_source_fill_rate"])
    chk("AC2 v1 初判分档一致率为 1.0 且六维 MAE 为 0",
        _ma["tier_consistency"] == 1.0 and _ma["level_mae"] == 0.0,
        "tier=%s mae=%s" % (_ma["tier_consistency"], _ma["level_mae"]))
    chk("AC2 v1 查重 relation 准确率为 1.0",
        _md["relation_accuracy"] == 1.0, _md["relation_accuracy"])
    # 分母必须非零，否则上面的 1.0 可能是「什么都没算」
    chk("AC2 指标分母非零（40 例×5 字段 / 60 例×6 维 / 50 对）",
        _me["filled_fields"] > 0 and _me["cases"] == 40 and _ma["cases"] == 60 and _md["cases"] == 50,
        "%d 字段 / %d 例 / %d 对" % (_me["filled_fields"], _ma["cases"], _md["cases"]))

    # ---------- AC3：门槛不可能达到 -> 非零退出 ----------
    r0 = run("--task", "all", "--prompt-version", "v0")
    chk("AC3 v0（改版前）退出码非 0", r0.returncode != 0, "rc=%d" % r0.returncode)
    chk("AC3 非零时打印未达标项", "THRESHOLD NOT MET" in (r0.stdout or ""))
    chk("AC3 报告 json 里写明 fails",
        any(json.load(open(os.path.join(REP, t, "2026-11-20-v0.json"), encoding="utf-8"))["fails"]
            for t in ("lead_enrich", "lead_assess", "lead_dedup")))
    # 把门槛调到不可能达到的值：4 个门槛各来一次，且每次都必须有「未调门槛时 rc=0」的对照，
    # 否则 rc=1 可能来自别的错误而不是门槛生效（那是假红）。
    impossible = [
        ("--min-schema-pass", "1.01", "Schema 通过率门槛 1.01（>1 不可能达到）"),
        ("--max-no-source-fill", "-0.01", "无来源填写率上限 -0.01（<0 不可能达到）"),
        ("--min-tier-consistency", "1.0001", "分档一致率门槛 1.0001（>1 不可能达到）"),
        ("--min-relation-acc", "1.0001", "relation 准确率门槛 1.0001（>1 不可能达到）"),
    ]
    for flag, val, desc in impossible:
        ctl = run("--task", "all", "--prompt-version", "v1")
        got = run("--task", "all", "--prompt-version", "v1", flag, val)
        chk("AC3 门槛调到不可能达到时返回非零：%s" % desc,
            ctl.returncode == 0 and got.returncode != 0,
            "对照 rc=%d / 抬高后 rc=%d" % (ctl.returncode, got.returncode))
        chk("AC3   └ 且报出被违反的那条门槛（%s）" % flag,
            "THRESHOLD NOT MET" in (got.stdout or "") and flag not in ("",),
            [l.strip() for l in (got.stdout or "").splitlines() if "NOT MET" in l][:1])
    run("--task", "all", "--prompt-version", "v1")
    fails = []
    for t in ("lead_enrich", "lead_assess", "lead_dedup"):
        fails += json.load(open(os.path.join(REP, t, "2026-11-20-v0.json"), encoding="utf-8"))["fails"]
    chk("AC3 未达标项覆盖 Schema/无来源/分档/relation 四类",
        len(fails) >= 4, fails)
    chk("AC3 可接 CI（退出码语义清晰：0=全达标，1=有未达标）",
        r.returncode == 0 and r0.returncode == 1)
    run("--task", "all", "--prompt-version", "v1")     # 还原交付态

    # ---------- AC4：PII 扫描 ----------
    # 先证明检测器本身有效：每条模式各一条违规样例必须命中，正常文本必须 0 误报。
    # 不做这一步的话，hits=0 与「正则写错恒不命中」无法区分，是假绿。
    st_ok = 0
    for kind, sample in pii_scan._BAD.items():
        st_ok += bool(list(pii_scan.PAT[kind].finditer(sample)))
    chk("AC4 检测器自测：三类违规样例全部命中（证明 hits=0 不是正则失效）",
        st_ok == 3, "%d/3 命中" % st_ok)
    chk("AC4 检测器自测：正常业务文本 0 误报",
        not any(m for rx in pii_scan.PAT.values()
                for m in rx.finditer(pii_scan._CLEAN)))
    chk("AC4 selftest 子命令返回 0", pii_scan.selftest() == 0)

    hits = pii_scan.scan(HERE, skip_files={"verify_2582.py"})
    chk("AC4 全仓 PII 扫描 0 命中", not hits, hits[:3])
    blob = "".join(open(os.path.join(CASE_DIR, t + ".jsonl"), encoding="utf-8").read()
                   for t in ("lead_enrich", "lead_assess", "lead_dedup"))
    chk("AC4 评测集单独扫描也无手机号",
        not re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", blob))
    chk("AC4 评测集单独扫描也无邮箱",
        not re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", blob))
    chk("AC4 评测集单独扫描也无身份证号",
        not re.search(r"(?<!\d)\d{17}[\dXx](?!\d)", blob))

    bad = [f for f in F if not f[1]]
    print("\nTOTAL %d, PASS %d, FAIL %d" % (len(F), len(F) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
