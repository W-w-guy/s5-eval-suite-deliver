# -*- coding: utf-8 -*-
"""生成 AC1 要求的「测试覆盖报告」：真跑整张矩阵，不靠推导。

为什么要真跑而不是照抄 TRANSITIONS：报告要能作为「每个非法转换确实返回
INVALID_TRANSITION」的证据。若只把表打印出来，那证明的是「表长这样」，
不是「服务这样行为」。所以每个单元都真的调一次 apply，记录实际错误码。

产物：docs/transition_coverage.md（人读）、docs/transition_coverage.csv（机读）。
两份都是确定性的（矩阵与错误码都在代码里写死），所以进 SHA256SUMS。
"""
from __future__ import annotations

import csv
import os
import sys
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

import sqlalchemy as sa  # noqa: E402

from app.errors import ReviewError  # noqa: E402
from app.iam_stub import IamStub  # noqa: E402
from app.service import ReviewStateMachine, build_schema, make_engine  # noqa: E402
from app.states import ACTIONS, COMMENT_REQUIRED, LEVELS, STATES, TRANSITIONS  # noqa: E402

NOW = datetime(2026, 3, 2, 0, 0, 0)
SITE = "site-a"
FEATURE = {"L0": "ai_lead_suggest", "L1": "ai_summary", "L2": "ai_contract_check"}


def _iam():
    s = IamStub()
    s.add("emp-1", ["employee"], [SITE])
    s.add("sup-drafter", ["supervisor"], [SITE])
    s.add("sup-2", ["supervisor"], [SITE])
    s.add("sup-other", ["supervisor"], ["site-b"])
    return s


def _actor(level, state, action):
    if level == "L2" and state == "pending_approval" and action in (
            "approve", "return", "reject"):
        return "sup-2"
    return "emp-1"


def main():
    d = tempfile.mkdtemp(prefix="cov2157_")
    url = "sqlite+pysqlite:///" + os.path.join(d, "c.db").replace(os.sep, "/")
    eng = make_engine(url, connect_args={"timeout": 30})
    build_schema(eng)
    m = ReviewStateMachine(eng, _iam())

    rows = []
    for lv in LEVELS:
        for st in STATES:
            for ac in ACTIONS:
                draft = m.create(org_id="org-1", site_id=SITE, feature_key=FEATURE[lv],
                                 level=lv, content="c", actor_id="emp-1", now=NOW)
                with eng.begin() as conn:
                    conn.execute(sa.text(
                        "UPDATE ai_review_drafts SET level=:l, state=:s, lock_version=1,"
                        " submitted_by='emp-1', pending_since=:p WHERE id=:i"),
                        {"l": lv, "s": st, "p": NOW, "i": draft["draft_id"]})
                legal = (lv, st, ac) in TRANSITIONS
                expected = TRANSITIONS.get((lv, st, ac)) if legal else "INVALID_TRANSITION"
                try:
                    res = m.apply(draft["draft_id"], ac, actor_id=_actor(lv, st, ac),
                                  comment="意见" if (lv, st, ac) in COMMENT_REQUIRED else None,
                                  now=NOW)
                    actual, to_state = "OK", res["to_state"]
                except ReviewError as e:
                    actual, to_state = e.code, "-"
                # 合法边比的是「到达的目标状态」，非法边比的是错误码；
                # 两种判据不能混成一个字符串比较，否则合法边会全部误判为 FAIL。
                if legal:
                    ok = (actual == "OK" and to_state == expected)
                else:
                    ok = (actual == "INVALID_TRANSITION")
                rows.append({"level": lv, "state": st, "action": ac,
                             "legal": "yes" if legal else "no",
                             "expected": expected, "actual": actual,
                             "to_state": to_state,
                             "pass": "PASS" if ok else "FAIL"})
    eng.dispose()

    legal_n = sum(1 for r in rows if r["legal"] == "yes")
    illegal_n = sum(1 for r in rows if r["legal"] == "no")
    bad = [r for r in rows if r["pass"] != "PASS"]

    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    csv_p = os.path.join(HERE, "docs", "transition_coverage.csv")
    with open(csv_p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    md = []
    md.append("# 状态转换覆盖报告（AC1）")
    md.append("")
    md.append("本文件由 `python tools/make_coverage.py` 真跑整张矩阵生成，不是照抄转换表。")
    md.append("")
    md.append("## 汇总")
    md.append("")
    md.append("| 项 | 值 |")
    md.append("|---|---|")
    md.append("| 矩阵维度 | 级别 3 × 状态 8 × 动作 9 |")
    md.append("| 单元总数 | %d |" % len(rows))
    md.append("| 合法转换 | %d |" % legal_n)
    md.append("| 非法转换 | %d |" % illegal_n)
    md.append("| 实际行为与期望不符 | %d |" % len(bad))
    md.append("| 结论 | %s |" % ("全部 PASS（每个非法转换都返回 INVALID_TRANSITION）"
                                  if not bad else "存在 FAIL"))
    md.append("")
    md.append("## 15 条合法转换")
    md.append("")
    md.append("| 级别 | 从 | 动作 | 到 | 实际结果 |")
    md.append("|---|---|---|---|---|")
    for r in rows:
        if r["legal"] == "yes":
            md.append("| %s | %s | %s | %s | %s |" % (r["level"], r["state"], r["action"],
                                                      r["to_state"], r["pass"]))
    md.append("")
    md.append("## 201 个非法单元")
    md.append("")
    md.append("逐单元明细见同目录 `transition_coverage.csv`。下列按 (级别, 状态) 汇总")
    md.append("每个组合下「非法动作数 / 实际返回 INVALID_TRANSITION 数」：")
    md.append("")
    md.append("| 级别 | 状态 | 非法动作数 | 返回 INVALID_TRANSITION |")
    md.append("|---|---|---|---|")
    for lv in LEVELS:
        for st in STATES:
            sub = [r for r in rows if r["level"] == lv and r["state"] == st and r["legal"] == "no"]
            if not sub:
                continue
            ok = sum(1 for r in sub if r["actual"] == "INVALID_TRANSITION")
            md.append("| %s | %s | %d | %d |" % (lv, st, len(sub), ok))
    md.append("")
    md.append("## 合法转换的测试来源")
    md.append("")
    md.append("`tests/test_ac1_transitions.py::test_legal_transition[<级别>.<状态>.<动作>]`")
    md.append("对 15 条边各有一条参数化用例；非法单元由")
    md.append("`test_illegal_transition_returns_invalid_transition[<级别>.<状态>.<动作>]`")
    md.append("逐单元覆盖，并额外断言「被拒后状态与 lock_version 不变、不写动作记录」。")
    md.append("")
    open(os.path.join(HERE, "docs", "transition_coverage.md"), "w",
         encoding="utf-8", newline="\n").write("\n".join(md) + "\n")

    print("RESULT units=%d legal=%d illegal=%d fail=%d" % (len(rows), legal_n, illegal_n, len(bad)))
    for r in bad[:10]:
        print("  FAIL %s/%s/%s expected=%s actual=%s" % (
            r["level"], r["state"], r["action"], r["expected"], r["actual"]))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
