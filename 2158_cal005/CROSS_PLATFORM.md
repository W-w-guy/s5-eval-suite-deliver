# 跨平台验证

两套环境各跑一遍 `python verify.py`，日志随包：`docs/verify_win.log`、`docs/verify_ubuntu.log`。

| 项 | Windows 11 | Ubuntu 22.04 |
|---|---|---|
| Python | 3.11.7 | 3.12.3 |
| PyYAML | 6.0.3 | 6.0.x |
| pyarrow | 26.0.1 | 26.0.1 |
| verify 结果 | **15/15 PASS** | **16/16 PASS** |
| SKIP | 0 | 0 |
| 全量测试 | 38 passed | 38 passed |
| 变异 | 18/18 抓到 | 18/18 抓到 |
| AC4 耗时 | 7.90 s | **5.82 s** |

## 为什么条数不同（15 vs 16）

包里**不带** 10 万行性能夹具 `data/snapshots_perf.jsonl`（21 MB，压进去会让交付包臃肿），
由 `tools/gen_fixtures.py --perf` 现场生成，固定种子、结果确定。

- Windows 侧在打包前已生成过一次，跑 verify 时文件还在 → 不触发「生成夹具」那条断言，故 15 条。
- Ubuntu 侧是全新解压、无该文件 → 触发生成 → 多出「生成 10 万行性能夹具」1 条，故 16 条。

两边的规则性断言完全一致（同为 38 passed、18/18 变异、SKIP 0），差异只是这条准备动作。

## 平台差异上值得记的一点

Ubuntu 侧 `pip install pyarrow` 后首次 import 报
`ImportError: pyarrow requires NumPy 2.0 or newer, found 1.26.4`，
升级 numpy 到 2.5.5 后正常（该机 scipy 1.11.4 因此出现版本冲突告警，但本单不用 scipy）。
**这是环境问题不是交付件问题**——包内 `requirements.txt` 已写明 `pyarrow>=14.0`，
买家环境若已有旧 numpy，按提示升级即可。README 第 8 节也写明：不需要 parquet 时可把
`--out` 改成 `.csv` / `.jsonl`，这两条路径零额外依赖。

## 产物可复现性

- 快照夹具由固定种子 `random.Random(20261130)` 生成，两侧重新生成后逐行相同。
- 同一份快照 + 同一份 weights.yaml，两侧算出的 score 逐行相同（AC1 在两侧都做逐行比对）。
- 计数类数字（如 PII 的 `scanned=`）会随目录内文件数变化（Windows 37 / Ubuntu 32），
  判据只看 `hits=0`，不看 scanned 的具体值。
