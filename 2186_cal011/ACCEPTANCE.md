# 验收证据（逐条 AC 四元组）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`

【验收证据（四元组）】

AC1 原文：用生产当前权重重放，100 张抽样需求卡的 Kendall tau 均为 1（测试通过）
判定方式：用生产当前权重重放后，100 张抽样需求卡的 Kendall tau 必须均为 1。基准排序 production_rank 由 tools/gen_fixtures.py 独立算出（该脚本刻意不 import matchscore），重放工具再复现它，两条独立实现逐卡一致才算通过。除 tau 外还逐行比对 score_bp 与 production_score_bp、rank 与 production_rank，并断言候选集合一致（防止「排序对了但漏了候选」）。另配反向对照：把一张卡的顺序打乱后 tau 必须掉下来，否则「tau 恒为 1」无法区分「实现正确」与「tau 函数写坏」。100 张卡全部核，不是抽几张看看。
复核命令：python -m pytest tests/test_ac1_consistency.py -v
实际输出原文：[PASS] [AC1] 100 张卡 Kendall tau 均为 1  4 passed  用例: test_all_100_demands_tau_equals_1 / test_scores_and_ranks_match_production_exactly / test_tau_is_not_vacuously_one / test_match_version_is_production_version

AC2 原文：权重合计不为 1 或单项超过 0.5 时工具报错退出（测试通过）
判定方式：权重合计不为 1 或单项超过 0.5 时，工具必须以进程级非零退出码（2）报错退出，且不产出任何结果文件（避免拿到半份报告）。两类违规各测：合计不为 1 用 105 与 95（每项都是合法步长，确保被拦的原因就是合计）、单项超过 0.5 用 55（合计恰为 100，确保被拦的原因就是单项）。归因断言：错误信息必须点明是「合计」还是「单项范围」，并列出五项取值。另测小数、bool、负数、步长不合规四种形态，每条用例都刻意让目标规则成为唯一拦截点（bool 用 False 且其余四项凑成 100，float 用整数值 30.0 使步长检查通不过拦截责任）。
复核命令：python -m pytest tests/test_ac2_weight_guard.py -v
实际输出原文：[PASS] [AC2] 权重合计/单项上限的报错退出  11 passed  用例: test_bad_weight_sum_exits_2_and_writes_nothing[sum105] / test_bad_weight_sum_exits_2_and_writes_nothing[sum95] / test_single_weight_over_half_exits_2 / test_error_message_lists_every_weight_on_bad_sum / test_validate_weights_rejects_malformed[float] / test_validate_weights_rejects_malformed[bool] / test_validate_weights_rejects_malformed[negative] / test_validate_weights_rejects_malformed[step] …等 11 个

AC3 原文：得分相同的候选按 candidate_pid 升序排列（测试断言）
判定方式：得分相同的候选按 candidate_pid 升序排列——在评估集里真实存在的 14 张含同分候选的卡上逐组断言，先证明同分组内 score_bp 完全相等，再断言其 candidate_pid 序列严格升序；不自己造两行数据，否则测不到真实分布。另配三条：反向键对照（把 tie-break 改成降序结果必须不同，证明「升序」不是自动成立）、rank 必须是 1..n 的排列（同分不并列同一 rank）、候选输入顺序打乱后输出必须完全相同（结果确定）。
复核命令：python -m pytest tests/test_ac3_tiebreak.py -v
实际输出原文：[PASS] [AC3] 同分按 candidate_pid 升序  5 passed  用例: test_ties_sorted_by_candidate_pid_ascending / test_tie_break_differs_from_reverse_order / test_ranks_are_consecutive_without_duplicates / test_tie_break_is_stable_regardless_of_input_order / test_threshold_boundary_is_inclusive

【交付物逐项】
重放工具代码在 cal/（只做编排）；打分与排序公式全部在 matchscore/，cal/ 不复制公式（AST 扫描证明）。配置样例 4 份（生产权重、备选权重、合计 105、单项 55）。一致性测试在 tests/test_ac1_consistency.py。README 第 3 节给出打分公式与排序规则、第 7 节给出 S3-MATCH 对接点。
覆盖范围：--eval 支持 .jsonl 与 .csv；--out 支持 .parquet / .csv / .jsonl。得分用整数基点精确计算，不引入浮点误差。
不含：S3-MATCH 真实接口对接（工单允许用接口桩先行，对接点写在 README 第 7 节）；前端看板与数据库部署。

【质量自检】
python verify.py 一键复跑：SUMMARY 15/15 PASS | SKIP 0（未真跑，不计入通过）。
变异自测 18 处，每处改坏都必须让测试变红（漏抓 0、锚点失效 0），全部在临时副本里做、跑完断言交付树未改动。全量 24 passed、SKIPPED=0、分项 4+11+5+4=24 与全量一致。性能：4000 对重放端到端 0.24s / 预算 10s（占 2.4%）。
去重检查：用 AST 扫描 cal/ 下每个文件，禁止「乘权重」形态的二元乘法、禁止 100 与 10000 作除数、禁止权重累乘；检查器自身先抓一份违规样例（识别 2 处），再报实际命中 0 处。
打包幂等：源码树连打两次 zip 的 sha256 相同。

【数据与保密】
全部虚构：demand_pid 形如 d-0001、candidate_pid 形如 c-100001，特征分项由固定种子 random.Random(20261206) 生成，不含任何真实企业或个人。三条要求逐条可核验：只用虚构数据（python tools/pii_scan.py 得 scanned=19 hits=0，覆盖手机号/身份证/邮箱/银行卡/客户名称）；不出现客户名称（凡需指代处一律写「商务会员制服务商」）；本单信息仅用于完成本单（包内无外部账号、密钥、内网地址，完全离线）。检测器有效性单独自证：python tools/selftest_pii.py 得命中 4/4、误报 0。详见 DATA_PROVENANCE.md。
