# CROSS_PLATFORM — 双平台实跑

同一份 zip（`s2054.zip`，sha256 见交付说明与分发页，包内不写自身哈希）解压到**全新空目录**后，在两个平台各跑一遍。两侧执行的命令完全相同：`python verify.py`。

## 环境

| 平台 | Python | 解压目录 | 备注 |
| --- | --- | --- | --- |
| Windows 11 | 3.11.7 | 全新临时目录 | 本机 |
| Ubuntu 24.04 | 3.12.3 | 全新临时目录 | 无 node、无数据库、无网络 |

## 两侧结果

| 项 | Windows | Ubuntu |
| --- | --- | --- |
| `verify.py` | **SUMMARY 11/11 PASS** | **SUMMARY 11/11 PASS** |
| 全量 pytest | 35 passed | 35 passed |
| 变异自测 | CAUGHT 10 / MISSED 0 / INVALID 0 | CAUGHT 10 / MISSED 0 / INVALID 0 |
| 性能 p95（2000 字 × 200 轮） | 3.35 ms（另一次 2.867 ms） | 2.32 ms |
| SKIP 数 | 0 | 0 |

日志原文：`verify_logs/WINDOWS_20261130.log`、`verify_logs/UBUNTU_20261130.log`。

## 性能差异说明

两侧 p95 分别为 3.35 ms（Windows）与 2.32 ms（Ubuntu），都在 20 ms 预算的 1/6 以下。跨平台差异不影响结论——预算余量足够大，任一平台单独跑都不会触线。

## 校验和

两平台在**跑完 verify 之后**再执行校验和比对（`docs/perf.json` 会被性能测试重写、`data/fixtures/cases.json` 会被夹具生成器重写，因此这两个文件**有意不列入** `SHA256SUMS`，理由写在 `SHA256SUMS` 的注释与 `ACCEPTANCE.md` 中）：

- Windows：`SHA256SUMS` 26 条，不一致 0
- Ubuntu：`SHA256SUMS` 26 条，不一致 0

## 不纳入 SHA256SUMS 的文件

- `SHA256SUMS` 自身 —— 列了会使 `sha256sum -c` 恒有 1 条 FAILED
- `docs/perf.json` —— 每次跑性能测试都重写，买家一跑就 mismatch
- `__pycache__/`、`.pytest_cache/` —— 可再生

## 结论

两平台零差异通过，无 SKIP，校验和两侧均全对。本单不依赖数据库、网络或浏览器，跨平台风险仅限文件系统与浮点计时精度，已由上述读数覆盖。
