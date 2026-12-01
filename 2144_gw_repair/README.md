# 结构化输出不合格时的修复重试与 422 兜底

模型输出的 JSON 不合格时，按固定流程修：**同模型修一次 → 换备用模型重生成一次 → 仍不合格返回 422**。
绝不把不合格 JSON 当作成功返回。

## 1. 快速复核

```bash
pip install -r requirements.txt
python tools/gen_bad_samples.py     # 重新生成 30 条虚构不合格样例（幂等）
python tools/eval_repair.py         # 复算一次修复成功率，出报告
python -m pytest -v                 # 51 条用例
python verify.py                    # 一键复跑：AC + 变异 + PII + 打包幂等
```

不需要任何模型 API：30 条样例自带「不合格输出」与「修复后输出」，可离线确定性地跑完整个流程。

## 2. 修复流程（与工单原文逐条对应）

```
首次调用（primary 模型）
   ├─ 合格 → 返回，attempts=1，repaired_at_step=null
   └─ 不合格
        ↓
   第 1 次额外调用：同模型修复
   消息 = 原脱敏消息（逐字）+ 不合格输出原文 + 前 5 条校验错误 + 固定指令
   ├─ 合格 → 返回，attempts=2，repaired_at_step=1
   └─ 不合格
        ↓
   第 2 次额外调用：下一个备用模型重新生成（用原始消息，不是修复消息）
   ├─ 合格 → 返回，attempts=3，repaired_at_step=2
   └─ 不合格 → 抛 GwError(422, SCHEMA_VALIDATION_FAILED)，记日志 status=schema_invalid
```

三条硬约束：
- **额外调用最多 2 次**（`MAX_EXTRA_CALLS=2`，对应 `MAX_ATTEMPTS=3`，两者一致性有断言）
- **第一次修复必须用同一个模型**（工单原文）
- **所有调用的 token 全部计入用量**，含失败路径

## 3. 交付物

| 工单【交付物】 | 本包文件 |
|---|---|
| 修复流程代码 | `gateway/repair.py`、`gateway/schema_check.py`、`gateway/types.py` |
| 修复提示词文件 | `prompts/gw_repair.md`（版本号 gw-repair-v1） |
| 30 条虚构不合格样例 | `data/bad_samples_30.jsonl` |
| 修复成功率评测报告 | `docs/repair_report.md` + 逐条表 `docs/repair_results.csv` |
| 单元测试 | `tests/` 51 条 |

## 4. 评测口径

- 分母 = **30**（全部样例，含 10 条「输出不是 JSON」的）
- 分子 = 仅第 1 次修复（同模型）就修成合格的条数
- 把结构崩坏的样例排除出分母会让成功率虚高，本包不这么做

样例按缺陷分四桶：A 字段缺失/多余（8）、B 类型/枚举越界（8）、C 长度越界（4）、
D 结构崩坏（10）。A/B/C 期望可一次修好，D 期望修不好——所以成功率不可能是 100%，
这个指标才有信息量。**手写期望与实测不一致时，报告会逐条列出，不抹平。**

## 5. 错误响应

```json
{
  "status": "schema_invalid",
  "code": "SCHEMA_VALIDATION_FAILED",
  "message": "两次修复后仍不符合 Schema",
  "errors": ["$: 缺少必填字段 'category'", "..."]
}
```
HTTP 状态 **422**。调用日志同时记录 `status=schema_invalid`、`attempts`、`usage`、
以及每一步的校验错误（`errors` 数组长度为 3 表示三步都失败）。

## 6. 校验错误文案为什么要归一

官方 `jsonschema` 报 `'category' is a required property`（英文），
本包内置校验器报 `缺少必填字段 'category'`（中文），**顺序也不同**。
修复轮会把「前 5 条错误」原样发给模型——两轨文案不同意味着同一份数据在不同机器上
得到不同的修复提示，成功率和 prompt 长度都不可复现。

所以 `gateway/schema_check.py::normalize_errors` 把两轨的错误统一成同一套中文文案、
按 schema 里 `required` 的顺序排序，并有测试断言两轨在 30 条样例上**逐字相同**。

## 7. 数据与保密

30 条样例全部虚构：正文是自撰的资源发布文案，无真实企业名、人名、手机号、邮箱、网址。
`python tools/pii_scan.py` 期望 `hits=0`（跳过文件逐条打印）。

## 8. 对接点

| 位置 | 现状 | 集成时换成 |
|---|---|---|
| `provider` 参数 | 测试里是回放样例的假模型 | 换成网关适配器（如 S5-GW-004 产出的 `OpenAICompatibleAdapter`） |
| 备用模型 | 构造参数 `fallback_model` | 按厂商配置择一 |
| 输出 Schema | `schema/draft_output.schema.json` | 换成实际业务 Schema（改这一个文件即可） |
| 复核队列 | 本单不实现，合格结果返回给调用方 | 所有产出仍须入复核队列，本包不直接对外发送 |
| 配额扣减 | 本单只**上报**用量，不扣减 | 配额与计费属网关侧其他工单 |

## 9. AI 不计算金额

本包不解析、不计算、不换算任何金额字段。`description` 等文本字段原样透传，
不做金额抽取或推断。
