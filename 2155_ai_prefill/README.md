# 一句话发布 · AI 预填能力

把会员输入的一句话（10–200 字）改写成一条结构化的资源发布草稿：判定 `type`（供给/需求/无效）、
`category`（八分类之一）、`title`、`description`、`industry_tags`、`expire_days`、
`confidence` 与 `missing_fields`。草稿只给发布人本人编辑，提交后进入员工审核队列复核，不直接对外发送。

**零依赖可复跑**：评测所需的**真实模型原始输出已随包附带**（`data/llm_raw_outputs.jsonl`
与 `data/llm_retry_outputs.jsonl`），所以买家与 CI 不需要任何 API key，也能逐条复算出报告里的
每一个指标。

## 1. 快速复核

```bash
pip install -r requirements.txt        # 只需要 pytest；jsonschema 可选（没装会走内置校验器）
python tools/gen_eval_set.py           # 重新生成 60 条评测集（幂等，期望值全是手写字面量）
python tools/eval.py --source replay   # 复算指标并生成 docs/eval_report.md
python -m pytest -v                    # 31 条用例
python verify.py                       # 一键复跑：AC + 变异 + PII + 打包幂等
```

`verify.py` 的 SUMMARY 里 `PASS` 数必须等于分项之和，且 `SKIP` 必须为 0。

## 2. 交付物与工单的对应

| 工单【交付物】 | 本包文件 |
|---|---|
| 提示词文件 | `prompts/prefill_v2.md`（带版本号与变更记录） |
| 输出 JSON Schema | `schema/prefill_output.schema.json`（draft 2020-12） |
| 60 条虚构评测集（JSONL） | `data/eval_set_60.jsonl`（供给 25 / 需求 25 / 无效 10） |
| 评测脚本 | `tools/eval.py`、`pkg/eval_helpers.py` |
| 评测报告 | `docs/eval_report.md` + 逐条结果表 `docs/eval_results.csv` |
| README | 本文件 |

另外附带：`schema/tag_dictionary.json`（八分类 + 30 个行业标签的字典）、
`data/llm_raw_outputs.jsonl`（真实模型原始输出，用于离线复算）、
`tools/llm_runner.py`（想现场重跑时用，需要 `DEEPSEEK_API_KEY`）。

## 3. 三种数据源

| `--source` | 说明 | 需要 key |
|---|---|---|
| `replay`（默认） | 回放随包的模型原始输出并复算指标。**交付报告用的就是这个。** | 否 |
| `baseline` | 零依赖规则实现。作为模型效果的对照下限，同时也保证无 key 时可用。 | 否 |
| `live` | 现场调用模型。 | 是（`DEEPSEEK_API_KEY`） |

## 4. 管线与降级

```
输入 → 提示词 → 模型 → JSON Schema 校验 → 业务护栏 → 合格则返回
                                    ↓ 不合格
                              重试 1 次（带首轮输出 + 校验错误 + 固定修复指令）
                                    ↓ 仍不合格
                              返回降级结果（title = 输入前 30 字，degraded=true）
```

业务护栏检查三件事（这些是 JSON Schema 表达不了、但工单明确要求的）：
`industry_tags` 是否越出字典、正文是否含联系方式、正文是否出现源文本里没有的金额。
**任何一条不过都走同样的「重试 → 降级」，绝不把不合格结果当成功返回。**

## 5. 提示词的两次迭代（为什么是 v2）

v1 在 60 条评测集上有 4 条自创了字典外的标签（`软件开发`、`企业服务`、`市场营销`、`快消品`、`会展`），
违反「标签必须取自字典」。v2 把 30 个标签**逐字写进提示词**，并补了一段「输出前自检」清单。
改后重跑，越界标签归零。原始输出都留在 `data/llm_raw_outputs_v1.jsonl` 供对照。

## 6. 指标口径（写死，避免随结果变）

- `type` 准确率 = 正确条数 / 60（含 10 条无效输入，其期望就是 `null`）
- `category` 准确率 = 正确条数 / 50（无效输入没有 category，不进分母）
- 标签全部来自字典 = 越界条数为 0
- 输出含联系方式 = 命中条数为 0
- 编造金额 = 输出出现、源文本没有的金额条数为 0
- 无效输入 = 10 条中 `type=null` 且 `reject_reason` 非空的条数（目标 10/10）

## 7. 数据与保密

全部为虚构数据：无真实企业名、人名、手机号、邮箱、网址。
包内 `python tools/pii_scan.py` 扫描手机号、身份证、邮箱、银行卡与常见真实企业名，
期望 `hits=0`（会逐条打印跳过名单，不用静默跳过换好看的 0）。
密钥只从环境变量读取（`DEEPSEEK_API_KEY`），包内不含任何密钥。

## 8. 对接点（工单【依赖】为「无」，以下为集成时须替换之处）

| 位置 | 现状 | 集成时换成 |
|---|---|---|
| 模型调用 `tools/llm_runner.py` | 直连 DeepSeek 兼容接口 | 换成平台网关（如 S5-GW 系列工单产出的适配器层） |
| 行业标签字典 `schema/tag_dictionary.json` | 30 个行业标签的示例字典 | 换成平台的正式标签体系（改这一个文件即可，提示词与校验都从它读） |
| 审核队列 | 本单不实现，草稿只返回给调用方 | 资源提交后入员工审核队列（由小程序端工单负责） |
