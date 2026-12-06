# 跨平台验证

两套环境各跑一遍 `python verify.py`，日志随包：`docs/verify_win.log`、`docs/verify_ubuntu.log`。

| 项 | Windows 11 | Ubuntu 22.04 |
|---|---|---|
| Python | 3.11.7 | 3.12.3 |
| FastAPI | 0.162.0 | 0.162.4 |
| SQLAlchemy | 2.1.9 | 2.1.9 |
| verify 结果 | **15/15 PASS** | **15/15 PASS** |
| SKIP | 0 | 0 |
| 全量测试 | 46 passed | 46 passed |
| 变异 | 22/22 抓到 | 22/22 抓到 |
| PII | hits=0 | hits=0 |

**两侧条数完全一致**，无平台差异项。这一点对本单尤其重要：
修改幅度与采纳率都是纯整数运算（分母、分子、基点、分位数秩），不涉及浮点与本地化，
所以「同一份草稿在两平台算出同一个 bp」是设计上就该成立的，实测也成立。

## 可复现性

- 20 条草稿与手算表全部是字面量，无随机数；`tools/gen_drafts.py` 重跑结果逐字节相同。
- CSV 导出统一用 LF（测试里断言不含 `\r\n`），因此两平台的 CSV 可以逐字节比对。
- 计数类数字（如 PII 的 `scanned=`）会随目录内文件数变化（Windows 31 / Ubuntu 29），
  判据只看 `hits=0`，不看 scanned 的具体值。

## 环境说明

本单依赖仅 fastapi / sqlalchemy / pytest / httpx，两平台都是标准安装，未遇到版本冲突。
`alembic.ini` 按板上规则写成纯 ASCII（Alembic 用系统 locale 读它，中文注释会在跑迁移前就
UnicodeDecodeError）。实际建表走 `migrations/__init__.py::reset_and_migrate()`，
它先 drop 再 create，避免买家先跑 pytest 再跑迁移时撞 DuplicateTable。
