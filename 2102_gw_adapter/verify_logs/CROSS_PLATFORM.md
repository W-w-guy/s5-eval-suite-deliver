# CROSS_PLATFORM — 双平台实跑

同一份 zip（`gw_adapter_layer.zip`，sha256 见交付说明，包内不写自身哈希）解压到**全新空目录**后，
两个平台各跑一遍。两侧命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | 解压目录 |
|---|---|---|
| Windows 11 | 3.11 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | `~/w2102`（全新空目录） |

本包不发真实网络请求：全部走 httpx.MockTransport + 本地 fixture，因此不需要任何厂商 API key，
也不依赖网络可用性。

## 两侧结果

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` | **SUMMARY 15/15 PASS \| SKIP 0** | **SUMMARY 15/15 PASS \| SKIP 0** |
| 全量 pytest | 89 passed | 89 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 22 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| AC0 配置加载与校验 | 8 passed | 8 passed |
| AC1 归一后结构一致 | 21 passed | 21 passed |
| AC2 finish_reason 映射 | 28 passed | 28 passed |
| AC3 usage 缺失估算 | 17 passed | 17 passed |
| AC4 不 import 厂商 SDK | 7 passed | 7 passed |
| AC5 新增厂商只改配置 | 8 passed | 8 passed |
| finish_reason 映射条目 | MAPPINGS=15 | MAPPINGS=15 |
| PII 扫描 | scanned=41 hits=0 | scanned=41 hits=0 |
| 校验和 | 43/43 OK | 43/43 OK |

## 强证据：两侧 verify 输出逐字节相同

两份日志各 834 字节、CR 计数为 0、sha256 均为
`f2c8db5e7c3e6fb9914b645393d9de6028a58bcc49938613176fb2a434d893a9`。

这比「两边都 PASS」更有说服力：说明归一逻辑、映射表、估算器、测试计数在两种 Python 版本
（3.11 / 3.12）与两种文件系统下给出了完全一致的结果。

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。

## 分项与全量的交叉核对

六个分项的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC0 8 + AC1 21 + AC2 28 + AC3 17 + AC4 7 + AC5 8 = 89` = 全量 `89`（两平台均成立）

## 一条必须说明的差异：zip 字节不跨平台可比

两平台各自打包得到的 zip **字节不同**，但**大小相同、包内 43 个文件的内容逐条相同**
（`sha256sum -c SHA256SUMS` 全过）。原因是 zlib 的 deflate 实现在不同平台/版本下输出不同。

本包已固定 zip 条目的 `date_time` 与 `external_attr`，所以**同平台连打两次 sha256 相同**
——这条已进 verify 断言（「打包幂等」）。跨平台的 zip 字节差异属正常现象。

所以：**跨平台要比的是包内文件内容，不是 zip 字节。**

（此处刻意不写具体 zip 哈希：本文件随仓库交付，写入某个具体值会在重新打包后与交付的 zip
对不上，反而自相矛盾。最终 zip 的 sha256 由交付说明给出，那一处不在包内。）

## 校验和

两平台在**跑完 verify 之后**再执行 `sha256sum -c SHA256SUMS`：43 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身（列了会恒有 1 条 FAILED）。fixture 是确定性产物（固定字面量写出），
连跑两次字节相同，因此进校验和。

## 一条与本单相关的运行说明

变异测试会在临时副本里跑 22 次全量测试，每次都会打印一批 `FAILED` —— 那是**故意改坏后测试变红**
的预期现象。判据只看 `MISSED`：本次 `MISSED 0`，即没有一处改坏能蒙混过关。
