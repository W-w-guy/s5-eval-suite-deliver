# CROSS_PLATFORM — 双平台实跑

同一份 zip（`match_replay_tool.zip`，sha256 见交付说明，包内不写自身哈希）解压到
**全新空目录**后，两个平台各跑一遍。两侧命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | pyarrow / numpy | 解压目录 |
|---|---|---|---|
| Windows 11 | 3.11 | 26.0.1 / 2.2.6 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | 26.0.1 / 2.5.5 | `~/w2186f`（全新空目录） |

不需要网络与任何外部服务：评估集随包生成，pyarrow 只用于写 parquet。

## 两侧结果

| 项 | Windows | Ubuntu |
|---|---|---|
| `verify.py` | **SUMMARY 14/14 PASS \| SKIP 0** | **SUMMARY 14/14 PASS \| SKIP 0** |
| 全量 pytest | 35 passed | 35 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| AC1 生产权重重放 | min Kendall tau = 1.000000 | 同 |
| 输出规模 | 100 卡 / 4000 对 | 同 |
| AC2 坏权重退出码 | 2，且未写文件 | 同 |
| PII 扫描 | scanned=21 hits=0 | scanned=21 hits=0 |
| 校验和 | 26/26 OK | 26/26 OK |

## 强证据：两侧 verify 输出逐字节相同

两份日志各 **883 字节**、CR 计数为 0、sha256 均为
`d40479bb6ad3a2b10f523e23d9cfda118308edc5550f7597bb8ece0691dadfa9`。

这比「两边都 PASS」更有说服力：说明打分、排序、tie-break、Kendall tau、权重校验、
退出码在两种 Python 版本（3.11 / 3.12）与两种 numpy（2.2.6 / 2.5.5）下给出了
完全一致的结果。

> 为了做到这一点，生成脚本打印的是**相对路径**且把分隔符统一成 `/`。
> 早先直接打印绝对路径时，两侧日志必然差一行（`E:\...` vs `/home/...`）——
> 那种差异虽然无害，但会让「逐字节比对」这条证据失效，所以改掉了。

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。

## 分项与全量的交叉核对

三个 AC 的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC1 7 + AC2 15 + AC3 13 = 35` = 全量 `35`（两平台均成立）

## 一条必须说明的差异：zip 字节不跨平台可比

两平台各自打包得到的 zip **字节不同**，但**大小相同、包内 26 个文件的内容逐条相同**
（`sha256sum -c SHA256SUMS` 全过）。原因是 zlib 的 deflate 实现在不同平台/版本下输出不同。

本包已固定 zip 条目的 `date_time` 与 `external_attr`，所以**同平台连打两次 sha256 相同**
——这条已进 verify 断言。跨平台的 zip 字节差异属正常现象。

## 校验和

两平台在**跑完 verify 之后**再执行 `sha256sum -c SHA256SUMS`：26 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身。两个评估集 jsonl 进校验和——它们是确定性生成物（无随机数），
每次重跑字节相同。

## 关于 Ubuntu 上的 numpy

Ubuntu 侧 pyarrow 26.0.1 要求 numpy ≥ 2.0，而系统原有 1.26.4，import 时即失败
（`ImportError: pyarrow requires NumPy 2.0 or newer`）。按 `requirements.txt` 的说明
`pip install --upgrade "numpy>=2.0"` 后正常。该机 scipy 1.11.4 会报版本冲突告警，
本包不使用 scipy，可忽略。
