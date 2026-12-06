# cal replay-match · 匹配分离线重放器

按任意候选权重重算每张需求卡的候选得分与排序，并与生产基准排序逐卡核对。

## 1. 跑起来

```bash
pip install -r requirements.txt        # 只需要 pytest；写 parquet 才需要 pyarrow

# 用生产当前权重重放 4000 对评估集
python -m cal --weights configs/match_weights_production.yaml \
              --eval data/eval_set.jsonl --out out.csv

# 也支持装成本命令
pip install -e .
cal replay-match --weights ... --eval ... --out ...
```

`--eval` 支持 `*.jsonl` 与 `*.csv`；`--out` 支持 `.parquet`（需 pyarrow）/ `.csv` / `.jsonl`（后两者零依赖）。

退出码：`0` 成功 / `2` 配置非法（权重合计≠100、单项>0.5、步长不是 0.05 等）/ `3` 数据非法 / `4` 输出失败。
**配置非法时不产出任何结果文件**，避免拿到半份报告。

## 2. match_weights.yaml 格式

```yaml
weights:            # 五项整数百分比：0–50 表示 0–0.5，步长 5 表示 0.05，合计必须 100
  industry: 30
  region: 20
  scale: 15
  intent: 25
  history: 10
min_display_bp: 4000   # 匹配模块的过滤阈值（最低展示分，整数基点）
```

配置样例见 `configs/`：生产权重、备选权重、两份非法样例（合计 105 / 单项 55）。

## 3. 打分与排序（AC1 与 AC3 的判据）

打分函数**直接引用匹配模块的同一实现**（`matchscore.compute`），本包不复制公式；
`matchscore.VERSION`（本包为 `2.3.1`）会写进输出每一行。

```
score_bp = Σ_i ( w_pct_i × feature_i )        feature_i ∈ [0,100]，Σ w_pct_i = 100
```

用整数基点而非浮点：权重步长 0.05 换成整数百分比（步长 5）可精确表达，
不会出现 `0.1+0.2 != 0.3` 这类误差。`score_bp` 上限正好 `10000`。

排序规则（与生产一致）：

```
得分降序；得分相同时按 candidate_pid 升序
```

同分 tie-break 也放在 `matchscore.sort_key()`，CLI 不另写一遍 —— 单一真相源才能保证重放结果确定。
`rank` 是 `1..n` 的排列，同分不并列同一个 rank。

## 4. 输出列

| 列 | 说明 |
|---|---|
| `demand_pid` | 需求卡标识（原样透传） |
| `candidate_pid` | 候选标识（原样透传） |
| `score_bp` | 重算得分，整数基点 0–10000 |
| `rank` | 该需求卡内的位次，1..n |
| `above_min_display` | 是否 `>= min_display_bp`（恰好等于阈值算「高于」，见 `test_threshold_boundary_is_inclusive`） |
| `match_version` | 匹配模块版本号（本包 `2.3.1`） |

## 5. 一致性口径（AC1）

`data/eval_set.jsonl` 里的 `production_score_bp` 与 `production_rank` 由
`tools/gen_fixtures.py` **独立**算出（该脚本刻意不 `import matchscore`），
重放工具再复现它。两条独立实现逐卡一致才算通过：

- 100 张需求卡全部核，Kendall tau 每张都必须为 1；
- 逐行比对 `score_bp` 与 `rank`（不只是 tau）；
- 反向对照：把一张卡的顺序打乱后 tau 必须掉下来（否则「tau 恒为 1」可能只是计算函数写错）。

`data/eval_set.jsonl` 里刻意造了 14 张含同分候选的卡（某两个候选特征完全相同），
否则 AC3 的 tie-break 规则等于没测。

## 6. 自检

```bash
python verify.py          # 一键：pytest 全量 + AC 分项 + 变异 + 去重 + PII + 打包幂等
python tools/mutate.py    # 18 处规则逐个改坏，每处都必须让测试变红
python tools/check_no_dup.py   # AST 扫描 cal/，证明没有复制打分公式
python tools/pii_scan.py       # 包内无真实个人信息/客户名称
```

## 7. 对接点（S3-MATCH）

本单按工单允许用接口桩先行。真实对接点：

- 打分实现：把 `matchscore.compute()` 换成 S3-MATCH 模块的公开打分函数，
  同时把 `matchscore.VERSION` 换成对方的版本常量；排序仍用 `matchscore.sort_key()`。
- 评估集：把 `data/eval_set.jsonl` 换成 S3-MATCH 导出的真实历史对，
  字段需含 `demand_pid` / `candidate_pid` / `features`，以及用于基准比对的
  `production_score_bp` 与 `production_rank`。
- 过滤阈值：`min_display_bp` 从生产配置读取即可，本包不写死。

## 8. 数据与保密

全部虚构：`demand_pid` 形如 `d-0001`、`candidate_pid` 形如 `c-100001`，
特征分项由固定种子 `random.Random(20261206)` 生成，不含任何真实企业或个人。
详见 `DATA_PROVENANCE.md`。
