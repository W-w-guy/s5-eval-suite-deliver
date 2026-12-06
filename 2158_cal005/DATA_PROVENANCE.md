# 数据来源

| 项 | 说明 |
|---|---|
| 数据来源 | 全部虚构，由本包脚本在本地生成，不引用任何外部数据集，不接触真实企业数据 |
| 生成脚本 | `tools/gen_fixtures.py`（快照夹具）；生成器刻意不 import `healthscore`，以便与重算工具形成两条独立路径 |
| 种子 | `random.Random(20261130)` 固定种子；`company_pid`、日期、子项原始值全部可复现 |
| 重跑命令 | `python tools/gen_fixtures.py --perf` 然后 `python -m cal replay-health --weights configs/weights_production.yaml --snapshots data/snapshots_perf.jsonl --out out.parquet` |
| 产出规模 | 快照夹具 200 行（全字段）+ 124 行（含缺失）+ 10 万行（性能，现场生成不进包）；工具输出列 15 列 |
| PII 扫描 | `python tools/pii_scan.py` → scanned=34、hits=0；检测器自测 4/4 命中、0 误报 |
| 真实数据 | 不使用、不接触。工单要求只用虚构测试数据 |
| 与 CRM 的关系 | 本单只读 S2-CRM 的**快照**（jsonl/csv/sqlite 三种来源），不调在线接口；对接点见 README 第 8 节 |
