# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`

【验收证据（四元组）】

AC1 原文：原稿与最终稿相同时 edit_ratio_bp 为 0，完全替换时为 10000（单元测试）
判定方式：下界与上界各多组输入——相同（含空对象、全标量）、完全替换（等长替换、距离大于原稿长度、中文全换）。另断言「截顶」行为：距离超过 AI 字符数时必须是 10000 而不是 12000 这类值。空 AI 稿分两种情况：两边都空为 0，最终稿有内容为 10000。分档边界逐个测（0/1/1000/1001/3000/3001/10000），并专测半进位除法与 Python round 的差异。
复核命令：python -m pytest tests/test_ac1_ratio_bounds.py -v
实际输出原文：14 passed。test_identical_is_zero：四组相同输入均为 0（含 {"a":"hello"}、中文、空对象 {}、全标量 {n:1,f:1.5,t:true,z:null}）；test_complete_replacement_is_10000：{"a":"hello"}→{"a":"XXXXX"}、{"a":"hello"}→{"a":"zz"}（距离 5 ≥ 字符数 5）、中文全换均为 10000；test_capped_at_10000：{"a":"ab"}→{"a":"abcdefghij"} 得 10000（未截顶会得 40000）；test_empty_ai_with_content_is_full_replacement：{"a":""}→{"a":"新增内容"} 与 {}→{"a":"新增内容"} 均 10000，{"a":""}→{"a":""} 为 0；test_tier_boundaries 7 个参数全 PASSED：0→identical、1→minor、1000→minor、1001→medium、3000→medium、3001→major、10000→major；test_half_up_div_boundaries：half_up_div(5,2)=3、half_up_div(3,2)=2、half_up_div(1,2)=1，而 round(2.5)=2、round(1.5)=2、round(0.5)=0；test_levenshtein_basic：kitten→sitting = 3，「东区示例贸易」→「东区示例贸易公司」= 2。

AC2 原文：嵌套 JSON 中只改一个字段时，幅度只按该字段距离计算（单元测试）
判定方式：判据不是「结果看着差不多」，而是三件事同时成立——① changed_paths 里只有那一个路径；② total_distance 恰等于该字段的编辑距离；③ 分母恰等于 AI 原稿所有叶子字符数之和。另配四条反证：数组元素单改、不跨字段匹配（把两字段内容互换必须算两处改动）、新增与删除字段各自计入、多层嵌套同构返回 0。
复核命令：python -m pytest tests/test_ac2_nested.py -v
实际输出原文：7 passed。test_flatten_paths：展开得 6 个叶子 basic.name/basic.industry/contact.phone/contact.address/tags[0]/tags[1]，长度和 6+2+13+7+2+2=32；test_only_one_nested_field_changed：只改 basic.name 为「东区示例贸易公司」，changed_paths 恰为 ["basic.name"]、distance=2、ai_chars=32，手算 2/32×10000=625.00 → edit_ratio_bp=625、tier=minor；test_only_one_array_element_changed：只改 tags[1]「活跃」→「沉默」，changed_paths 恰为 ["tags[1]"]、total_distance=2；test_no_cross_field_matching：{"x":"abc","y":"def"}→{"x":"def","y":"abc"} 得 total_distance=6（两字段各 3，不做跨字段匹配）；test_added_and_removed_fields_counted：删 b 加 c 共 4；test_ai_chars_is_sum_of_leaf_lengths：AI 与最终稿相同时 ai_chars=32、total_distance=0、bp=0。

AC3 原文：用 20 条虚构草稿手算的采纳率与接口返回一致（测试附手算表）
判定方式：手算表由 tools/gen_drafts.py 独立生成（该脚本不 import editmetrics，也不 import app.stats_daily，自己按 README 公式算一遍），存 data/handcalc.json 随包交付。测试逐项比对接口返回与手算表的每一个数字，包括三个 group_by 的每一个分组、四档数量、整体采纳率与 L0 采纳率。另加 6 条定向用例覆盖主表覆盖不到的口径：P90≠P95、最近秩用 ceil 而非 floor、非生效记录不进四档、重算幂等不累加、撤回进分母、L0 分母是 L0 总数。
复核命令：python -m pytest tests/test_ac3_handcalc.py tests/test_ac3b_agg_rules.py -v
实际输出原文：9 + 6 = 15 passed。test_handcalc_file_is_the_20_drafts：drafts.jsonl 20 条、handcalc n_drafts=20；test_overall_counts_match_handcalc：生效 12、驳回 3、撤回 2、过期 2、总计 20、L0 总数 6、L0 adopt 3；test_each_group_matches_handcalc 3 个参数全 PASSED（feature / model / schema_version 三套分组逐值比对 n_effective、n_rejected、n_withdrawn、n_expired、denominator、adoption_bp、l0_total、l0_adopt、l0_adoption_bp）；test_overall_adoption_equals_handcalc：12/19 = 6315.8 → 6316bp，与手算一致；test_l0_adoption_is_separate_from_overall：L0 采纳率 5000bp（3/6）与整体 6316bp 不同，两者分开输出；test_tiers_and_percentiles_match_handcalc：四档 identical=5、minor=0、medium=3、major=4，参与幅度统计 12 条；test_p90_is_not_p95_needle：10 个值时 P90=900 而 P95=1000，两者必须不同；test_percentile_rank_uses_ceil_not_floor：4 个值 P90 取第 4 个（40）而非第 3 个；test_non_effective_with_ratio_not_counted_in_tiers：3 条非生效记录带 bp=9000 时 t_major 仍为 0、n_with_ratio=2、P90=500、均值 250；test_rebuild_is_idempotent：重算两次行数恒为 1、n_total 仍 3（不累加）；test_withdrawn_counted_in_denominator_not_effective：3 生效 + 1 撤回 = 7500bp 而非 10000；test_l0_adoption_uses_l0_total_not_overall：2 条 L0 中 1 条 adopt = 5000bp，不是 3/4=7500。

AC4 原文：group_by 三种取值均返回正确分组，CSV 列与 JSON 字段一致（接口测试）
判定方式：三种 group_by 各断言返回的分组值集合恰为预期（feature 三值 / model 两值 / schema_version 两值）；非法值返回 422。CSV 一致性做三重断言：列集合 == JSON 行字段集合、CSV 列 == 接口返回的 columns 字段、逐行逐列值相等。另测日期过滤（区间、单日、空区间）、feature_code 过滤、日期非法与区间倒置、分母为 0 时记 0 不除零、CSV 用 LF 结尾。
复核命令：python -m pytest tests/test_ac4_api.py -v
实际输出原文：10 passed。test_group_by_three_values：feature 得 {contract_extract, opportunity_note, member_profile}、model 得 {m-flash, m-pro}、schema_version 得 {v1, v2}；test_group_by_invalid_is_422：group_by=level 得 422 GROUP_BY_INVALID 且 allowed 为三值；test_csv_columns_match_json_fields：CSV 列集合与 JSON 行字段集合完全相同，且等于 columns 字段返回的 21 列；test_csv_values_equal_json_values：三个分组逐行逐列字符串相等；test_csv_has_header_and_ends_with_newline：以 group_value, 开头、以 \n 结尾、无 \r\n；test_date_range_filter：2026-11-01 单日 7 条、全区间 20 条；test_feature_code_filter：member_profile 共 8 条；test_invalid_date_and_range：2026/11/01 得 422 DATE_INVALID，from>to 得 422 DATE_RANGE_INVALID；test_empty_range_returns_empty_rows：2027-01-01 起返回 rows=[]、total_groups=0；test_adoption_bp_zero_when_denominator_zero：分母为 0 的分组 adoption_bp 记 0。

E1 原文（交付物：修改幅度计算函数、统计表与迁移、日汇总任务、统计接口、口径说明文档、单元测试）
判定方式：逐项清点文件；分项测试数之和必须等于全量（漏跑即红）；全量 SKIPPED=0；迁移可执行且版本可回读；20 条草稿与手算表条数一致。
复核命令：python verify.py
实际输出原文：全量 46 passed、0 skipped；14+7+9+6+10=46 等于全量 46；迁移可执行且版本可回读 version=0001；20 条虚构草稿与手算表 drafts=20 handcalc=20；口径常量 BP_MAX=10000 small=1000 medium=3000。日汇总实跑输出（docs/run_daily.log）：写入 ai_review_stats_daily 7 行，例如 2026-11-01 contract_extract L1 m-flash v1 tot=5 eff=2 p90=1429。

E2 原文（质量要求：规则被改坏时测试必须变红，不许把坏代码留在交付件里）
判定方式：22 处关键规则逐个改坏，每处都必须让测试变红；变异只在临时副本做、交付树只读，跑完断言源文件 sha256 未变；打包前闸门扫残留，命中即拒包并报编号。
复核命令：python tools/mutate.py
实际输出原文：CAUGHT 22 / MISSED 0 / INVALID 0，交付树未改动 PASS。改坏项：半进位改成银行家舍入、半进位改成向下取整、不截顶到 10000、小改阈值改成 25%、中改阈值改成 50%、分档用小于号、数组下标不走 [i] 路径、分母用最终稿字符数、只比较 AI 有的字段、空 AI 稿返回 0、采纳率分母漏掉撤回、L0 采纳率与整体混算、非生效记录也计入四档、P90 改成 P95、分位数改成向下取整秩、汇总不重建、分组改成 review_level、CSV 少一列、日期非法不拦、分母为 0 时除零、group_by 未知不拦、CSV 用 CRLF。

【数据与保密】
全部虚构：20 条草稿的 id 为 draft-01..20，内容为「东区示例贸易」「会员甲」这类示例文本，不含真实企业或个人。手算表 data/handcalc.json 随包交付，供买家核对手算过程。
复核命令：python tools/pii_scan.py ; python tools/selftest_pii.py
实际输出原文：PII SCAN scanned=31 hits=0（手机号、身份证、邮箱、银行卡、客户名称五类）；SELFTEST 4/4 命中 | 误报 0（先证明检测器有效，再看扫描结果）。本单信息仅用于完成本单。
