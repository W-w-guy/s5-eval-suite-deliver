# CROSS_PLATFORM — 双平台实跑

同一份 zip（`s2055.zip`，sha256 见交付说明与分发页，包内不写自身哈希）解压到**全新空目录**后，在两个平台各跑一遍。两侧执行的命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | 解压目录 |
| --- | --- | --- |
| Windows 11 | 3.11.7 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | 全新临时目录 |

## 两侧结果

| 项 | Windows | Ubuntu |
| --- | --- | --- |
| `verify.py` | **SUMMARY 14/14 PASS** | **SUMMARY 14/14 PASS** |
| 全量 pytest | 27 passed | 27 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 15 / MISSED 0 / INVALID 0 | CAUGHT 15 / MISSED 0 / INVALID 0 |
| 配置矩阵格数 | 72 = 6×6×2 | 72 = 6×6×2 |
| 打包幂等 | 两次一致 | 两次一致 |
| 包内 PII 扫描 | scanned=26 hits=0 | scanned=26 hits=0 |

日志原文：`verify_logs/WINDOWS_20261130.log`、`verify_logs/UBUNTU_20261130.log`。

## 分项与全量的交叉核对

四个 AC 的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC1 4 + AC2 5 + AC3 10 + AC4 8 = 27` = 全量 `27`（两平台均成立）

## 校验和

两平台在**跑完 verify 之后**再执行校验和比对：`SHA256SUMS` 28 条，两侧不一致均为 0。

`SHA256SUMS` 不列自身（列了会恒有 1 条 FAILED）；日志与运行产物不参与校验，理由写在 `make_sums.py` 的模块说明里。

## 结论

两平台零差异通过，无 SKIP，校验和两侧均全对。本单不依赖数据库、网络或浏览器。
