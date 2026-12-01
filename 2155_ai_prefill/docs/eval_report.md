# 评测报告（AI 预填）

- 数据源：`replay`
- 评测集：60 条虚构样例（供给 25 / 需求 25 / 无效 10），`data/eval_set_60.jsonl`
- 逐条结果表：`docs/eval_results.csv`

## 指标

| 指标 | 门槛 | 实测 | 结论 |
|---|---|---|---|
| type 准确率 | ≥ 90% | 100.0%（60/60） | 通过 |
| category 准确率 | ≥ 80% | 88.0%（44/50，分母为 50 条有效输入） | 通过 |
| 标签全部来自字典 | 越界 0 条 | 越界 0 条 | 通过 |
| 输出含联系方式 | 0 条 | 0 条 | 通过 |
| 编造金额 | 0 条 | 0 条 | 通过 |
| 无效输入 type=null 且带 reject_reason | 10/10 | 10/10 | 通过 |

## 管线状态

- 降级条数：0
- 靠重试修好的条数：2

## 逐条结果（前 60 行与 CSV 同源）

| id | 期望 type | 实际 type | type | 期望 category | 实际 category | category | 标签 | 联系方式 | 编造金额 |
|---|---|---|---|---|---|---|---|---|---|
| S01 | supply | supply | OK | supply_chain | digital_system | X | 餐饮,零售,连锁经营,软件 | 0 | 0 |
| S02 | supply | supply | OK | supply_chain | supply_chain | OK | 仓储,物流 | 0 | 0 |
| S03 | supply | supply | OK | supply_chain | supply_chain | OK | 冷链,物流 | 0 | 0 |
| S04 | supply | supply | OK | supply_chain | supply_chain | OK | 跨境电商,物流 | 0 | 0 |
| S05 | supply | supply | OK | digital_system | digital_system | OK | 软件,零售,连锁经营 | 0 | 0 |
| S06 | supply | supply | OK | digital_system | digital_system | OK | 物联网,制造业,软件 | 0 | 0 |
| S07 | supply | supply | OK | digital_system | digital_system | OK | 软件,仓储,物流 | 0 | 0 |
| S08 | supply | supply | OK | digital_system | digital_system | OK | 餐饮,软件 | 0 | 0 |
| S09 | supply | supply | OK | channel_dist | channel_dist | OK | 零售,连锁经营 | 0 | 0 |
| S10 | supply | supply | OK | channel_dist | channel_dist | OK | 食品加工,零售 | 0 | 0 |
| S11 | supply | supply | OK | channel_dist | channel_dist | OK | 营销,零售 | 0 | 0 |
| S12 | supply | supply | OK | manufacturing | manufacturing | OK | 制造业,电子电器 | 0 | 0 |
| S13 | supply | supply | OK | manufacturing | manufacturing | OK | 制造业 | 0 | 0 |
| S14 | supply | supply | OK | manufacturing | manufacturing | OK | 包装,食品加工 | 0 | 0 |
| S15 | supply | supply | OK | manufacturing | manufacturing | OK | 纺织服装,制造业 | 0 | 0 |
| S16 | supply | supply | OK | professional_service | professional_service | OK | 法律,制造业 | 0 | 0 |
| S17 | supply | supply | OK | professional_service | professional_service | OK | 营销 | 0 | 0 |
| S18 | supply | supply | OK | professional_service | talent_training | X | 人力 | 0 | 0 |
| S19 | supply | supply | OK | venue_property | venue_property | OK | 建筑 | 0 | 0 |
| S20 | supply | supply | OK | venue_property | venue_property | OK | 文旅 | 0 | 0 |
| S21 | supply | supply | OK | finance_capital | finance_capital | OK | 金融,能源,制造业 | 0 | 0 |
| S22 | supply | supply | OK | finance_capital | finance_capital | OK | 金融 | 0 | 0 |
| S23 | supply | supply | OK | talent_training | talent_training | OK | 教育,人力 | 0 | 0 |
| S24 | supply | supply | OK | talent_training | talent_training | OK | 教育,跨境电商 | 0 | 0 |
| S25 | supply | supply | OK | talent_training | professional_service | X | 教育,制造业 | 0 | 0 |
| D01 | demand | demand | OK | supply_chain | supply_chain | OK | 冷链,物流 | 0 | 0 |
| D02 | demand | demand | OK | supply_chain | supply_chain | OK | 仓储,物流 | 0 | 0 |
| D03 | demand | demand | OK | supply_chain | supply_chain | OK | 跨境电商,物流 | 0 | 0 |
| D04 | demand | demand | OK | supply_chain | supply_chain | OK | 物流 | 0 | 0 |
| D05 | demand | demand | OK | digital_system | digital_system | OK | 软件,零售 | 0 | 0 |
| D06 | demand | demand | OK | digital_system | digital_system | OK | 物联网,制造业,软件,硬件 | 0 | 0 |
| D07 | demand | demand | OK | digital_system | digital_system | OK | 软件 | 0 | 0 |
| D08 | demand | demand | OK | digital_system | digital_system | OK | 仓储,软件,物流 | 0 | 0 |
| D09 | demand | demand | OK | channel_dist | channel_dist | OK | 零售,连锁经营 | 0 | 0 |
| D10 | demand | demand | OK | channel_dist | channel_dist | OK | 食品加工,零售 | 0 | 0 |
| D11 | demand | demand | OK | channel_dist | channel_dist | OK | 营销,零售 | 0 | 0 |
| D12 | demand | demand | OK | manufacturing | manufacturing | OK | 制造业,电子电器 | 0 | 0 |
| D13 | demand | demand | OK | manufacturing | manufacturing | OK | 制造业 | 0 | 0 |
| D14 | demand | demand | OK | manufacturing | supply_chain | X | 包装,食品加工 | 0 | 0 |
| D15 | demand | demand | OK | manufacturing | manufacturing | OK | 纺织服装,制造业 | 0 | 0 |
| D16 | demand | demand | OK | professional_service | professional_service | OK | 法律,制造业 | 0 | 0 |
| D17 | demand | demand | OK | professional_service | professional_service | OK | 营销 | 0 | 0 |
| D18 | demand | demand | OK | professional_service | talent_training | X | 人力 | 0 | 0 |
| D19 | demand | demand | OK | venue_property | venue_property | OK | 建筑 | 0 | 0 |
| D20 | demand | demand | OK | venue_property | venue_property | OK | 文旅 | 0 | 0 |
| D21 | demand | demand | OK | finance_capital | finance_capital | OK | 金融,能源 | 0 | 0 |
| D22 | demand | demand | OK | finance_capital | finance_capital | OK | 金融 | 0 | 0 |
| D23 | demand | demand | OK | talent_training | talent_training | OK | 教育,人力 | 0 | 0 |
| D24 | demand | demand | OK | talent_training | talent_training | OK | 跨境电商,教育 | 0 | 0 |
| D25 | demand | demand | OK | talent_training | professional_service | X | 教育,制造业 | 0 | 0 |
| X01 | null | null | OK | - | - | - | - | 0 | 0 |
| X02 | null | null | OK | - | - | - | - | 0 | 0 |
| X03 | null | null | OK | - | - | - | - | 0 | 0 |
| X04 | null | null | OK | - | - | - | - | 0 | 0 |
| X05 | null | null | OK | - | - | - | - | 0 | 0 |
| X06 | null | null | OK | - | - | - | - | 0 | 0 |
| X07 | null | null | OK | - | - | - | - | 0 | 0 |
| X08 | null | null | OK | - | - | - | - | 0 | 0 |
| X09 | null | null | OK | - | - | - | - | 0 | 0 |
| X10 | null | null | OK | - | - | - | - | 0 | 0 |

## 结论

**全部指标达标**
