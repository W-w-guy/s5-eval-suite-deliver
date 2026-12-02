# -*- coding: utf-8 -*-
"""本单 18 条 AC 断言。"""
import csv
import os
import re

import engine as E
from kitlib.checks import check

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
RESULT = re.compile(r"结果：期望进入公海日期 \*\*(.+?)\*\* / 起算日 \*\*(.+?)\*\* / 有效跟进 \*\*(\d+)\*\* 条")


def rows():
    return list(csv.DictReader(open(os.path.join(DOCS, "pool_expected.csv"), encoding="utf-8")))


def sections(md):
    out, cur, buf = {}, None, []
    for ln in md.splitlines():
        m = re.match(r"^## (Q\d\d)", ln)
        if m:
            if cur:
                out[cur] = buf
            cur, buf = m.group(1), []
        elif cur:
            buf.append(ln)
    if cur:
        out[cur] = buf
    return {k: "\n".join(v) for k, v in out.items()}


def rp(R, i):
    return [r for r in R if r["example_id"] == i][0]


def main():
    R = rows()
    md = open(os.path.join(DOCS, "pool_rules.md"), encoding="utf-8").read()
    S = sections(md)
    cov = list(csv.DictReader(open(os.path.join(DOCS, "coverage.csv"), encoding="utf-8")))

    # ---- AC1 参数表 ≥9 个，每个有默认值/单位/可调范围 ----
    check("V01 参数表不少于 9 个参数（实测 %d 个）" % len(E.PARAMS), len(E.PARAMS) >= 9,
          "参数 %d 个：%s" % (len(E.PARAMS), [p[1] for p in E.PARAMS][:5]))
    lack = [p[0] for p in E.PARAMS
            if p[2] in (None, "") or p[3] in (None, "") or p[4] in (None, "")]
    check("V02 每个参数都有默认值、单位与可调范围", not lack,
          "缺项 %s" % (lack or "无"))
    from openpyxl import load_workbook
    wb = load_workbook(os.path.join(DOCS, "pool_params.xlsx"))
    ws = wb["参数表"]
    hdr = [c.value for c in ws[1]]
    check("V03 参数模板 xlsx 为 5 列且行数=参数数+表头",
          ws.max_column == 5 and ws.max_row == len(E.PARAMS) + 1,
          "列 %d 行 %d 表头 %s" % (ws.max_column, ws.max_row, hdr))
    check("V04 参数表 Markdown 正文与 xlsx 一致（都列出全部 %d 个参数）" % len(E.PARAMS),
          all(p[1] in md for p in E.PARAMS),
          "Markdown 缺失 %s" % [p[1] for p in E.PARAMS if p[1] not in md] or "无")

    # ---- AC2 状态图 5 状态 + 每线标注条件 ----
    m = re.search(r"```mermaid\n(.*?)```", md, re.S)
    check("V05 含 Mermaid 状态流转图", bool(m), "mermaid 块 %s" % ("存在" if m else "缺失"))
    body = m.group(1) if m else ""
    names = [n for _, n in E.STATES]
    missing = [n for n in names if ('"%s"' % n) not in body]
    check("V06 状态图含本单列出的 5 个状态", not missing and len(names) == 5,
          "状态 %s；缺失 %s" % (names, missing or "无"))
    edges = re.findall(r"^\s+(\w+) --> (\w+) : (.+)$", body, re.M)
    bare = re.findall(r"^\s+(\w+) --> (\w+)\s*$", body, re.M)
    check("V07 每条流转线都标注了条件（不存在无条件边）", len(edges) >= 5 and not bare,
          "带条件边 %d 条，无条件边 %d 条 %s" % (len(edges), len(bare), bare or ""))
    check("V08 状态图的边覆盖全部 5 个状态（每状态至少一条出边或入边）",
          set(sum([[a, b] for a, b, _ in edges], [])) == set(k for k, _ in E.STATES),
          "边涉及状态 %s" % sorted(set(sum([[a, b] for a, b, _ in edges], []))))

    # ---- AC3 8 个示例都有时间轴与期望进入公海日期 ----
    check("V09 示例数量为 8", len(R) == 8 and len(E.CASES) == 8,
          "CSV %d 行 / CASES %d 个" % (len(R), len(E.CASES)))
    check("V10 每个示例都有跟进时间轴与期望进入公海日期",
          all(r["followup_timeline"] and r["expected_public_date"] for r in R),
          "8 例时间轴非空=%d，日期非空=%d"
          % (sum(bool(r["followup_timeline"]) for r in R),
             sum(bool(r["expected_public_date"]) for r in R)))
    bad_md = []
    for r in R:
        mm = RESULT.search(S.get(r["example_id"], ""))
        if not mm:
            bad_md.append(r["example_id"] + ":无结果行")
        elif (mm.group(1), mm.group(2), mm.group(3)) != (
                r["expected_public_date"], r["expected_base_date"], r["expected_valid_count"]):
            bad_md.append("%s:MD≠CSV" % r["example_id"])
    check("V11 每节结果行与 CSV 一致（8 行全比）", not bad_md, "不一致 %s" % (bad_md or "无"))
    mm2 = []
    for r, c in zip(R, E.CASES):
        row = {k: str(v) for k, v in E.row_of(c).items()}
        for k in row:
            if row[k] != r[k]:
                mm2.append("%s.%s(%s≠%s)" % (r["example_id"], k, row[k], r[k]))
                break
    check("V12 引擎重算 8 行与 CSV 全 14 列一致", not mm2, "不一致 %s" % (mm2 or "无"))
    idmap = {cid: [E.case_id(c) for c in E.CASES if cid in E.cats_of(c)] for cid, _ in E.CATS}
    check("V13 8 类情形均至少对应 1 个示例且并集覆盖全部",
          len(idmap) == 8 and all(idmap.values())
          and set(i for v in idmap.values() for i in v) == set(r["example_id"] for r in R),
          "；".join("%s=%d" % (k, len(v)) for k, v in idmap.items()))
    check("V14 情形覆盖对照表为 8 行且每行非空",
          len(cov) == 8 and all(c["example_ids"].strip() for c in cov),
          "行 %d；示例数 %s" % (len(cov), [len(c["example_ids"].split()) for c in cov]))

    # ---- AC4 节假日与删除重算规则写明，且有示例佐证 ----
    check("V15 文档写明节假日计入规则（默认计入、可配置顺延）",
          "节假日是否计入天数" in md and "默认**计入**" in md and "顺延" in md,
          "含『节假日是否计入天数』=%s，含『默认计入』=%s"
          % ("节假日是否计入天数" in md, "默认**计入**" in md))
    check("V16 文档写明跟进记录删除后的重算规则",
          "跟进记录被删除后是否重新计算" in md and "重新计算" in md,
          "含规则标题=%s" % ("跟进记录被删除后是否重新计算" in md))
    q06 = rp(R, "Q06")
    c06 = [c for c in E.CASES if c["id"] == "Q06"][0]
    keep = [dict(f) for f in c06["followups"]]
    for f in keep:
        f.pop("deleted", None)
    no_del = dict(c06, followups=keep)
    pub_del = q06["expected_public_date"]
    pub_keep = E.evaluate(no_del)["public_date"]
    check("V17 删除后重算确实让进入公海日期提前（Q06：删除 %s vs 不删除 %s）"
          % (pub_del, pub_keep), pub_del < pub_keep,
          "删除后 %s；若保留那条被删记录 %s" % (pub_del, pub_keep))
    q07 = rp(R, "Q07")
    both = E.evaluate(dict(c07 := [c for c in E.CASES if c["id"] == "Q07"][0], holiday_counted=True))
    check("V18 节假日不计入使日期顺延（Q07：计入 %s vs 不计入 %s）"
          % (both["public_date"], q07["expected_public_date"]),
          both["public_date"] < q07["expected_public_date"],
          "计入 %s；不计入 %s" % (both["public_date"], q07["expected_public_date"]))
