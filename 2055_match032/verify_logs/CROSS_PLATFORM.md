# CROSS_PLATFORM — 双平台实跑（PostgreSQL 档）

同一份 zip（`s3_match_032_opp_stage_machine.zip`，sha256 见交付说明，包内不写自身哈希）解压到**全新空目录**后，在两个平台各跑一遍。两侧执行的命令完全相同：`python verify.py --require-pg`（缺 PostgreSQL 直接判 FAIL，不跳过）。

## 环境

| 平台 | Python | PostgreSQL | 解压目录 |
| --- | --- | --- | --- |
| Windows 11 | 3.11 | **16.2**（x86_64-pc-mingw64） | 全新临时目录 |
| Ubuntu 24.04 | 3.12.3 | **16.15**（Ubuntu 16.15-0ubuntu0.24.04.1） | `~/w2055`（全新空目录） |

两侧连的是各自本机的真 PostgreSQL，连接串均由 `DATABASE_URL` 环境变量提供。

## 两侧结果

| 项 | Windows (PG 16.2) | Ubuntu (PG 16.15) |
| --- | --- | --- |
| `verify.py --require-pg` | **SUMMARY 29/29 PASS \| SKIP 0** | **SUMMARY 29/29 PASS \| SKIP 0** |
| 全量 pytest | 35 passed | 35 passed |
| 跳过用例 | 0 | 0 |
| 变异自测 | CAUGHT 20 / MISSED 0 / INVALID 0 | CAUGHT 20 / MISSED 0 / INVALID 0 |
| 持久层列类型 | NATIVE_OK=8/8 | NATIVE_OK=8/8 |
| downgrade 删净业务表 | dropped=4 | dropped=4 |
| 降级后可再升级 | reupgrade=yes | reupgrade=yes |
| 配置矩阵格数 | 72 = 6×6×2 | 72 = 6×6×2 |
| 打包幂等 | 两次一致 | 两次一致 |
| 包内 PII 扫描 | scanned=34 hits=0 | scanned=34 hits=0 |

日志原文：`verify_logs/WINDOWS_20261201.log`、`verify_logs/UBUNTU_20261201.log`。
两份日志字节数相差 1，原因是 `SERVER_VERSION` 一行分别为 `16.2` 与 `16.15`（多一个字符），其余行逐行相同。

## 分项与全量的交叉核对

六个分项的用例数之和必须等于全量，否则漏跑文件不会被发现：

`AC0 6 + AC1 4 + AC2 5 + AC3 10 + AC4 8 + AC5 2 = 35` = 全量 `35`（两平台均成立）

## 校验和

两平台在**跑完 verify 之后**再执行校验和比对：`SHA256SUMS` 36 条，两侧 FAILED 均为 0。

`SHA256SUMS` 不列自身（列了会恒有 1 条 FAILED）；日志与运行产物不参与校验，理由写在 `make_sums.py` 的模块说明里。

## 结论

两平台在各自本机的真 PostgreSQL 16 上零差异通过，无 SKIP。持久层读数（server_version、alembic_version、information_schema 列类型、downgrade 残留数）两侧一致，说明迁移与列类型不依赖特定 PG 小版本。

## 一条实测记录（供复核者参考）

在 Ubuntu 上第一次解压时曾出现 `ACCEPTANCE.md: FAILED`，排查结论是**上一轮解压残留**导致 `SHA256SUMS` 未覆盖（该文件 sha 与包内一致，只是清单是旧的）。改为解压到全新空目录后 36/36 全 OK。这也是本文件强调「全新空目录」的原因。
