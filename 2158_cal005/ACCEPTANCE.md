# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`

【验收证据（四元组）】

AC1 原文：用生产当前权重在虚构数据上重算，与原 health_score 差值为 0 的行占 100%（测试通过）
判定方式：三条独立路径互相对照。① 快照里的 health_score 由 tools/gen_fixtures.py 独立算出（该脚本刻意不 import healthscore）；② 重算工具经 healthscore.compute 复现；③ 测试内另有 8 条手算金标准（GOLDEN，期望值以字面量写死）。逐行比对完整 200 行与含缺失的 124 行，断言差异集合为空、状态也逐行一致，并断言重算结果与直接调 healthscore.compute 完全相同（证明是同一实现而非复制）。金标准里专门放了两条会产生半进位的输入（12.5 与 16.5），若把四舍五入改成 Python 的银行家舍入会得到 12/16 而立刻变红。
复核命令：python -m pytest tests/test_ac1_consistency.py -v
实际输出原文：13 passed。test_replay_matches_all_rows_full：200 行、差异集合 []、输出行数 200；test_replay_matches_all_rows_missing：124 行、score 差异 []、state 差异 []；test_replay_uses_production_module_not_a_copy：逐行与 healthscore.compute 相同且 engine_version 全为 1.4.2；test_golden_hand_computed 8 个参数全 PASSED（全部打满=100、全部清零=0、只有事件半满=15、resource 缺失·zero=80、resource 缺失·renormalize=100、12.5 半进位=13、16.5 半进位=17、超 cap 截顶=100）；test_round_half_up_differs_from_python_round：得到 (13,17)，而 round(12.5)=12、round(16.5)=16；test_engine_version_written_to_output：parquet 元数据 healthscore_version=b"1.4.2"，engine_version 列取值集合 {1.4.2}。

AC2 原文：权重之和不为 100 时工具报错退出（测试通过）
判定方式：「报错退出」判的是进程级非零退出码，不是抛异常打印一行。两套非法配置各跑一次（和为 101 与 99），断言退出码为 2、错误信息含实际和与五项取值、且不产出任何结果文件（避免拿到半份报告）。另测四种权重非法形态：小数、bool、负数、缺键/多键，并断言错误信息点明具体原因。
复核命令：python -m pytest tests/test_ac2_weight_guard.py -v
实际输出原文：9 passed。test_cli_exits_2_on_bad_sum[weights_bad_101.yaml] 与 [weights_bad_99.yaml]：退出码均为 2，stderr 含「weights 之和必须为 100，当前 101」与「当前 99」，且输出文件不存在；test_cli_error_message_shows_actual_sum_and_each_weight：stderr 同时含 event=31、interaction=25、resource=20、opportunity=15、space=10；test_validate_weights_rejects_float：「必须是整数」；test_validate_weights_rejects_bool_even_when_sum_is_100：夹具让 True 恰好凑成和 100（1+24+30+25+20），仍被拦下并报「必须是整数」；test_validate_weights_rejects_negative：「不能为负」；test_validate_weights_rejects_missing_and_unknown_keys：分别报「缺少子项」「未知子项」。

AC3 原文：missing_policy 两种取值在缺失子项样本上的结果符合 README 公式（测试通过）
判定方式：用 4 条定向缺失样本（缺 resource / 缺 resource+space / 五项全缺 / 缺 interaction），期望值按 README 公式手算后以字面量写死，两条策略各跑一遍并逐条断言。另断言 renormalize 的权重重分配是精确值（cp-miss-03 的 resource 贡献 = 20/75×100 = 26.67）、zero 口径下缺失项贡献恒为 0 且不从别处补、五项全缺时 renormalize 得 0 而不是异常、可用子项权重和为 0 时不除零。CSV 与 sqlite 两种来源也各测一遍（CSV 空值必须还原成缺失）。
复核命令：python -m pytest tests/test_ac3_missing_policy.py -v
实际输出原文：14 passed。test_two_policies_on_targeted_missing_samples 4 个参数全 PASSED：cp-miss-00 zero=80 / renormalize=100；cp-miss-01 zero=70 / renormalize=100；cp-miss-02 zero=0 / renormalize=0；cp-miss-03 zero=75 / renormalize=100；test_renormalize_reallocates_weights_exactly：contrib.resource = 20/75×100，两位小数 26.67，score=100；test_zero_policy_keeps_weight_on_missing_item：contrib.resource=0、score_exact=80、score=80、missing=["resource"]；test_all_missing_under_renormalize_is_zero_not_error：score=0 且 missing 为五项全部；test_zero_weight_items_under_renormalize_do_not_break：仅 space 有权重且打满得 100，唯一有权子项缺失时得 0；test_silent_wins_over_active_when_thresholds_overlap：阈值重叠 (active_min=40, silent_max=50) 下 score=45/days=40 得 silent、days=29 得 active、score=55 得 active；test_csv_source_restores_empty_as_missing：124 行逐行一致，且 renormalize 下 cp-miss-00 与 cp-miss-03 均为 100；test_sqlite_source_supported：sqlite://<path>#snapshots 读 30 行逐行一致。

AC4 原文：10 万行快照重算耗时 ≤60 秒（运行日志截图）
判定方式：端到端墙钟（含读 JSONL、计算、写 parquet），不是只测计算函数——买家关心的是这条命令要等多久。另配一条「快不等于对」的用例：从 10 万行里抽前 2000 行，用独立算出的 health_score 逐行核对。运行日志与截图见 docs/perf.log 与 docs/perf_screenshot.png（截图是该日志的渲染，非 GUI 终端抓屏，已如实标注）。
复核命令：python -m pytest tests/test_ac4_perf.py -v -s
实际输出原文：2 passed。test_100k_rows_within_budget：[perf] rows=100000 elapsed=8.11s budget=60s ratio=13.5%；test_perf_output_is_correct_not_just_fast：抽样 2000 行差异集合 []。docs/perf.log 记录 exit_code=0、wall_clock_seconds=8.02、budget_seconds=60、budget_used_percent=13.4、parquet_bytes=1549139、rows=100000。

E1 原文（交付物：重算工具代码、配置样例、一致性测试、性能测试结果、README）
判定方式：逐项清点文件；分项测试数之和必须等于全量（漏跑即红）；全量 SKIPPED=0。配置样例 6 份（生产权重、备选权重、两种策略、两份非法权重）；一致性测试在 test_ac1_consistency.py；性能测试结果在 docs/perf.log + docs/perf_screenshot.png；README 第 3 节给出两种 missing_policy 的完整公式。
复核命令：python verify.py
实际输出原文：全量 38 passed、0 skipped；13+9+14+2=38 等于全量 38；配置样例 6 份；README 第 3 节含 missing_policy 两种公式。

E2 原文（工单要求：标准化与加权函数直接引用生产健康分模块的同一实现，不复制代码）
判定方式：cal/ 只做编排，公式全在 healthscore/。用 AST 扫描 cal/ 下每个文件，禁止出现「乘权重」形态的二元乘法、禁止 100 作除数、禁止权重累乘；检查器自身要先能抓到一份违规样例（否则「0 命中」可能只是检查器失效）。
复核命令：python tools/check_no_dup.py
实际输出原文：PROBE 违规样例被识别 2 处（应 ≥2）；NO-DUP 扫描 3 个文件，命中 0 处。

E3 原文（质量要求：规则被改坏时测试必须变红，不许把坏代码留在交付件里）
判定方式：18 处关键规则逐个改坏，每处都必须让测试变红；变异只在临时副本做、交付树只读，跑完断言源文件 sha256 未变；打包前闸门扫残留，命中即拒包并报编号。
复核命令：python tools/mutate.py
实际输出原文：CAUGHT 18 / MISSED 0 / INVALID 0，交付树未改动 PASS。改坏项：半进位改成银行家舍入、半进位改成向下取整、归一化不截顶、zero 口径缺失项按满分计入、renormalize 用总权重 100、缺天数不报错、silent 判定用大于号、active 判定用大于号、active 优先于 silent、不校验权重之和、允许 bool 当权重、允许负权重、配置非法仍返回 0、输出不写 engine_version、event 的 cap 改成 50、CSV 空串不还原成缺失、策略未知不拦、全缺失时 renormalize 除零。

【数据与保密】
全部虚构：company_pid 形如 cp-100000，snapshot_date 为 2026 年内虚构日期，各子项原始值由固定种子 random.Random(20261130) 伪随机生成，不含任何真实企业或个人。
复核命令：python tools/pii_scan.py ; python tools/selftest_pii.py
实际输出原文：PII SCAN scanned=34 hits=0（手机号、身份证、邮箱、银行卡、客户名称五类）；SELFTEST 4/4 命中 | 误报 0（先证明检测器有效，再看扫描结果）。本单信息仅用于完成本单。
