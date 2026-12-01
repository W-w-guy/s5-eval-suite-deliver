# CROSS_PLATFORM — 双平台实跑（离线可复跑，不需要 API key）

同一份 zip（`ai_prefill_eval.zip`，101016 字节，sha256 见交付说明，包内不写自身哈希）
解压到**全新空目录**后，在两个平台各跑一遍。两侧命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | 解压目录 |
|---|---|---|
| Windows 11 | 3.11 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | `~/w2155`（全新空目录） |

## 两侧结果

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` | **SUMMARY 15/15 PASS \| SKIP 0** | **SUMMARY 15/15 PASS \| SKIP 0** |
| 全量 pytest | 31 passed | 31 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 12 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| type 准确率 | 100.0%（60/60） | 100.0%（60/60） |
| category 准确率 | 88.0%（44/50） | 88.0%（44/50） |
| 标签越界 / 联系方式 / 编造金额 | 0 / 0 / 0 | 0 / 0 / 0 |
| 无效输入 | 10/10 | 10/10 |
| PII 扫描 | scanned=34 hits=0 | scanned=34 hits=0 |
| 校验和 | 36/36 OK | 36/36 OK |

## 强证据：两侧 verify 输出逐字节相同

两份日志各 917 字节、CR 计数为 0、sha256 均为
`761058a51dbd78ffac97c13b497650c3900ca902fc6ff0df23f09c7ac6c6d018`。

这比「两边都 PASS」更有说服力：说明指标计算、报告生成、测试计数在两种 Python 版本
（3.11 / 3.12）与两种文件系统下给出了完全一致的结果。

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。

## 分项与全量的交叉核对

四个 AC 的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC1 8 + AC2 12 + AC3 6 + AC4 5 = 31` = 全量 `31`（两平台均成立）

## 一条必须说明的差异：zip 字节不跨平台可比

两平台各自打包得到的 zip **字节不同**，但**大小相同、包内 36 个文件的内容逐条相同**
（`sha256sum -c SHA256SUMS` 全过）。原因是 zlib 的 deflate 实现在不同平台/版本下输出不同。

本包已固定 zip 条目的 `date_time` 与 `external_attr`，所以**同平台连打两次 sha256 相同**
——这一条已进 verify 断言（「打包幂等」）。跨平台的 zip 字节差异属正常现象。

所以：**跨平台要比的是包内文件内容，不是 zip 字节。** 买家在别的平台重打包得到不同的
zip sha 是预期行为，用 `sha256sum -c SHA256SUMS` 即可验证内容一致。

（此处刻意不写具体 zip 哈希：本文件随仓库交付，若写入某个具体值，重新打包后就会与
交付的 zip 对不上，反而自相矛盾。最终 zip 的 sha256 由交付说明给出，那一处不在包内。）

## 校验和

两平台在**跑完 verify 之后**再执行 `sha256sum -c SHA256SUMS`：36 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身（列了会恒有 1 条 FAILED）。评测报告 `docs/eval_report.md` 与逐条表
`docs/eval_results.csv` **进校验和**——它们是确定性产物（replay 数据源固定，连跑两次 sha256
相同），买家改坏一个字节就能被发现。
