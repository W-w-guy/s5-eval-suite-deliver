# 复核矩阵（VERIFICATION_MATRIX）

每条 AC → 断言文件 → 硬阈值 → 复核命令 → 对应注入。不是「已通过」三个字，而是照着跑。

## 1. 正向判据与硬阈值

| AC | 判据 | 硬阈值 | 测试文件 | 注入/变异 |
|---|---|---|---|---|
| AC1 | 全量矩阵覆盖 | 3 级别 × 8 状态 × 9 动作 = **216** 单元，一个不少 | tests/test_ac1_transitions.py（218） | M1 删 L2 approve 边 / M12 非法转换返回错误的码 |
| AC1 | 合法边数 | 合法 **15** 条、非法 **201** 条 | 同上 | M2 给 L0 加 effective 边 |
| AC1 | 覆盖报告与状态机一致 | CSV 216 行、合法条数 == `LEGAL_EDGES` 的 15 条、Markdown 四个汇总数字 == CSV 实测 | tests/test_ac1_coverage_report.py（5） | I01 少一行 / I02 非法标成合法 / I08 Markdown 汇总改成 16 |
| AC2 | 起草人自审禁止 | 返回 `SELF_APPROVAL_FORBIDDEN` 且 reason=is_drafter；被拒后 state 与 lock_version 均不变、不写动作 | tests/test_ac2_self_approval.py（8） | M3 放过起草人 / I03 错误码换成 INVALID_TRANSITION |
| AC2 | 提交人自审禁止 | reason=is_submitter | 同上 | M4 放过提交人 |
| AC2 | 非主管 / 跨 site | reason=not_supervisor / site_mismatch | 同上 | M5 不校验主管 / M6 不校验同 site |
| AC2 | 反向对照 | 同输入只改审批人必须成功 | 同上 | — |
| AC3 | L0 无生效出口 | 8 状态 × 9 动作遍历，**没有任何一条边到 effective** | tests/test_ac3_l0.py（77） | I04 错误码换成 NOT_DRAFTER / M1 |
| AC3 | confirm / approve 均失败 | 两个动作参数化断言 INVALID_TRANSITION 且状态不变 | 同上 | M2 |
| AC4 | 并发只成功一次 | 两线程真并发，结果排序 == `["err","ok"]` | tests/test_ac4_concurrency.py（3） | M7 CAS 不比较 lock_version |
| AC4 | 失败侧是版本冲突 | 码 == `VERSION_CONFLICT`，非 INVALID_TRANSITION | 同上 | I05 冲突码换成 INVALID_TRANSITION |
| AC5 | 超期置 expired | `now - pending_since > 7天` 才过期；恰好 7 天不过期 | tests/test_ac5_expire.py（12） | M8 改成 `>=` |
| AC5 | 按 pending_since 判 | 被 edit 过（updated_at 变新）仍要过期 | 同上 | M9 按 updated_at 判 / M10 edit 重置倒计时 |
| AC5 | 动作记录完整 | action=expire、from/to 正确、actor_id=system:expire-job、**comment 写明天数**、**lock_before == 过期前版本且 lock_after = +1** | 同上 | I06 comment 留空 / I07 lock_before 写错 / M15 改状态不写动作 |
| AC5 | 扫描范围 | pending_review 与 pending_approval 都扫 | 同上 | M16 只扫 pending_review |

## 2. 两类反向测试的分工（不可互相替代）

| 工具 | 改什么 | 覆盖什么 | 条数 |
|---|---|---|---|
| tools/mutate.py | 状态机规则本身（删边、放过自审、CAS 失效、边界符号） | 代码里的每条规则都被断言咬住 | 18 |
| tools/inject.py | 覆盖报告/文档 + 「表面满足、实质失效」处（错误码换成别的码、comment 留空、lock_before 写错） | 报告与审计字段也被咬住 | 8 |

两者都跑在临时副本上，跑完比对交付树 sha256 前后一致。

**任一 MISSED（埋了缺陷但测试仍绿）或 INVALID（锚点没命中）即判该条防线未被验证，与交付件缺陷同等严重。**

## 3. 不通过的处置

| 情况 | 处置 |
|---|---|
| 任一断言 FAIL | 判交付件缺陷，修代码后重跑全套；不得只修断言 |
| 分项之和 ≠ 全量 | 有测试文件漏在分项之外，补齐后重跑（本轮新增的覆盖报告测试就漏过一次，被这条抓住） |
| 变异/注入 MISSED | 先查数据里有没有该分支能区分两种口径，再查断言是否只验了「我做的那一份」 |
| 变异/注入 INVALID | 判注入器失效，不是「没抓到」；改锚点后重跑，不许当噪声放过 |
| 覆盖率报告与转换表不一致 | 判缺陷，不得改报告数字去迁就代码 |

## 4. 可独立验收 vs 须集成后验收

- **可独立验收**：AC1、AC2、AC3、AC5 全部；AC4 在 sqlite 上已验证（CAS 判据不依赖数据库行锁，PG 行为一致）。
- **须集成后验收**：真实 IAM（本包 app/iam_stub.py 是内存桩）与真实 PostgreSQL 部署。对接点见 README 第 9 节；替换后 AC1~AC5 的用例可直接复用。

## 5. 一键复跑

```bash
python -m pytest -v              # 341 passed
python verify.py --require-all   # 15 项：AC 分项 + 覆盖报告 + 变异 + 注入 + PII + 打包幂等
python tools/make_coverage.py    # 覆盖报告 RESULT units=216 legal=15 illegal=201 fail=0
python tools/inject.py           # 抓到 8/8
python tools/mutate.py           # CAUGHT 18 / MISSED 0 / INVALID 0
```
