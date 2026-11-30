# 数据来源

| 项 | 说明 |
|---|---|
| 数据来源 | 全部虚构，由本包代码与配置在运行时构造，不引用任何外部数据集 |
| 生成脚本 | `configs/matchmaking.json`、`configs/procurement_demo.json`（配置）；测试夹具在 `tests/conftest.py::new_opp` 内构造 |
| 种子 | 无随机数；企业 id、站点、时间戳都由固定字面量或运行时时钟产生 |
| 重跑命令 | `python -m pytest -v`、`python verify.py` |
| 产出规模 | 27 条测试、2 份配置（各 6 阶段）、10 个接口路径 |
| PII 扫描 | `python tools/pii_scan.py` → scanned=26、hits=0 |
| 真实数据 | 不使用、不接触。工单要求只用虚构测试数据 |
