# 状态转换覆盖报告（AC1）

本文件由 `python tools/make_coverage.py` 真跑整张矩阵生成，不是照抄转换表。

## 汇总

| 项 | 值 |
|---|---|
| 矩阵维度 | 级别 3 × 状态 8 × 动作 9 |
| 单元总数 | 216 |
| 合法转换 | 15 |
| 非法转换 | 201 |
| 实际行为与期望不符 | 0 |
| 结论 | 全部 PASS（每个非法转换都返回 INVALID_TRANSITION） |

## 15 条合法转换

| 级别 | 从 | 动作 | 到 | 实际结果 |
|---|---|---|---|---|
| L0 | reference | adopt | adopted | PASS |
| L1 | pending_review | confirm | effective | PASS |
| L1 | pending_review | edit | pending_review | PASS |
| L1 | pending_review | reject | rejected | PASS |
| L1 | pending_review | withdraw | withdrawn | PASS |
| L1 | pending_review | expire | expired | PASS |
| L2 | pending_review | edit | pending_review | PASS |
| L2 | pending_review | reject | rejected | PASS |
| L2 | pending_review | withdraw | withdrawn | PASS |
| L2 | pending_review | submit_for_approval | pending_approval | PASS |
| L2 | pending_review | expire | expired | PASS |
| L2 | pending_approval | reject | rejected | PASS |
| L2 | pending_approval | approve | effective | PASS |
| L2 | pending_approval | return | pending_review | PASS |
| L2 | pending_approval | expire | expired | PASS |

## 201 个非法单元

逐单元明细见同目录 `transition_coverage.csv`。下列按 (级别, 状态) 汇总
每个组合下「非法动作数 / 实际返回 INVALID_TRANSITION 数」：

| 级别 | 状态 | 非法动作数 | 返回 INVALID_TRANSITION |
|---|---|---|---|
| L0 | reference | 8 | 8 |
| L0 | adopted | 9 | 9 |
| L0 | pending_review | 9 | 9 |
| L0 | pending_approval | 9 | 9 |
| L0 | effective | 9 | 9 |
| L0 | rejected | 9 | 9 |
| L0 | withdrawn | 9 | 9 |
| L0 | expired | 9 | 9 |
| L1 | reference | 9 | 9 |
| L1 | adopted | 9 | 9 |
| L1 | pending_review | 4 | 4 |
| L1 | pending_approval | 9 | 9 |
| L1 | effective | 9 | 9 |
| L1 | rejected | 9 | 9 |
| L1 | withdrawn | 9 | 9 |
| L1 | expired | 9 | 9 |
| L2 | reference | 9 | 9 |
| L2 | adopted | 9 | 9 |
| L2 | pending_review | 4 | 4 |
| L2 | pending_approval | 5 | 5 |
| L2 | effective | 9 | 9 |
| L2 | rejected | 9 | 9 |
| L2 | withdrawn | 9 | 9 |
| L2 | expired | 9 | 9 |

## 合法转换的测试来源

`tests/test_ac1_transitions.py::test_legal_transition[<级别>.<状态>.<动作>]`
对 15 条边各有一条参数化用例；非法单元由
`test_illegal_transition_returns_invalid_transition[<级别>.<状态>.<动作>]`
逐单元覆盖，并额外断言「被拒后状态与 lock_version 不变、不写动作记录」。

