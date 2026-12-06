# AI 采纳率与修改幅度：计算口径、日汇总与统计接口

回答两个问题：AI 起草的内容**有多少被采纳**、被采纳时**人改了多少**。
口径全部写在本文档，代码与文档一一对应；口径有歧义的地方在下面逐条写明并给出理由。

## 1. 运行

```bash
pip install -r requirements.txt
python -m pytest -v                      # 全量测试
python verify.py                         # 一键复跑：AC、迁移、变异、PII、打包幂等
python tools/gen_drafts.py               # 重新生成 20 条虚构草稿与手算表
python tools/run_daily.py                # 跑一次日汇总（写入 ai_review_stats_daily）
uvicorn app.api:app --port 8000          # 起统计接口
```

## 2. 修改幅度（edit_ratio_bp）

### 2.1 展开为字符串叶子

把 `ai_content` 与 `final_content` 各按 JSON 路径展开，**只有标量叶子参与比较**：

| JSON 类型 | 叶子文本 |
|---|---|
| string | 原样 |
| int / float | 文本形式（整数不带小数点；1.0 → "1"） |
| true / false / null | `"true"` / `"false"` / `"null"` |
| 空对象 / 空数组 | 不产生叶子 |

路径写法：对象用点号（`basic.name`），数组用下标（`tags[0]`）。

### 2.2 逐字段 Levenshtein，求和

```
A = ai_content 展开后的叶子集合
B = final_content 展开后的叶子集合
路径并集 = A ∪ B                       ← AI 有而最终稿没有 = 整段被删；反之 = 新增
total   = Σ_{p ∈ 并集} levenshtein(A.get(p, ""), B.get(p, ""))
```

**不做跨字段匹配**：把一个字段的内容挪到另一个字段，算两处改动，不会因为「字都还在」而判成未改。
这是刻意选择 —— 字段是独立业务单元，名字里的字跑到地址里就是错。

### 2.3 换算为整数基点

```
ai_chars        = Σ_{p ∈ A} len(A[p])          ← 分母是 **AI 原稿**的总字符数
edit_ratio_bp   = round_half_up(total × 10000 / ai_chars)，上限 10000
```

- `ai_chars == 0` 且 `total == 0` → 0（两边都空）
- `ai_chars == 0` 但最终稿有内容 → 10000（无中生有视为完全替换）
- `total >= ai_chars` 时截到 10000，不会出现 12000

`round_half_up` 用整数运算 `(2n + d) // (2d)`，**不用 Python 的 `round()`** ——
后者是银行家舍入，`round(12.5) = 12`、`round(16.5) = 16`，会让恰好半进位的样本系统性偏低。

### 2.4 分档

| 基点 | 档位 | 含义 |
|---|---|---|
| 0 | `identical` | 原样采纳 |
| 1 – 1000 | `minor` | 小改（≤10%） |
| 1001 – 3000 | `medium` | 中改（10%–30%） |
| 3001 – 10000 | `major` | 大改（>30%） |

边界取「不超过 10%」的字面含义：1000bp 仍属小改，1001bp 起属中改。

## 3. 采纳率

```
采纳率    = 生效数 ÷ (生效 + 驳回 + 撤回 + 过期)
L0 采纳率 = 标记 adopt 数 ÷ L0 总数
```

**两者分开统计，不混算**：整体采纳率衡量「AI 产出被接受的比例」，L0 采纳率衡量
「L0 级（仅供参考、不进审批）的产出有多少被人工标了 adopt」。两者的分母完全不同，
合成一个数会既失真又无法归因，所以接口同时输出 `adoption_bp` 与 `l0_adoption_bp` 两组字段。

`pending` 不进分母（还没结论，不是失败）。

## 4. 日汇总表 ai_review_stats_daily

按 `(stat_date, feature_code, review_level, model, schema_version)` 分组，每组一行：

| 列 | 含义 |
|---|---|
| `n_effective` / `n_rejected` / `n_withdrawn` / `n_expired` / `n_pending` | 各状态数量 |
| `n_total` | 全部条数 |
| `n_adopt_marked` / `n_l0_total` | L0 标记 adopt 数 / L0 总数 |
| `t_identical` / `t_minor` / `t_medium` / `t_major` | 四档数量（**只统计已生效且有幅度的记录**） |
| `n_with_ratio` | 参与幅度统计的条数（分位数的样本量） |
| `edit_ratio_bp_mean` / `_p50` / `_p90` | 幅度均值与分位数（整数基点） |
| `avg_review_minutes` | 平均复核耗时（仅统计有 `reviewed_at` 且有耗时的记录） |

**四档只统计生效记录**：被驳回/撤回的草稿也可能带 `edit_ratio_bp`（生效时才写入，
但历史数据可能有脏值），把它们算进四档会让「大改占比」被非采纳样本污染。

**分位数用最近秩法**：排序后取第 `ceil(p × n)` 个（1 基，超出取末位）。
用 ceil 而不是 floor 是保守选择 —— 少量样本时 P90 取到真实的高分位，而不是被 floor 拉低一档。

**重算是重建**：`run_daily()` 默认先删掉对应日期/org 的旧行再写，重复跑不会累加。

## 5. 统计接口

```
GET /api/review/stats?from=2026-11-01&to=2026-11-30&feature_code=&group_by=feature|model|schema_version
GET /api/review/stats?...&export=csv
```

- `from` / `to` 为 `YYYY-MM-DD`，非法格式返回 422 `DATE_INVALID`，`from > to` 返回 422 `DATE_RANGE_INVALID`
- `group_by` 只接受三个值，其它返回 422 `GROUP_BY_INVALID`
- `export=csv` 返回 CSV（LF 结尾，字段与 JSON 完全一致，同一份行数据渲染两次）
- 分母为 0 的分组，`adoption_bp` 记 0 而不是除零

CSV 列与 JSON 字段一一对应，`columns` 字段会随 JSON 一起返回，便于前端核对。

## 6. 对接点（桩）

| 依赖 | 本包实现 | 真实对接点 |
|---|---|---|
| S5-GW-027 复核草稿 | `review_draft` 表（本单只读） | 换读生产草稿表；接入点在 `app/stats_daily.py::run_daily` 的查询 |
| 草稿生效时写 edit_ratio_bp | `editmetrics.edit_ratio_bp()` 供调用 | 在草稿生效事务内调用一次，把结果写进 `edit_ratio_bp` 列 |
| 管理驾驶舱看板 | 本接口 JSON | 看板直接调本接口，无需额外适配 |

## 7. 数据与保密

全部虚构：20 条草稿的 `company_pid` 式标识为 `draft-01..20`，
内容为「东区示例贸易」「会员甲」这类示例文本，不含真实企业或个人。
`data/handcalc.json` 是这些草稿的手算表（由 `tools/gen_drafts.py` 独立算出，不 import 被测模块）。
