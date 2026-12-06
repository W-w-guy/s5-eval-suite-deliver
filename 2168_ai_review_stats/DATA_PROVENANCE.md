# 数据来源

| 项 | 说明 |
|---|---|
| 数据来源 | 全部虚构，由本包脚本在本地生成，不引用任何外部数据集，不接触真实草稿数据 |
| 生成脚本 | `tools/gen_drafts.py`（20 条草稿 + 手算表）。该脚本刻意不 import `editmetrics` 与 `app.stats_daily`，自己按 README 公式独立算一遍，以便与实现形成两条独立路径 |
| 种子 | 无随机数；20 条草稿与期望值全部为字面量，重跑结果逐字节相同 |
| 重跑命令 | `python tools/gen_drafts.py` 然后 `python tools/run_daily.py` |
| 产出规模 | 20 条草稿、7 个日汇总分组、手算表含 overall + 3 套分组（feature 3 值 / model 2 值 / schema_version 2 值）+ 四档计数 |
| PII 扫描 | `python tools/pii_scan.py` → scanned=31、hits=0；检测器自测 4/4 命中、0 误报 |
| 真实数据 | 不使用、不接触。工单要求只用虚构测试数据 |
| 与来源工单的关系 | 本单只读 S5-GW-027 的复核草稿表（`review_draft`），不写回；对接点见 README 第 6 节 |
