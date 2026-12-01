# CROSS_PLATFORM — 双平台实跑

同一份 zip（`gw_repair_pipeline.zip`，sha256 见交付说明，包内不写自身哈希）解压到
**全新空目录**后，两个平台各跑一遍。两侧命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | 解压目录 |
|---|---|---|
| Windows 11 | 3.11 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | `~/w2144`（全新空目录） |

不需要任何模型 API：30 条样例自带「不合格输出」与「修复后输出」，可离线确定性跑完整个流程。

## 两侧结果

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` | **SUMMARY 16/16 PASS \| SKIP 0** | **SUMMARY 16/16 PASS \| SKIP 0** |
| 全量 pytest | 51 passed | 51 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| 一次修复成功率 | 20/30 = 66.7% | 20/30 = 66.7% |
| 期望与实测不一致 | 0 条 | 0 条 |
| PII 扫描 | scanned=26 hits=0 | scanned=26 hits=0 |
| 校验和 | 26/26 OK | 26/26 OK |

## 强证据：两侧 verify 输出逐字节相同

两份日志各 923 字节、CR 计数为 0、sha256 均为
`dacd1c8d481a8b020ed16ac7f881c6ccf011faf8976ac8fea08964769550b03d`。

这比「两边都 PASS」更有说服力：说明修复流程、调用次数、用量累加、评测成功率
在两种 Python 版本（3.11 / 3.12）与两种文件系统下给出了完全一致的结果。

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。

## 分项与全量的交叉核对

六个分项的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC0 8 + AC1 9 + AC2 9 + AC3 7 + AC4 8 + AC5 10 = 51` = 全量 `51`（两平台均成立）

## 一条必须说明的差异：zip 字节不跨平台可比

两平台各自打包得到的 zip **字节不同**，但**大小相同、包内 25 个文件的内容逐条相同**
（`sha256sum -c SHA256SUMS` 全过）。原因是 zlib 的 deflate 实现在不同平台/版本下输出不同。

本包已固定 zip 条目的 `date_time` 与 `external_attr`，所以**同平台连打两次 sha256 相同**
——这条已进 verify 断言。跨平台的 zip 字节差异属正常现象。

所以：**跨平台要比的是包内文件内容，不是 zip 字节。**

（此处刻意不写具体 zip 哈希：本文件随仓库交付，写入具体值会在重新打包后对不上。）

## 校验和

两平台在**跑完 verify 之后**再执行 `sha256sum -c SHA256SUMS`：26 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身。评测报告 `docs/repair_report.md` 与逐条表 `docs/repair_results.csv`
**不进校验和**——它们由 `tools/eval_repair.py` 生成，虽然当前是确定性输出，
但保持「运行产物不参与校验」这条口径更稳妥，避免以后改动报告格式就引发假失败。

## 一条与本单相关的运行说明

变异测试会在临时副本里跑 20 次全量测试，每次都会打印一批 `FAILED` —— 那是
**故意改坏后测试变红**的预期现象。判据只看 `MISSED`：本次 `MISSED 0`。
