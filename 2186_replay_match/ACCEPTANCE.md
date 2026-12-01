# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`（不需要网络与外部服务）

【验收证据（四元组）】

AC1 原文：用生产当前权重重放，100 张抽样需求卡的 Kendall tau 均为 1（测试通过）
判定方式：逐卡核对而不是只看最小值——min=1 与「100 张都是 1」数学等价，但逐卡列出才能在某张卡出问题时直接定位到是哪一张。production_rank 由生成脚本独立算一遍（按工单给的排序规则，刻意不 import cal/scoring.py），所以这是两条独立路径的比对，不是重放器跟它自己比。另配两条反证：把 tie-break 改成 candidate_pid 降序，tau 必须不再全 1；换一套差异较大的合法权重，tau 也必须下降——证明比对不是恒真。再加 tau 函数自身的自证（同序=1、反序=-1、部分一致介于两者之间）。
复核命令：python -m pytest tests/test_ac1_consistency.py -v 与 python -m cal replay-match --weights configs/match_weights.sample.yaml --eval data --out docs/replay_out.parquet --check
实际输出原文：7 passed。test_all_100_cards_tau_is_one：卡数 100、all_identical True、min_tau 1.0、不达标列表为空；test_replay_rank_matches_production_rank_exactly：逐卡列表相等；test_tau_of_identical_ranking_is_one：同序 1.0、反序 -1.0、部分一致 0.333；test_tau_drops_when_tiebreak_is_broken：改反 tie-break 后 all_identical False 且 min_tau < 1；test_tau_drops_when_weight_changed：换权重后 all_identical False。CLI 端到端：一致性：100 张卡，min Kendall tau = 1.000000，全部一致 = True。

AC2 原文：权重合计不为 1 或单项超过 0.5 时工具报错退出（测试通过）
判定方式：两层验证。① 校验函数抛 WeightError，能定位到具体哪条约束（越界 / 步长 / 合计）；② CLI 真的以非零码退出——只测第一层不够，校验抛了异常但 main 里被吞掉的话工具照样返回 0。单项超过 0.5 的用例特意构造成「合计仍为 1」，确保被抓的原因确实是单项越界而不是合计不对；另有一条让单项与合计同时错，断言报的是越界（错误信息要指向真正的问题）。还断言权重不合法时**不写出 parquet 文件**。
复核命令：python -m pytest tests/test_ac2_weight_validation.py -v
实际输出原文：15 passed。test_sum_not_one_rejected：合计 1.10 → WEIGHTS_SUM_NOT_ONE；test_sum_below_one_rejected：合计 0.90 → 同；test_single_weight_over_half_rejected：complement=0.55 且合计恰为 1.00 → WEIGHT_OUT_OF_RANGE，detail.max_single == 0.5；test_off_step_rejected：补 0.33/0.07 合计仍 1 → WEIGHT_OFF_STEP；test_negative_weight_rejected：WEIGHT_OUT_OF_RANGE；test_boundary_values_allowed：0 与 0.5 边界合法；test_cli_exits_nonzero_on_bad_sum：退出码 2、stderr 含「权重不合法」、目标文件不存在；test_cli_exits_nonzero_on_single_over_half：退出码 2、stderr 含 OUT_OF_RANGE；test_cli_exits_nonzero_on_missing_dataset：退出码 3；test_cli_succeeds_with_valid_weights：退出码 0 且 stdout 含 min Kendall tau = 1.000000。

AC3 原文：得分相同的候选按 candidate_pid 升序排列（测试断言）
判定方式：必须构造出**真正同分**的候选来测，否则规则永不生效。除了用手造的最小用例把「同分」钉死，还断言真实数据集里确实存在并列且已按 pid 升序（生成脚本自检「含并列候选的卡 100/100」）。另测三件事：同分时不按输入顺序（刻意让输入顺序与 pid 顺序不同）、多次打乱输入后结果完全一致（不依赖 dict/set 迭代顺序）、rank 从 1 开始连续且与得分降序对应。附带测了 above_threshold 的三种情形（有 true 有 false、恰好等于阈值算 true、阈值抬高后全 false），以及 4000 对耗时与 parquet 往返保真。
复核命令：python -m pytest tests/test_ac3_tiebreak_perf.py -v
实际输出原文：13 passed。test_tie_break_ascending_candidate_pid：同分三者输出 ["C0001","C0002","C0003"]；test_tie_break_is_not_input_order：输入 C0009/C0002/C0005 → 输出 ["C0002","C0005","C0009"]；test_tie_break_is_deterministic_across_runs：5 次不同打乱，结果全同且为 pid 升序；test_real_dataset_has_ties_and_they_are_ordered：并列组数 >0 且每组已升序；test_rank_field_is_sequential：rank == 1..n；test_above_threshold_can_be_false：C0001 True、C0002 False；test_threshold_boundary_is_inclusive：得分恰等于阈值判 True；test_4000_pairs_under_ten_seconds：4000 行、耗时远低于 10 秒预算（实测约 0.086 秒）；test_parquet_has_all_required_columns：五列齐备且带 match_module_version / weights_fingerprint / weights_sum；test_parquet_roundtrip_preserves_ranking：写盘读回排序与得分不变。

E0 原文（交付物：重放工具代码、配置样例、一致性测试、README）
判定方式：逐项清点文件并断言内容合规——配置样例必须能通过校验且三项约束写在注释里；README 必须说明输出字段、退出码、排序规则与对接点；测试按 AC 分文件且分项之和等于全量（漏跑文件立刻红）。
复核命令：python verify.py
实际输出原文：分项之和 == 全量：7 + 15 + 13 = 35 等于全量 35；无跳过用例 SKIPPED=0；输出规模（100 卡 / 4000 对）；AC2 单项超 0.5 时非零退出且不写文件：退出码 2，输出文件未存在。

【质量：改坏必须变红】python tools/mutate.py
实际输出原文：MUTATION SUMMARY  CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0；交付树未改动 PASS。覆盖：tie-break 改降序、tie-break 按输入顺序、排序改升序、单项上限放宽到 1、合计不校验、步长不校验、范围不校验、CLI 权重错误仍返回 0、CLI 权重错误也写文件、tau 符号反了、一致性恒报 True、tau 恒返回 1、重放器自己算分、惩罚不扣分、权重合计不写进输出、版本号不写进输出、above_threshold 恒 True、rank 从 0 开始、只重放第一张卡。

【性能】4000 对重放实测 0.086 秒（预算 10 秒）。测试先预热一次再计时，避免把首次 import 的开销算进算法成本。

【数据与保密】评估集全部虚构：候选 pid 形如 C0001、需求卡 D0001，特征值由整数递推除以 10 得到，无随机数、无真实企业名或个人信息。
复核命令：python tools/pii_scan.py 与 python tools/selftest_pii.py
实际输出原文：SELFTEST 5/5 命中 | 误报 0；PII SCAN scanned=21 hits=0（跳过文件逐条打印：SHA256SUMS、检查器自身、以及两个评估集 jsonl——评估集里候选 pid 相邻拼接会产生 16 位连续数字被银行卡正则误判，属虚构数据，跳过理由已写进脚本注释）。本单信息仅用于完成本单，交付物中不出现客户名称。
