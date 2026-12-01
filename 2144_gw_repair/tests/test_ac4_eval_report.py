# -*- coding: utf-8 -*-
"""AC4：评测报告给出 30 条样例的一次修复成功率与失败样例清单。

断言分三层：
  1. 报告文件存在，且含「成功率」与「失败样例清单」两个必备段落；
  2. 报告里的数字与测试按同一段代码复算出的数字一致（防两处各写一份）；
  3. 期望与实测不一致时必须显式列出——不允许悄悄抹平。
     「手写期望」与「实测」是两条独立路径，这是本包的核心诚实性主张。
"""
from __future__ import annotations

import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "repair_report.md")
CSV = os.path.join(ROOT, "docs", "repair_results.csv")
SAMPLES = os.path.join(ROOT, "data", "bad_samples_30.jsonl")

sys.path.insert(0, os.path.join(ROOT, "tools"))


def _rows():
    """复算 30 条样例，返回逐条结果。与 tools/eval_repair.py 同源。"""
    from eval_repair import run_one
    with open(SAMPLES, encoding="utf-8") as f:
        samples = [json.loads(l) for l in f if l.strip()]
    return [run_one(s) for s in samples]


def test_report_exists_with_required_sections():
    assert os.path.exists(REPORT), "评测报告未生成"
    txt = open(REPORT, encoding="utf-8").read()
    assert "一次修复成功" in txt
    assert "失败样例清单" in txt
    assert "逐条结果" in txt


def test_report_rate_matches_recomputed():
    """报告里印的成功率必须等于按同源代码复算的结果。"""
    txt = open(REPORT, encoding="utf-8").read()
    m = re.search(r"\*\*一次修复成功\*\* \| \*\*(\d+) / (\d+) = ([\d.]+)%\*\*", txt)
    assert m, "报告里找不到成功率行"
    rows = _rows()
    ok = sum(1 for r in rows if r["ok"] and r["repaired_at_step"] == 1)
    assert int(m.group(1)) == ok, "报告 %s 与复算 %d 不一致" % (m.group(1), ok)
    assert int(m.group(2)) == len(rows) == 30
    assert abs(float(m.group(3)) - ok * 100.0 / len(rows)) < 0.05


def test_rate_is_not_trivially_100_percent():
    """反证：成功率不能是 100%。

    如果 30 条全都能一次修好，这个指标就没有信息量——
    说明样例集没有真正测到「修不回来」的情况。
    """
    rows = _rows()
    ok = sum(1 for r in rows if r["ok"] and r["repaired_at_step"] == 1)
    assert ok < 30, "一次修复成功率 100%%，样例集缺少不可修复的类型"
    assert ok > 0, "一次修复成功率 0%%，修复流程可能根本没生效"


def test_failed_samples_listed_in_report():
    """失败样例必须逐条列在报告里，且与复算一致。"""
    txt = open(REPORT, encoding="utf-8").read()
    rows = _rows()
    failed = [r["id"] for r in rows if not r["ok"]]
    assert failed, "复算结果里没有失败样例，与 test_rate_is_not_trivially_100_percent 矛盾"
    section = txt.split("## 失败样例清单")[1].split("##")[0]
    for sid in failed:
        assert sid in section, "失败样例 %s 没出现在报告清单里" % sid


def test_expectation_mismatch_is_surfaced_not_hidden():
    """期望与实测不一致时，报告必须显式列出；一致时也要有明确说明。

    这条防的是「悄悄抹平」：把不一致的条目从报告里删掉，
    或者把期望值改成实测值，都会让报告看起来完美但失去核对价值。
    """
    txt = open(REPORT, encoding="utf-8").read()
    assert "## 期望与实测是否一致" in txt
    section = txt.split("## 期望与实测是否一致")[1].split("##")[0]
    rows = _rows()
    mism = [r for r in rows
            if r["expect_fixable"] != (r["ok"] and r["repaired_at_step"] == 1)]
    if mism:
        for r in mism:
            assert r["id"] in section, "不一致的样例 %s 没在报告里列出" % r["id"]
    else:
        assert "全部与手写期望一致" in section, "无差异时报告也必须明确说明"


def test_generator_does_not_import_impl():
    """期望值是手写字面量，生成脚本不得 import 被测实现（否则期望=实现，恒一致）。"""
    import ast
    path = os.path.join(ROOT, "tools", "gen_bad_samples.py")
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    banned = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in ("gateway", "tools"):
                    banned.append(a.name)
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in ("gateway", "tools"):
                banned.append(node.module)
    assert not banned, "gen_bad_samples.py 导入了被测实现：%s" % banned


def test_csv_has_30_rows():
    assert os.path.exists(CSV)
    lines = [l for l in open(CSV, encoding="utf-8").read().splitlines() if l.strip()]
    assert len(lines) == 31, "CSV 应为 1 表头 + 30 行，实际 %d" % len(lines)


def test_d_bucket_is_expected_unfixable():
    """D 桶（结构崩坏）在期望里必须标为「修不好」，这是成功率不到 100% 的来源。"""
    with open(SAMPLES, encoding="utf-8") as f:
        samples = [json.loads(l) for l in f if l.strip()]
    d = [s for s in samples if s["bucket"] == "D"]
    assert len(d) == 10
    assert all(s["fixable_in_one_repair"] is False for s in d), (
        "D 桶里有样例被标为可一次修好，与设计意图矛盾")
    abc = [s for s in samples if s["bucket"] in ("A", "B", "C")]
    assert all(s["fixable_in_one_repair"] is True for s in abc)
