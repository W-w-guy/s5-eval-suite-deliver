# 复核矩阵（VERIFICATION_MATRIX）

每条 AC → 断言编号 → 硬阈值 → 复核命令。**不是「已通过」三个字，而是可以照着跑。**

## 1. 正向判据与硬阈值

| AC | 判据 | 硬阈值 | 测试文件 | 注入（改坏它必须变红） |
|---|---|---|---|---|
| AC1 | 首次缺字段、修复后合格时的调用次数 | `len(prov.calls) == 2` 且两次模型名都等于 m-primary 且 `repaired_at_step == 1` 且 `validate()` ok | tests/test_ac1_first_fix.py（9 条） | I07 把 repaired_at_step 记成 None |
| AC1 | 反向对照：首次即合格 | `len(prov.calls) == 1`（等于 2 即判红） | 同上 | M01 首次不合格也直接返回 |
| AC1 | 修复消息构成 | 含不合格输出原文逐字、含固定指令逐字、错误条数恰 5（构造 9 条时） | 同上 | M13 不附不合格输出 / M14 不截断 / M15 删固定指令 |
| AC2 | 422 与错误码 | `http_status == 422`（400/500 均判红）、`code == SCHEMA_VALIDATION_FAILED`、`status == schema_invalid` | tests/test_ac2_422_fallback.py（9 条） | M09 改成 400 |
| AC2 | 错误列表可用 | `isinstance(errors, list)` 为真、非空、首条含「缺少必填字段」 | 同上 | I06 返回空错误列表 |
| AC2 | 失败不留成功结果 | `'result' not in detail` | 同上 | M08 失败时也不抛异常 |
| AC2 | 调用日志 | `attempts == 3`、`len(log['errors']) == 3` | 同上 | M10 失败日志记成 valid |
| AC3 | 两次调用用量 | prompt=200 / completion=40 / total=240（= 次数 × 单次 100/20） | tests/test_ac3_usage.py（7 条） | M11 用量不累加 |
| AC3 | 三次全败也计入 | prompt=300 / total=360 | 同上 | I08 失败路径把用量清零 |
| AC3 | 反向对照：首次合格 | prompt=100 / total=120（多算即判红） | 同上 | M12 估算标记不传播 |
| AC4 | 报告数字 == 复算 | 报告 `20 / 30 = 66.7%`，且等于按同源代码复算值 | tests/test_ac4_eval_report.py（8 条） | I01 把报告改成 30/30 |
| AC4 | 失败样例清单完整 | D01~D10 共 10 条逐条出现在报告清单里，漏一条即红 | 同上 | I02 删掉清单里一条 |
| AC4 | 期望/实测不一致必须显式列出 | 不一致 0 条时报告仍须写「全部与手写期望一致」 | 同上 | I03 删掉这句话 |
| AC4 | 成功率有信息量 | 0 < 一次修复成功 < 30（100% 或 0% 均判红） | 同上 | I05 把 D 桶改成可修 |
| AC4 | 期望独立于实现 | gen_bad_samples.py 的 AST 里不得 import gateway/tools | 同上 | — |

## 2. 反向判据（刻意注入的缺陷，按 AC 分组）

tools/inject.py 共 8 处，每处跑在**临时副本**上，跑完比对交付树 sha256 前后一致。

| 编号 | AC | 埋的缺陷 | 期望结果 |
|---|---|---|---|
| I01 | AC4 | 报告成功率 20/30 → 30/30 | test_report_rate_matches_recomputed 变红 |
| I02 | AC4 | 失败样例清单删掉 D05 | test_failed_samples_listed_in_report 变红 |
| I03 | AC4 | 删掉「全部与手写期望一致」 | test_expectation_mismatch_is_surfaced_not_hidden 变红 |
| I04 | AC4 | CSV 只剩 29 行 | test_csv_has_30_rows 变红 |
| I05 | AC4 | D01 标成可一次修好 | test_d_bucket_is_expected_unfixable 变红 |
| I06 | AC2 | 422 但错误列表返回空 | test_two_failed_repairs_raise_422_schema_invalid 变红 |
| I07 | AC1 | repaired_at_step 记成 None | test_missing_field_repaired_with_exactly_two_calls 变红 |
| I08 | AC3 | 失败路径把用量清零 | test_usage_accumulates_over_three_calls 变红 |

另有 tools/mutate.py 20 处源码级变异（M01~M20），覆盖调用次数、修复策略、422 兜底、
用量累加、校验双轨、提示词版本号。**任一变异未被抓到（MISSED）或锚点失效（INVALID），
即判该条防线未被验证，与交付件缺陷同等严重。**

## 3. 不通过的处置

| 情况 | 处置 |
|---|---|
| 任一断言 FAIL | 判交付件缺陷，修代码后重跑全套；不得只修断言 |
| 变异 MISSED | 判「该条防线未被验证」，先查数据里有没有能区分两种口径的输入，再补用例 |
| 变异 INVALID（锚点未命中） | 判注入器失效，不是「没抓到」；改锚点后重跑，不许当噪声放过 |
| 注入 MISSED | 同变异 MISSED；若锚点命中但测试仍绿，说明断言太弱 |
| 报告与复算不一致 | 判缺陷，不得改报告数字去迁就复算 |

## 4. 可独立验收 vs 须集成后验收

- **可独立验收**（本单范围内自证）：AC1、AC2、AC3、AC4 四条全部。全部为离线可跑，不需要模型 API、不需要数据库、不需要网络。
- **须集成后验收**：真实厂商适配器与真实业务 Schema。本包 provider 为回放样例的假模型，schema/draft_output.schema.json 为示例 Schema；接入时按 README 第 8 节「对接点」替换，替换后 AC1~AC4 的用例可直接复用（把假模型换成真实适配器的录制回放）。

## 5. 一键复跑

python verify.py      # AC 分项 + AC 明细探针 + 变异 + 注入 + PII + 打包幂等
python -m pytest -v   # 51 条单元测试
