# 健康分离线重算器（cal replay-health）

按任意候选权重与生命周期阈值重放历史快照，算出每家企业当时的健康分与状态，
用于「改权重前先看影响面」：同一批快照跑两套权重，逐行对比即可。

**核心约束：不复制公式。** 标准化、加权、缺失策略、状态判定只在 `healthscore/`
（生产同一实现）里写一遍，本工具 `cal/` 只做编排。`tools/check_no_dup.py` 用 AST
扫描 `cal/`，出现权重乘法或百分制除法即判红。

## 1. 运行

```bash
pip install -r requirements.txt
python -m cal replay-health --weights configs/weights_production.yaml \
    --snapshots data/snapshots_full.jsonl --out out.parquet
# 装成本命令后也可直接：
pip install -e . && cal replay-health --weights ... --snapshots ... --out ...
```

`--snapshots` 支持三种来源：`*.jsonl`（每行一条）、`*.csv`、`sqlite://<path>#<table>`。
`--out` 支持 `.parquet`（需 pyarrow）/ `.csv` / `.jsonl`（后两者零依赖）。

退出码：`0` 成功 / `2` 配置非法（如权重之和≠100）/ `3` 数据非法 / `4` 输出失败。
**配置非法时不产出任何结果文件**，避免拿到半份报告。

## 2. weights.yaml 格式

```yaml
weights:            # 五项整数百分比，必须和为 100，非负
  event: 30
  interaction: 25
  resource: 20
  opportunity: 15
  space: 10
thresholds:         # 生命周期阈值，缺省 60 / 40 / 60
  active_min: 60
  silent_max: 40
  silent_days: 60
missing_policy: zero   # zero | renormalize
```

## 3. 公式（AC3 的判据）

子项归一化（`cap` = event 40 / interaction 50 / resource 20 / opportunity 10 / space 30）：

```
norm_i = min(100, raw_i / cap_i × 100)          raw_i = null 视为缺失
```

**`missing_policy: zero`** —— 缺失子项按 0 分计入，权重仍留在它身上：

```
score = Σ_i (w_i / 100) × norm_i                缺失项 norm_i = 0
```

**`missing_policy: renormalize`** —— 权重在可用子项之间按比例重新分配：

```
A   = { i | raw_i 非缺失 }
score = Σ_{i∈A} (w_i / Σ_{j∈A} w_j) × norm_i
若 A 为空（或无可用子项权重），score = 0
```

最终分：`score = ⌊score_exact + 1/2⌋`（四舍五入到整数，**不用 Python round 的银行家舍入**）。
内部全程 `fractions.Fraction` 精确运算，只在输出两位小数的贡献分时才落地浮点。

示例（生产权重，全部子项打满，resource 缺失）：

| 策略 | score | 说明 |
|---|---|---|
| `zero` | 80 | 30+25+0+15+10 |
| `renormalize` | 100 | 权重和 80，全打满 → 仍 100 |

## 4. 生命周期状态

```
silent : days_since_active ≥ silent_days  且  score ≤ silent_max
active : score ≥ active_min
warm   : 其余
```

**silent 先判**。默认阈值下两者不会同时成立，但阈值可自定义；重叠时以 silent 为准。

## 5. 输出列

| 列 | 说明 |
|---|---|
| `company_pid` / `snapshot_date` | 原样透传 |
| `score` | 重算后的整数健康分 |
| `state` | silent / active / warm |
| `engine_version` | 生产健康分模块版本号（本包为 `1.4.2`），同时写入 parquet 元数据 |
| `contrib_<子项>` | 该子项对总分的贡献（两位小数，精确计算后取整） |
| `norm_<子项>` | 该子项的归一化值（两位小数） |

## 6. 一致性口径（AC1）

`data/snapshots_*.jsonl` 里的 `health_score` 由 `tools/gen_fixtures.py` **独立**算出
（该脚本刻意不 import `healthscore`），重算工具再复现它。两条独立实现逐行一致才算通过。
测试里另有一组**手算金标准**（`GOLDEN`，期望值以字面量写死），用 12.5→13、16.5→17
这类会产生半进位的输入，把「四舍五入」与「银行家舍入」区分开。

## 7. 性能（AC4）

10 万行端到端（读 JSONL + 计算 + 写 parquet）：

```
[perf] rows=100000 elapsed=8.11s budget=60s ratio=13.5%
```

预算 60 秒，实测约 8 秒，约占预算 13.5%。`docs/perf.log` 是本次运行的原始输出，
`docs/perf_screenshot.png` 是该日志的渲染截图。

## 8. 依赖

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| PyYAML | 读 weights.yaml | 报错退出（配置是必须的） |
| pyarrow | 写 `.parquet` | `--out` 改 `.csv`/`.jsonl` 仍可用 |

工单约定 7：依赖其他工单接口时用桩/mock 并写明对接点——本单只依赖 S2-CRM 的**快照数据**，
按 `--snapshots` 直接读文件或表，不调 CRM 在线接口；需要取数时把 CRM 导出成 jsonl/csv/sqlite 即可。

## 9. 数据与保密

全部虚构：`company_pid` 形如 `cp-100000`，日期为 2026 年内的虚构日期，
各子项原始值由固定种子伪随机生成（`random.Random(20261130)`），不含任何真实企业或个人。
包内 PII 扫描期望 `hits=0`。
