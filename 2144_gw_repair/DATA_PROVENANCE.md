# 数据来源与保密（DATA_PROVENANCE）

## 1. 一句话结论

本包全部数据均为**虚构**，不含任何真实个人信息或真实企业信息；交付物中不出现客户名称。
30 条样例由脚本生成，可一条命令重跑并逐字节复现。

## 2. 30 条虚构不合格样例（data/bad_samples_30.jsonl）

生成脚本：tools/gen_bad_samples.py
重跑命令：python tools/gen_bad_samples.py
产出规模：30 行，每行一个 JSON 对象，字段 id / bucket / fixable_in_one_repair / bad_output / fixed_output / defect

四桶构成：
| 桶 | 缺陷类型 | 条数 | 期望一次修复 |
|---|---|---|---|
| A | 字段缺失/多余 | 8 | 可修 |
| B | 类型/枚举越界 | 8 | 可修 |
| C | 长度越界 | 4 | 可修 |
| D | 结构崩坏（非 JSON / 截断 / 空串 / 数组 / null / 混入解释 / 字符串化 / 未转义换行 / CSV 风格） | 10 | 不可修 |

「能否一次修好」是**手写字面量**写在生成脚本里，且该脚本不 import 被测实现
（tests/test_ac4_eval_report.py::test_generator_does_not_import_impl 用 AST 断言这一点）。
所以「期望与实测一致」是两条独立路径的比对，不是实现自己跟自己对。

## 3. 评测报告（docs/repair_report.md、docs/repair_results.csv）

由 tools/eval_repair.py 从 30 条样例算出，不含时间戳、不含随机量。
重跑幂等已断言：连续两次生成，docs/repair_report.md 的 sha256 相同（本次实测 6e4269eb87a0）。

## 4. 提示词（prompts/gw_repair.md）

版本号 gw-repair-v1，固定指令原文：「只输出修正后的 JSON，不要任何解释」。
有断言锁住版本号字面量与指令原文逐字存在。

## 5. 保密落实

| 工单【数据与保密】原文 | 本包落实方式 | 核验方式 |
|---|---|---|
| 只用虚构的测试数据，不得使用任何真实个人信息或企业信息 | 30 条样例正文为自撰资源发布文案（行业词 + 编号），手机号用掩码形式、企业名用「某某」占位式命名 | python tools/pii_scan.py 期望 scanned>0 且 hits=0；并跑 tools/selftest_pii.py 证明检测器本身有效（5/5 命中、0 误报） |
| 交付物中不出现客户名称 | 全包不含客户名称，README 与代码注释统一用「会员空间平台」这类通用行业描述 | grep 客户简称与真实企业名，期望 0 命中（词表不随包交付，避免自指） |
| 本单信息仅用于完成本单 | 包内不含任何外部账号、密钥、内网地址；provider 为回放样例的假模型，可完全离线运行 | 不需要任何 API key 即可跑通 verify.py 与全部测试 |

## 6. 可复核的完整性

- 文件清单与哈希：SHA256SUMS（每行 sha256 + 相对路径），复核命令 sha256sum -c SHA256SUMS
- 不纳入校验和的：SHA256SUMS 自身、dist/ 下的 zip、report/（每次跑 verify 会重写的运行日志）。
- 被校验和覆盖的文本文件均为纯 LF，有断言（B04）与实测双重确认。
