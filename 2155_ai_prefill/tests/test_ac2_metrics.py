# -*- coding: utf-8 -*-
"""AC2：评测报告显示 type 准确率 ≥ 90%、category 准确率 ≥ 80%，并附逐条结果表。

本文件的关键不是「断言通过」，而是**证明这个指标确实会随实现变坏而下降**。
满分指标若不带能打破它的开关，就只是恒真的装饰。
"""
from __future__ import annotations

import os
import re

from pkg import baseline, eval_helpers, prefill

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "eval_report.md")


def test_metrics_meet_thresholds(replay_rows):
    s = eval_helpers.summarize(replay_rows)
    assert s["type_acc"] >= 0.90, "type 准确率 %.1f%% 低于 90%%" % (s["type_acc"] * 100)
    assert s["cat_acc"] >= 0.80, "category 准确率 %.1f%% 低于 80%%" % (s["cat_acc"] * 100)


def test_per_item_table_present(replay_rows):
    """AC2 要求「附逐条结果表」：报告里必须有 60 行明细，且与计算同源。"""
    assert os.path.exists(REPORT), "评测报告未生成"
    txt = open(REPORT, encoding="utf-8").read()
    rows = re.findall(r"^\| ([SDX]\d{2}) \|", txt, re.M)
    assert len(rows) == 60, "报告里的逐条行数为 %d，应为 60" % len(rows)
    assert set(rows) == {r["id"] for r in replay_rows}, "报告明细与计算结果的 id 集合不一致"


def test_report_numbers_equal_computed(dictionary, records):
    """报告里印的数字必须等于按报告自称的数据源复算出来的数字。

    比的是「报告 vs 同源复算」，不是「报告 vs 我认定的源」——
    否则报告用 baseline 生成、测试却拿 replay 比，会得出一堆假失败。
    """
    txt = open(REPORT, encoding="utf-8").read()
    m_src = re.search(r"数据源：`(\w+)`", txt)
    assert m_src, "报告里没有标明数据源"
    src = m_src.group(1)
    assert src in ("replay", "baseline"), "报告数据源非法：%s" % src
    s = eval_helpers.summarize(eval_helpers.compute_rows(src, dictionary, records))
    m = re.search(r"\| type 准确率 \|.*?\| ([\d.]+)%", txt)
    assert m, "报告里找不到 type 准确率行"
    assert abs(float(m.group(1)) - round(s["type_acc"] * 100, 1)) < 0.05, (
        "报告 %s%% 与按 %s 复算的 %.1f%% 不一致" % (m.group(1), src, s["type_acc"] * 100))


def test_delivered_report_uses_replay_source():
    """交付的报告必须以真实模型回放为数据源，不能用规则基线冒充模型效果。"""
    txt = open(REPORT, encoding="utf-8").read()
    m = re.search(r"数据源：`(\w+)`", txt)
    assert m and m.group(1) == "replay", "交付报告的数据源应为 replay，实际 %s" % (
        m.group(1) if m else "未标注")


def test_metric_drops_when_type_classifier_breaks(monkeypatch, dictionary, records):
    """反证一：把 type 判定改成恒 supply，准确率必须掉到阈值以下。"""
    monkeypatch.setattr(baseline, "classify_type", lambda s: "supply")
    rows = eval_helpers.compute_rows("baseline", dictionary, records)
    s = eval_helpers.summarize(rows)
    assert s["type_acc"] < 0.90, (
        "关掉 type 判定后准确率仍有 %.1f%%，说明这个指标没有真的在测东西"
        % (s["type_acc"] * 100))


def test_metric_drops_when_category_classifier_breaks(monkeypatch, dictionary, records):
    """反证二：把分类判定改成单一类，category 准确率必须掉到 80% 以下。"""
    monkeypatch.setattr(baseline, "classify_category", lambda s: "professional_service")
    rows = eval_helpers.compute_rows("baseline", dictionary, records)
    s = eval_helpers.summarize(rows)
    assert s["cat_acc"] < 0.80, (
        "关掉分类判定后准确率仍有 %.1f%%" % (s["cat_acc"] * 100))


def test_expectations_are_handwritten_not_derived():
    """期望值必须是手写字面量，生成脚本不得 import 被测实现。

    这条防的是「用实现算出期望值」——那样指标恒为 100%，等于没测。

    实现说明：必须用 AST 解析导入语句，不能用字符串包含判断。
    文档字符串里写着「刻意不 import pkg」这句话本身就会命中子串搜索，
    于是检查把注释当成了违规 —— 字符串搜索在这里必然自伤。
    """
    import ast

    path = os.path.join(ROOT, "tools", "gen_eval_set.py")
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    banned = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in ("pkg", "tools"):
                    banned.append(a.name)
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in ("pkg", "tools"):
                banned.append(node.module)
    assert not banned, "gen_eval_set.py 导入了被测实现：%s（期望值不再独立）" % banned


# --- 规则基线本身也是交付件，必须有质量断言 -------------------------------
def test_baseline_meets_thresholds(baseline_rows):
    """规则基线是「无 key 时的可用实现」，它的质量必须单独被断言。

    为什么单独写：主指标走 replay（真实模型录制），完全不经过 baseline。
    若不给 baseline 自己的质量断言，把 classify_type / classify_category
    / detect_invalid 全改坏也不会有任何测试变红 —— 变异 M05/M06/M07 就是这样漏抓的。
    """
    s = eval_helpers.summarize(baseline_rows)
    assert s["type_acc"] >= 0.90, "基线 type 准确率 %.1f%% 低于 90%%" % (s["type_acc"] * 100)
    assert s["cat_acc"] >= 0.80, "基线 category 准确率 %.1f%% 低于 80%%" % (s["cat_acc"] * 100)
    assert s["invalid_ok"] == 10, "基线只有 %d/10 条无效输入判对" % s["invalid_ok"]


# --- 重试与降级的真实行为（不依赖录制数据）--------------------------------
def test_retry_path_actually_repairs(dictionary):
    """首轮不合格、次轮合格时，管线应调用 2 次且返回合格结果。"""
    import json as _json
    from pkg import schema_check

    good = {"type": "supply", "category": "supply_chain", "title": "餐饮渠道",
            "description": "x" * 200, "industry_tags": ["餐饮"],
            "expire_days": 30, "confidence": 0.8, "missing_fields": []}
    bad = dict(good, description="太短")
    calls = []

    def first(s, t):
        calls.append(1)
        return _json.dumps(bad, ensure_ascii=False)

    def repair(s, t, prev, errs):
        calls.append(2)
        assert errs, "修复轮必须拿到首轮的错误列表"
        return _json.dumps(good, ensure_ascii=False)

    out = prefill.run("我们有一批餐饮渠道", ["餐饮"], first, dictionary,
                      repair_provider=repair)
    assert out["attempts"] == 2, "应调用 2 次，实际 %d" % out["attempts"]
    assert out["repaired"] is True
    assert out["result"].get("degraded") is not True
    assert schema_check.validate(out["result"])[0] is True


def test_fallback_when_retry_also_fails(dictionary):
    """两轮都不合格时必须降级，且降级结果只有 title（= 输入前 30 字）。"""
    bad_text = '{"type": "supply"}'

    out = prefill.run("一句话输入" * 10, [], lambda s, t: bad_text, dictionary,
                      repair_provider=lambda s, t, p, e: bad_text)
    res = out["result"]
    assert res["degraded"] is True
    assert res["title"] == ("一句话输入" * 10)[:30]
    assert res["type"] is None
    assert len(out["errors"]) == 2, "应记录两轮错误，实际 %d" % len(out["errors"])


def test_no_retry_when_first_round_valid(dictionary):
    """首轮就合格时不得发生第二次调用——否则等于白烧一次额度。"""
    import json as _json
    good = {"type": "demand", "category": "supply_chain", "title": "找冷链",
            "description": "x" * 200, "industry_tags": ["冷链"],
            "expire_days": 30, "confidence": 0.8, "missing_fields": []}
    calls = []

    def first(s, t):
        calls.append(1)
        return _json.dumps(good, ensure_ascii=False)

    def repair(s, t, p, e):
        calls.append(2)
        return _json.dumps(good, ensure_ascii=False)

    out = prefill.run("在找冷链配送", ["冷链"], first, dictionary, repair_provider=repair)
    assert out["attempts"] == 1
    assert len(calls) == 1, "首轮合格却调用了 %d 次" % len(calls)


# --- 重试路径在交付的那次评测里确实被走到过 -------------------------------
def test_delivered_run_exercised_retry(replay_rows):
    """录制回放里应至少有一条是靠重试修好的。

    这条同时守住另一类退化：若把 schema 的描述下限放宽到 0，
    首轮就全合格，重试路径永远不被走到，而「0 降级」看起来反而更好看。
    重试路径没被走过，等于这条管线没被验证过。
    """
    s = eval_helpers.summarize(replay_rows)
    assert s["repaired"] >= 1, "本次评测没有任何一条走过重试路径，重试逻辑未被验证"
