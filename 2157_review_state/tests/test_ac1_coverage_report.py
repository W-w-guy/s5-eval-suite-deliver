# -*- coding: utf-8 -*-
"""AC1：覆盖报告本身必须可核对（本轮补的断言缺口）。

为什么单独一个文件：AC1 原文写的是「测试覆盖报告」。原来的断言只验了
「跑 make_coverage.py 输出 216/15/201」——验的是脚本的 stdout，
而买家打开的是 docs/transition_coverage.csv 与 .md。两者没有任何断言对齐，
于是报告行数少一条、把非法标成合法、Markdown 汇总写错，全部能全绿通过。
2026-12-06 注入 I01/I02/I08 就是这么漏掉的。

这里改成：CSV、Markdown、状态机转换表三方逐项对齐。
"""
from __future__ import annotations

import csv
import os
import re

from app.states import ACTIONS, LEGAL_EDGES, LEVELS, STATES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT, "docs", "transition_coverage.csv")
MD_PATH = os.path.join(ROOT, "docs", "transition_coverage.md")


def _rows():
    with open(CSV_PATH, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_csv_covers_full_matrix():
    """216 = 3 级别 × 8 状态 × 9 动作，一个都不能少。"""
    rows = _rows()
    expect = len(LEVELS) * len(STATES) * len(ACTIONS)
    assert len(rows) == expect == 216, "CSV 应 %d 行（全量矩阵），实际 %d" % (expect, len(rows))
    cells = {(r["level"], r["state"], r["action"]) for r in rows}
    assert len(cells) == expect, "矩阵单元有重复：%d 个唯一单元" % len(cells)


def test_csv_legal_count_matches_state_table():
    """CSV 标为合法的条数必须等于状态机里真实存在的边数（两处同源核对）。"""
    rows = _rows()
    legal = [r for r in rows if r["legal"] == "yes"]
    assert len(legal) == len(LEGAL_EDGES) == 15, (
        "CSV 合法条数 %d，转换表 %d" % (len(legal), len(LEGAL_EDGES)))
    got = {(r["level"], r["state"], r["action"]) for r in legal}
    want = {(lv, st, ac) for (lv, st, ac) in LEGAL_EDGES}
    assert got == want, "CSV 标为合法的单元与转换表不一致：多 %s 少 %s" % (
        sorted(got - want)[:3], sorted(want - got)[:3])


def test_csv_every_row_actually_passed():
    """合法行 actual 写 OK 且 to_state 等于期望目标；非法行 actual 必须是 INVALID_TRANSITION。

    注意两种行的实际值语义不同（合法行记「行为 OK + 落到的状态」，非法行记错误码），
    所以不能笼统断言 actual == expected —— 第一版就是这么写错、把自己写红了。
    """
    rows = _rows()
    legal = [r for r in rows if r["legal"] == "yes"]
    illegal = [r for r in rows if r["legal"] == "no"]
    assert len(legal) == 15 and len(illegal) == 201

    bad_legal = [r for r in legal
                 if r["actual"] != "OK" or r["to_state"] != r["expected"]]
    assert not bad_legal, "合法行异常：%s" % [
        (r["level"], r["state"], r["action"], r["expected"], r["actual"], r["to_state"])
        for r in bad_legal[:3]]

    bad_illegal = [r for r in illegal
                   if r["actual"] != "INVALID_TRANSITION"
                   or r["expected"] != "INVALID_TRANSITION"]
    assert not bad_illegal, "非法行未返回 INVALID_TRANSITION：%s" % [
        (r["level"], r["state"], r["action"], r["actual"]) for r in bad_illegal[:3]]

    assert all(r["pass"] == "PASS" for r in rows), "有行 pass 列不是 PASS"


def test_markdown_summary_matches_csv():
    """Markdown 汇总的四个数字必须与 CSV 实测一致 —— 文档不能自说自话。"""
    txt = open(MD_PATH, encoding="utf-8").read()
    rows = _rows()
    got = {
        "单元总数": len(rows),
        "合法转换": sum(1 for r in rows if r["legal"] == "yes"),
        "非法转换": sum(1 for r in rows if r["legal"] == "no"),
        "实际行为与期望不符": sum(1 for r in rows if r["pass"] != "PASS"),
    }
    for k, v in got.items():
        m = re.search(r"\|\s*%s\s*\|\s*(\d+)\s*\|" % re.escape(k), txt)
        assert m, "Markdown 里找不到汇总项「%s」" % k
        assert int(m.group(1)) == v, "Markdown 写 %s=%s，CSV 实测 %d" % (k, m.group(1), v)


def test_markdown_lists_every_legal_edge():
    """15 条合法边必须逐条列在 Markdown 表里，漏一条就说明报告不完整。"""
    txt = open(MD_PATH, encoding="utf-8").read()
    for (lv, st, ac) in LEGAL_EDGES:
        assert re.search(r"\|\s*%s\s*\|\s*%s\s*\|\s*%s\s*\|" % (lv, st, ac), txt), (
            "Markdown 缺少合法边 %s %s -%s->" % (lv, st, ac))
