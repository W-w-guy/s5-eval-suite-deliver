# DATA_PROVENANCE — 数据来源与可复核性

本包不含任何真实厂商接口响应、真实组织或个人信息。全部 fixture 为**虚构数据**，
由包内脚本现场生成，可按下面的命令逐字节复现。

## 一、数据从哪来

| 项 | 说明 |
|---|---|
| 生成脚本 | `tools/gen_fixtures.py` |
| 脚本 sha256 | `9473e5af651884f33335143a2798308109e7cd94726dde194ddcfbe575fe4790` |
| 随机源 | **无**。三家厂商的响应体全部写成脚本里的字面量常量（ALPHA/BETA/GAMMA），不含 `random`、`uuid4`、时间戳等不可复现量 |
| 重跑命令 | `python tools/gen_fixtures.py` |
| 产出规模 | 18 个文件 = 3 家厂商 × 6 个场景 |
| 覆盖场景 | normal / no_usage / truncated / filtered / tool_calls / upstream_error |

fixture 与上游是否存在真实厂商无关：字段路径是我按「差异归一」这个工单目标**刻意设计成三家互不相同**的
（usage 位置、错误体结构、finish_reason 取值各异）。若三家字段本就相同，"归一后结构一致"这条 AC 将失去意义。
厂商名一律用 alpha / beta / gamma 代号，不使用任何真实厂商名称或真实模型名。

## 二、生成脚本与被测代码相互独立

`tools/gen_fixtures.py` **不 import** `gateway/` 下任何模块，这由 `tests/test_ac4_no_sdk.py` 的 AST 扫描与
`verify.py` 的打包幂等检查共同覆盖。这样「适配器把 fixture 归一成什么」与「fixture 长什么样」是两条独立路径，
避免出现"期望输出由被测实现自己生成"的自证自话。

## 三、脱敏扫描

`tools/pii_scan.py` 对包内可扫描文件逐条匹配手机号、身份证、邮箱、银行卡等模式：

- 扫描文件数：41
- 命中数：**0**

扫描器本身有效（不是正则写错恒不命中），由 `tools/selftest_pii.py` 自证：
每条模式各有一条违规样例必须被命中，正常业务文本必须 0 命中，实测 **SELFTEST 5/5 命中 | 误报 0**。
该自测同时被 `verify.py` 当硬门（第 1 条），所以 hits=0 不是静默跳过得来的。

注：`scanned=41` 会随运行产物数量变化（跑过 pytest 后 `__pycache__` 等不会进入扫描范围，
但工具自身有排除清单）；可复现的判据是 **hits=0**，不是 41 这个数字。

## 四、复核方式

```
python tools/selftest_pii.py      # 期望 SELFTEST 5/5 命中 | 误报 0
python tools/gen_fixtures.py      # 重出 18 个 fixture，WROTE 18 个
python tools/pii_scan.py          # 期望 hits=0
```
