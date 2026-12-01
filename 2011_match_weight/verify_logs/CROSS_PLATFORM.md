# CROSS_PLATFORM — 双平台实跑（PostgreSQL 档）

同一份 zip（`match_weight_replay.zip`，sha256 见交付说明，包内不写自身哈希）解压到
**全新空目录**后，两个平台各跑一遍。两侧命令完全相同：`python verify.py --require-pg`
（缺 PostgreSQL 直接判 FAIL，不跳过）。

## 环境

| 平台 | Python | PostgreSQL | 解压目录 |
|---|---|---|---|
| Windows 11 | 3.11 | **16.2**（x86_64-pc-mingw64） | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | **16.15**（Ubuntu 16.15-0ubuntu0.24.04.1） | `~/w2011`（全新空目录） |

两侧连的是各自本机的真 PostgreSQL，连接串均由 `DATABASE_URL` 提供。

## 两侧结果

| 项 | Windows (PG 16.2) | Ubuntu (PG 16.15) |
|---|---|---|
| `verify.py --require-pg` | **SUMMARY 26/26 PASS \| SKIP 0** | **SUMMARY 26/26 PASS \| SKIP 0** |
| 全量 pytest | 41 passed | 41 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0 | 同左 |
| 原生 uuid / timestamptz | NATIVE_OK=7/7 | NATIVE_OK=7/7 |
| 「只能一个 active」是唯一索引 | is_unique=yes | is_unique=yes |
| 索引是部分索引（带 WHERE） | is_partial=yes | is_partial=yes |
| downgrade 删净业务表 | dropped=3 | dropped=3 |
| 降级后可再升级 | reupgrade=yes | reupgrade=yes |
| PII 扫描 | scanned=25 hits=0 | scanned=25 hits=0 |
| 校验和 | 27/27 OK | 27/27 OK |

## 两侧日志的差异只有一处，且可解释

两份日志均为 31 行，差异**只有第一行的 PostgreSQL 小版本号**：

```
-[PASS] PostgreSQL 16 已连接  server_version=16.2
+[PASS] PostgreSQL 16 已连接  server_version=16.15
```

其余 30 行逐行相同——包括全部分项用例数、变异统计、索引 DDL 判定结论。
也就是说：迁移建出来的 schema、部分唯一索引的行为、replay 的确定性，
都不依赖 PostgreSQL 的具体小版本。

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。

## 分项与全量的交叉核对

五个分项的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC0 8 + AC1 10 + AC2 8 + AC3 11 + AC4 4 = 41` = 全量 `41`（两平台均成立）

## 一条必须说明的差异：zip 字节不跨平台可比

两平台各自打包得到的 zip **字节不同**，但**大小相同、包内 27 个文件的内容逐条相同**
（`sha256sum -c SHA256SUMS` 全过）。原因是 zlib 的 deflate 实现在不同平台/版本下输出不同。

本包已固定 zip 条目的 `date_time` 与 `external_attr`，所以**同平台连打两次 sha256 相同**
——这条已进 verify 断言。跨平台的 zip 字节差异属正常现象。

所以：**跨平台要比的是包内文件内容，不是 zip 字节。**

（此处刻意不写具体 zip 哈希：本文件随仓库交付，写入具体值会在重新打包后对不上。）

## 校验和

两平台在**跑完 verify 之后**再执行 `sha256sum -c SHA256SUMS`：27 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身（列了会恒有 1 条 FAILED）。

## 一条与本单相关的运行说明

变异测试会在临时副本里跑 20 次全量测试，每次都会打印一批 `FAILED` —— 那是
**故意改坏后测试变红**的预期现象。判据只看 `MISSED`：本次 `MISSED 0`。
