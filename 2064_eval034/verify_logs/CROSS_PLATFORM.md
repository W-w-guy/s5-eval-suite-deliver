# CROSS_PLATFORM — 双平台实跑

同一份 zip（`s2064.zip`，sha256 见交付说明与分发页，包内不写自身哈希）解压到**全新空目录**后，在两个平台各跑一遍。两侧命令完全相同：`python tools/verify.py`。

## 环境

| 平台 | Python | 解压目录 |
| --- | --- | --- |
| Windows 11 | 3.11.7 | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | 全新临时目录 |

## 两侧结果

| 项 | Windows | Ubuntu |
| --- | --- | --- |
| `tools/verify.py` | **SUMMARY 43/43 PASS** | **SUMMARY 43/43 PASS** |
| 全量 pytest | 50 passed | 50 passed |
| 变异自测 | CAUGHT 13 / MISSED 0 / INVALID 0 | CAUGHT 13 / MISSED 0 / INVALID 0 |
| PII 扫描 | scanned=28 hits=0 | scanned=28 hits=0 |

日志原文：`verify_logs/WINDOWS_20261130.log`、`verify_logs/UBUNTU_20261130.log`。

## 断言输出带 AC 锚点

每条断言行的前缀形如 `[PASS] [AC1] V03 …`：内部编号 V01…V43 保留，同时标出它归属哪条验收标准，复核人（以及自动预检）可以把结论直接对到 AC 上，而不必去猜 V 编号属于哪条。

## 分项与全量交叉核对

四个 AC 的断言数之和必须等于全量，否则漏跑不会被发现：

`AC1 9 + AC2 8 + AC3 8 + AC4 17 = 42`，加场景总览 `V01` 一条 = 全量 `43`（两平台均成立）

## 校验和

两平台在**跑完 verify 之后**再执行校验和比对：`SHA256SUMS.txt` 29 条，不一致 0。

不纳入校验和的内容及原因：

- `SHA256SUMS.txt` 自身 —— 列了会使 `sha256sum -c` 恒有 1 条 FAILED
- `verify_logs/` —— 实跑日志快照，随运行变化
- `data/` 下由 `pkg/engine.py` 重算的运行记录 —— 生成物
- `__pycache__/`、`.pytest_cache/` —— 可再生

## 结论

两平台零差异通过，无 SKIP，校验和两侧均全对。本单不依赖数据库、网络或浏览器。
