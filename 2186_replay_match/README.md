# 匹配分离线重放器（cal replay-match）

按**任意候选权重**重算每张需求卡的候选得分与排序，输出 parquet。
基准要求：用生产当前权重重放时，100 张抽样需求卡的候选排序与 `production_rank`
完全一致（**Kendall tau = 1**）。

## 1. 快速复核

```bash
pip install -r requirements.txt
python tools/gen_dataset.py        # 重新生成 100 卡 / 4000 对虚构评估集（幂等）
python -m cal replay-match \
    --weights configs/match_weights.sample.yaml \
    --eval data --out docs/replay_out.parquet \
    --check --report docs/consistency.json
python -m pytest -v                # 35 条用例
python verify.py                   # 一键复跑：AC + 变异 + PII + 打包幂等
```

实测输出：

```
重放完成：100 张需求卡，4000 对候选 → docs/replay_out.parquet
  权重指纹 4b30b665666ed68a  合计 1.000000  阈值 0.30  匹配模块 match-module-v1
一致性：100 张卡，min Kendall tau = 1.000000，全部一致 = True
```

## 2. 命令行

```
cal replay-match --weights <match_weights.yaml> --eval <评估集> --out <parquet>
                 [--check] [--report <json>]
```

`--eval` 支持三种形式：单个 JSONL 文件、目录（内含 `eval_cards_100.jsonl`）、
`{"cards": [...]}` 形式的 JSON。`--check` 会额外与 `production_rank` 比 Kendall tau，
`--report` 把逐卡明细写成 JSON。

### 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 2 | 权重配置不合法（越界 / 步长 / 合计不为 1） |
| 3 | 评估集读不到或格式不对 |
| 4 | 一致性校验未通过（`--check` 时 tau < 1） |

**权重不合法时不会写出 parquet**——这一点有测试守着（`test_cli_exits_nonzero_on_bad_sum`
断言目标文件不存在）。

## 3. match_weights.yaml

```yaml
weights:
  complement: 0.35     # 供需互补
  industry: 0.20       # 行业与产业链
  semantic: 0.20       # 语义相似
  market: 0.10         # 市场与地域
  activity: 0.10       # 活跃与响应
  history: 0.05        # 历史成效
filters:
  min_display_score: 0.30    # 最低展示分
```

三条硬约束（任一不满足即非零退出）：

1. 每项在 **0–0.5** 之间（单项超过 0.5 报 `WEIGHT_OUT_OF_RANGE`）
2. 步长 **0.05**（必须是 0.05 的整数倍）
3. 合计为 **1**（定点比较，不是浮点 `==`）

校验顺序是「越界 → 步长 → 合计」。把越界放最前是为了让错误信息指向真正的问题：
权重写成 0.6 时合计通常也错了，此时报「单项越界」比报「合计不对」更有用。

## 4. 输出字段

| 列 | 类型 | 说明 |
|---|---|---|
| `demand_pid` | string | 需求卡编号 |
| `candidate_pid` | string | 候选编号 |
| `score` | float64 | 得分（内部定点六位小数，输出还原） |
| `rank` | int32 | 排序位次，从 **1** 开始 |
| `above_threshold` | bool | 得分是否 ≥ `min_display_score`（含等于） |
| `match_module_version` | string | 打分模块版本号（工单要求写入） |
| `weights_fingerprint` | string | 权重稳定指纹，便于核对这份 parquet 用的哪套权重 |
| `weights_sum` | float64 | 合计值，用于自检（应恒为 1.0） |

## 5. 排序规则与确定性

```
得分降序；得分相同时按 candidate_pid 升序
```

`candidate_pid` 是字符串，按字符串升序比较（`C0002` < `C0009`）。
这条 tie-break 决定了同分候选的顺序，没有它，顺序会随输入顺序漂移，
Kendall tau 就不再是 1。

得分内部一律用**定点整数**（六位小数）累加与比较：
- 避免 `0.30000000000000004` 这类浮点噪声在比对时造成假差异
- 特征累加顺序固定为 `complement → industry → semantic → market → activity → history`
  （浮点累加顺序会影响末位）

## 6. 打分实现只有一份

`cal/scoring.py::score_pair` 是**唯一**的打分实现，重放工具只调用它，不另写一份。
工单要求「打分函数直接引用匹配模块的同一实现，并把其版本号写入输出」——
真实集成时把 `score_pair` 与 `MATCH_MODULE_VERSION` 换成 S3-MATCH 模块的实现即可，
`cal/replay.py` 无需改动。

如果重放器自己再实现一遍打分公式，它复现的就不是生产逻辑，而是它自己的逻辑：
两边同时写错会「看起来一致」。这正是重放器最容易变成摆设的地方，
所以在 `tools/mutate.py` 里专门有一条变异（M13「重放器自己算分」）验证这件事。

## 7. 评估集是虚构的

`data/eval_cards_100.jsonl` 与 `data/eval_pairs_4000.jsonl` 由 `tools/gen_dataset.py`
确定性生成：候选 pid 形如 `C0001`、需求卡 `D0001`，特征值由整数递推除以 10 得到，
不含随机数、无真实企业名或个人信息。

其中 `production_rank` 由生成脚本**独立算一遍**（按工单给的排序规则），
刻意不 import `cal/scoring.py`。这样「重放器复现 production_rank」才是两条独立路径的比对，
而不是重放器跟它自己比。

## 8. 性能

4000 对重放实测 **0.086 秒**（预算 10 秒）。测试里先预热一次再计时，
避免把首次 import 的开销算进算法成本。

## 9. 对接点

| 位置 | 现状 | 集成时换成 |
|---|---|---|
| `cal/scoring.py::score_pair` | 本包实现的打分公式 | S3-MATCH 模块的同一实现 |
| `MATCH_MODULE_VERSION` | `match-module-v1`（桩） | 匹配模块自己的版本号 |
| 评估集 `production_rank` | 生成脚本独立算出 | 生产库导出的真实排序 |
| 特征值来源 | 评估集里的 `features` | 生产特征快照 |
