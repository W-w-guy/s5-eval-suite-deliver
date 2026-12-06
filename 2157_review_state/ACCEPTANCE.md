# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条都给出可复跑的复核命令与实际输出原文。
全量复核：`python verify.py --require-all`

【验收证据（四元组）】

AC1 原文：状态转换表中每个合法转换至少 1 条测试、每个非法转换返回 INVALID_TRANSITION（测试覆盖报告）
判定方式：矩阵是 (级别, 状态, 动作) 的全量笛卡尔积 = 3 × 8 × 9 = 216 个单元。其中 15 条是表里写明的合法边，每条一个参数化用例；剩下 201 个非法单元逐个跑，断言返回 INVALID_TRANSITION，并额外断言被拒后状态与 lock_version 均不变、且不写任何动作记录。不做抽样：201 个里只要有一个返回了别的码，就说明转换表有洞。覆盖报告本身也要被核对——tests/test_ac1_coverage_report.py 直接读 docs/transition_coverage.csv 与 .md，断言 216 行全在、CSV 标为合法的条数等于状态机 LEGAL_EDGES 的 15 条、Markdown 汇总的四个数字与 CSV 实测一致。这一层是本轮补的：原来只验脚本 stdout，买家打开的却是那两份文件，两者没有任何断言对齐。
复核命令：python -m pytest tests/test_ac1_transitions.py tests/test_ac1_coverage_report.py -v ; python tools/make_coverage.py
实际输出原文：[PASS] [AC1] 15 条合法转换 + 201 个非法转换  223 passed

AC2 原文：起草人自己审批 L2 草稿返回 SELF_APPROVAL_FORBIDDEN（单元测试）
判定方式：起草人自己审批 L2 草稿这一路径——起草人刻意同时具备 supervisor 角色且与草稿同 site——否则拦住他的是「不是主管」，自审规则永远走不到，断言会变成假绿。四个分支各自配反向对照（同输入只改审批人就必须成功）。分支用 reason 字段区分：is_drafter（起草人本人）、is_submitter（提交审批的人）、not_supervisor（无主管角色）、site_mismatch（跨 site）。除错误码外还断言「被拒后草稿状态与 lock_version 均未变、且未写入任何动作记录」，因为「报了错但状态已经被改了」是更难发现的一类缺陷。
复核命令：python -m pytest tests/test_ac2_self_approval.py -v
实际输出原文：[PASS] [AC2] 起草人自审禁止  8 passed

AC3 原文：L0 草稿尝试 confirm 或 approve 均失败（单元测试）
判定方式：「L0 不能生效」不是用 if 判掉的，而是转换表里根本没有 (L0, reference, confirm) 与 (L0, reference, approve) 这两个键——规则只存在一处。测试对该级别下全部 8 个状态 × 9 个动作遍历，断言没有任何一条边能到 effective；对 confirm / approve 两个动作另行参数化断言返回 INVALID_TRANSITION 且状态不变。L0 的唯一出路是 adopt → adopted，而 adopted 是终态且不等于 effective，这一点单独断言。
复核命令：python -m pytest tests/test_ac3_l0.py -v
实际输出原文：[PASS] [AC3] L0 不能 confirm/approve  77 passed

AC4 原文：两个主管并发 approve 同一草稿只有 1 次成功、另 1 次返回版本冲突（并发测试）
判定方式：真起两个线程同时 approve（不是模拟串行），断言结果排序后为 ["err","ok"]——恰好一次成功一次失败。失败侧的码必须是 VERSION_CONFLICT（不是 INVALID_TRANSITION，后者语义是「这个动作不允许」，与工单要求的「版本冲突」不符）。再断言最终 state=effective、lock_version 只推进 1、动作记录恰好 1 条 expire 之外的单条 approve。为区分两种码，实现里带 expect_version 时优先报版本冲突，不带时仍按 AC1 报 INVALID_TRANSITION，两条路径都有用例。
复核命令：python -m pytest tests/test_ac4_concurrency.py -v
实际输出原文：[PASS] [AC4] 并发审批只有一个成功  3 passed

AC5 原文：超过 7 天的 pending 草稿在过期任务后为 expired 并有一条 expire 动作记录
判定方式：边界口径写死并逐档测：(0天/6天/恰好7天 → 不过期)、(7天1小时/37天 → 过期)，用 pending_since 判而非 updated_at——若按 updated_at 判，一个反复编辑的草稿永远不会过期，这条专门有用例。除状态外还断言动作记录的四个审计字段：action=expire、from_state/to_state 正确、actor_id=system:expire-job、comment 写明阈值天数、lock_before 等于过期前版本且 lock_after = lock_before + 1。最后那三个字段是本轮补的：原来只断言 action/from/to，于是「comment 留空」与「lock_before 写错」两种缺陷都能全绿——对买家来说前者让超期原因不可读，后者让版本链断掉。
复核命令：python -m pytest tests/test_ac5_expire.py -v
实际输出原文：[PASS] [AC5] 超期置 expired 并留动作  12 passed

【范围类证据（非 AC，工单未点名但有对应交付物）】

范围1 原文：（无对应 AC）契约、审计字段与错误码顺序
判定方式：错误码归属有严格优先级（存在性 → 版本 → 转换表 → 权限与自审 → 意见必填 → 乐观锁），改顺序会改变码的归属，因此顺序写死在代码注释里并有 18 条用例逐条锁住。业务表审计字段（id/org_id/site_id/created_at/created_by/updated_at/deleted_at）逐列断言存在且软删除字段可为空。
复核命令：python -m pytest tests/test_contract.py -v
实际输出原文：[PASS] [范围] AC6 契约/审计字段/错误码顺序  18 passed

范围2 原文：（无对应 AC）缺陷注入（文档/报告层）
判定方式：tools/inject.py 按 AC 分组埋 8 处缺陷，全部跑在临时副本上、跑完比对交付树 sha256 前后一致。与 tools/mutate.py 分工不同：mutate 改状态机规则本身（删边、放过自审、CAS 失效），inject 改覆盖报告/文档与「表面满足、实质失效」处——后者 mutate 改不到。任一未被抓到即判该防线未被验证。
复核命令：python tools/inject.py
实际输出原文：[PASS] [范围] AC8.2 缺陷注入（文档/报告层）  抓到 8/8，未抓 0，失效 0

【自检读数】

python verify.py --require-all 一键复跑（AC 分项 + 覆盖报告 + 变异 + 注入 + PII + 打包幂等）：
SUMMARY 15/15 PASS | SKIP 0（未真跑，不计入通过）

分项与全量对齐：223 + 8 + 77 + 3 + 12 + 18 = 341 / 全量 341（分项之和不等于全量即判红，防漏跑文件；本轮新增的覆盖报告测试一开始漏在分项之外，正是这条断言抓出来的）。

变异测试：MUTATION SUMMARY CAUGHT 18 / MISSED 0 / INVALID 0。
注入测试：抓到 8/8，未抓 0，失效 0。
PII：RESULT scanned=35 hits=0。

【为什么这些证据不是自证自话】
1. AC1 的 216 单元是遍历转换表算出来的，不是照抄报告；报告 CSV/Markdown 与状态机三方交叉核对。
2. AC4 是真起两个线程并发，不是串行模拟。
3. AC2 的四个分支都配了「同输入只改审批人必须成功」的反向对照，否则规则可能被更强的检查挡住而永远走不到。
4. 8 处缺陷注入各自都能让指定测试变红（含「错误码换成别的码」这种表面仍拒绝、实质语义已错的形态）。

【本轮修掉的两个断言缺口（如实记录）】
缺口一：覆盖报告无人核对。之前只断言 `tools/make_coverage.py` 的 stdout 是 216/15/201，而买家打开的是 docs/transition_coverage.csv 与 .md，两者没有任何断言对齐。注入 I01（CSV 少一行）、I02（非法标成合法）、I08（Markdown 汇总改成 16）三处全部 MISSED。已新增 tests/test_ac1_coverage_report.py（5 条）把 CSV、Markdown、转换表三方对齐。
缺口二：过期动作记录只断言了 action/from/to，没断言 comment 与 lock_before/lock_after。注入 I06（comment 留空）、I07（lock_before 写错）双双 MISSED。已在 test_ac5_expire.py 补 test_expire_action_record_is_audit_grade。
