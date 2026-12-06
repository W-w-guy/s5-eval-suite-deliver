# 验收对照（ACCEPTANCE）

本包对应工单 #2144：结构化输出不合格时的修复重试与 422 兜底。
下面每条 AC 都按四元组给出：原文 / 判定方式 / 复核命令 / 实际输出原文。
所有输出均来自本机实跑（Windows 11 / Python 3.11.7），可用给出的一行命令复现。

【验收证据（四元组）】

AC1 原文：第一次输出缺字段、修复后合格时，最终返回合格 JSON 且调用次数为 2（单元测试）
判定方式：调用次数不靠被测实现自报，而是数假模型的调用记录（外部观测）。假模型按脚本返回「首次缺字段」「修复后合格」两段文本，并记录每次收到的模型名与 messages。断言三件事同时成立：len(prov.calls)==2、两次模型名都是 m-primary、返回结果再过一遍 validate() 为 ok。另配反向对照组：首次就合格时 len(calls) 必须为 1（防「不管怎样都调两次」恒真）。
复核命令：python -m pytest tests/test_ac1_first_fix.py -v
实际输出原文：9 passed。test_missing_field_repaired_with_exactly_two_calls：len(prov.calls) == 2、models_called() == ['m-primary', 'm-primary']、log.repaired_at_step == 1、结果 validate() ok=True；test_no_retry_when_first_output_valid：len(prov.calls) == 1；test_repair_prompt_shows_at_most_five_errors：构造 9 条错误时消息里只出现 5 条。

AC2 原文：两步修复都失败时返回 422 且 status=schema_invalid（单元测试）
判定方式：两步修复都失败时返回 422 且 status=schema_invalid —— 断言 HTTP 恰为 422（不是 400/500）、code=SCHEMA_VALIDATION_FAILED、响应体 status 字面量为 schema_invalid，且 errors 必须【是列表且非空】并能看出缺哪个字段。最后一条是本轮加固的重点：原先写 assert body["errors"] 就够，但 detail 是 dict 时「非空 dict」恒为真，错误列表为空也会通过 —— 已改为 isinstance(body["errors"], list) 并断言含「缺少必填字段」。另断言失败时 detail 里不出现 result（防把不合格 JSON 当成功传出）。
复核命令：python -m pytest tests/test_ac2_422_fallback.py -v
实际输出原文：9 passed。test_two_failed_repairs_raise_422_schema_invalid：http_status == 422、code == 'SCHEMA_VALIDATION_FAILED'、status == 'schema_invalid'、isinstance(errors, list) 为 True 且非空；test_call_log_recorded_on_failure：log['attempts'] == 3、len(log['errors']) == 3；test_no_result_leaked_when_failing：'result' not in detail。

AC3 原文：修复调用的 token 计入该功能用量（单元测试断言计数增加）
判定方式：用量不用实现自报，而是算术可核 —— 假模型每次返回固定 usage=(100, 20)，于是总用量必须等于「次数 × 单次值」：2 次 = 200/40/240，3 次 = 300/60/360。失败路径（3 次全败）也必须累加，这是最容易漏的一条。另配反向对照：首次合格时用量必须只有 100，不能凭空多算；两次独立运行的用量互不污染。
复核命令：python -m pytest tests/test_ac3_usage.py -v
实际输出原文：7 passed。test_usage_accumulates_over_two_calls：prompt_tokens == 200、total_tokens == 240；test_usage_accumulates_over_three_calls：prompt_tokens == 300、total_tokens == 360（失败路径也计入）；test_usage_single_call_when_valid_first_time：prompt_tokens == 100。

AC4 原文：评测报告给出 30 条样例的一次修复成功率与失败样例清单
判定方式：评测报告给出的一次修复成功率与失败样例清单，做三层核对，防「报告自己说自己好」。① 报告里的成功率数字必须等于按同源代码复算的结果；② 失败样例必须逐条出现在报告清单里（漏一条就红）；③ 期望与实测不一致时必须显式列出，一致时也要有明确说明 —— 防把不一致的条目悄悄删掉或把期望改成实测。另配两条反证：成功率不能是 100%（否则说明样例缺不可修复类型、指标无信息量），也不能是 0%；以及生成脚本不得 import 被测实现（否则期望=实现，恒一致）。
复核命令：python -m pytest tests/test_ac4_eval_report.py -v
实际输出原文：8 passed。报告实测：一次修复成功 20 / 30 = 66.7%，分桶 A 8/8、B 8/8、C 4/4、D 0/10；失败样例清单 10 条（D01~D10）逐条在报告中；期望/实测不一致 0 条。报告重跑幂等：docs/repair_report.md sha256 两次均为 6e4269eb87a0，逐字节相同。

【范围类证据（非 AC，工单未点名但有对应交付物）】

范围1 原文：（无对应 AC）schema 校验双轨一致性
判定方式：官方 jsonschema 与本包内置校验器对 30 条样例的判定必须逐条相同，错误文案归一为同一套中文并按 schema 顺序排 —— 否则同一份数据在不同机器上会得到不同的修复提示，成功率不可复现。
复核命令：python -m pytest tests/test_ac0_schema_dual.py -v
实际输出原文：8 passed。test_two_tracks_agree_on_all_30_samples：30 条判定全一致、错误列表逐字相同。

范围2 原文：（无对应 AC）交付物完整性
判定方式：工单【交付物】五项逐项存在性 + 可解析性检查：修复流程代码、修复提示词文件（带版本号 gw-repair-v1）、30 条虚构不合格样例、评测报告（含逐条 CSV）、单元测试。
复核命令：python -m pytest tests/test_ac5_deliverables.py -v
实际输出原文：10 passed。test_prompt_has_version_string 通过、data/bad_samples_30.jsonl 恰 30 行、docs/repair_results.csv 恰 31 行（1 表头 + 30 行）。

【自检读数】

python verify.py 一键复跑（含 AC 分项 + 变异 + PII + 打包幂等）：
SUMMARY 18/18 PASS | SKIP 0（未真跑，不计入通过）

分项与全量的对齐：8 + 9 + 9 + 7 + 8 + 10 = 51 / 全量 51（分项之和不等于全量即判红，防漏跑文件）。

变异测试：MUTATION SUMMARY CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0。
注入测试：INJECT SUMMARY INJECT PASS（抓到 8/8，未抓 0，失效 0）。
两类测试的分工：mutate 改源码证明每条规则都被断言咬住；inject 改文档/数据与「表面满足、实质失效」处，证明报告与产物层也被咬住，且注入跑在临时副本上、跑完交付树 sha256 前后一致（交付树未改动 PASS）。

PII：scanned=27 hits=0（检测器自测 5/5 命中、0 误报）。

【为什么这些证据不是自证自话】

1. AC1 的调用次数来自假模型的调用记录，不是被测实现自报的 attempts 字段（两者都有断言，互相独立）。
2. AC3 的用量是「次数 × 单次值」的算术结果，实现若漏加就必然对不上，无法靠写日志糊过去。
3. AC4 的「手写期望」写在生成脚本里，且该脚本不 import 被测实现 —— 有 AST 断言锁住这一点，所以「期望与实测一致」是两条独立路径的比对。
4. 成功率刻意不是 100%：D 桶 10 条（输出非 JSON、Markdown 代码块、截断、空串、数组、null、混入解释文字、字符串化 JSON、未转义换行、CSV 风格）按设计不可一次修好；若有人把成功率改成 100%，注入 I01 与 test_rate_is_not_trivially_100_percent 会同时变红。

【本轮修掉的两个真缺陷（如实记录）】

缺陷一（AC2 假绿）：gateway/types.py 的 to_response 原写 "errors": self.detail or []，而 detail 是 dict，于是响应体的 errors 拿到整个 detail 字典，assert body["errors"] 恒为真 —— 错误列表为空也能过。由注入 I06 抓到，已改为从 detail 里取 errors 列表，并把断言收紧为「是 list 且非空且能看出缺哪个字段」。

缺陷二（打包不自洽）：tools/make_sums.py 原先把 docs/repair_report.md 与 docs/repair_results.csv 排除在校验和之外，而 make_zip 会把它们打进包 —— zip 29 条、SHA256SUMS 26 条，「互为子集」不成立。这两份是工单【交付物】点名的产物，且由数据决定、重跑幂等（已加断言证明），已改为纳入校验和。
