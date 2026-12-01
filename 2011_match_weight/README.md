# 匹配权重版本管理与历史推荐复现

权重版本（draft / active / retired）管理与 `replay` 复现。核心两条硬约束：

1. **同时只能存在一个 active 版本** —— 由 PostgreSQL/SQLite 的**部分唯一索引**保证，
   不是应用层 `if` 检查（并发下会双双通过）。
2. **切换生效版本不改写历史推荐** —— 每次 `match_run` 记录当时的权重版本、算法版本
   与输入快照，`replay` 用**记录里的版本**重算，不读当前 active。

## 1. 快速复核

### 交付档（PostgreSQL 16，评审以此为准）

```bash
pip install -r requirements.txt
createdb mw_demo
export DATABASE_URL="postgresql+psycopg2://user:pass@127.0.0.1:5432/mw_demo"
python -m alembic upgrade head        # 建表权归迁移
python -m pytest -v                   # 39 passed
python verify.py --require-pg         # 一键复跑，缺 PG 直接判 FAIL
python tools/pg_evidence.py           # 单出持久层读数
uvicorn app.api:app --port 8000
```

### 离线档（内存 SQLite，仅供快速自检）

```bash
unset DATABASE_URL
python -m pytest -v        # 需要 PG 的用例不参与
python verify.py           # SUMMARY 会显示 SKIP n
```

## 2. 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/match/weight-versions` | 新建草稿 `{code, weights?, penalties?, note?}` |
| PATCH | `/api/match/weight-versions/{id}` | 修改草稿（active/retired 返回 409） |
| POST | `/api/match/weight-versions/{id}/activate` | 激活，仅 `ops_supervisor` |
| GET | `/api/match/weight-versions` | 列表（可按 status 过滤） |
| GET | `/api/match/weight-versions/active` | 当前生效版本 |
| POST | `/api/match/runs` | 跑一次匹配并落库 `{snapshot, weight_version_id?, top_n?}` |
| POST | `/api/match/runs/{id}/replay` | 用记录里的版本重算并比对 |
| GET | `/api/match/runs/{id}` | 查匹配记录 |

身份从请求头取（S2-IAM 桩）：`X-Actor-Id` / `X-Actor-Role` / `X-Org-Id` / `X-Site-Id`。
角色码一律 ASCII（`employee` / `ops_supervisor`），中文只作展示名——
角色名写中文放进 HTTP header 会在编码层直接抛 `UnicodeEncodeError`。

## 3. 权重与参数说明（工单交付物之一）

### 六个因子

| 因子键 | 中文名 | 默认权重 |
|---|---|---|
| `complement` | 供需互补 | 0.35 |
| `industry` | 行业与产业链 | 0.20 |
| `semantic` | 语义相似 | 0.20 |
| `market` | 市场与地域 | 0.10 |
| `activity` | 活跃与响应 | 0.10 |
| `history` | 历史成效 | 0.05 |

**激活时权重之和必须为 1，误差 ≤ 0.001**，否则返回 `422 WEIGHTS_SUM_NOT_ONE`。
容差用**定点整数**比较，不用浮点——`0.349+0.2+0.2+0.1+0.1+0.05` 在 IEEE 双精度下
得 `0.9989999999999999`，与 1 的差略大于 0.001，会被误判成越界。

### 惩罚参数

```json
{
  "exposure":  {"factor": 0.5, "cap": 0.30},
  "unadopted": {"factor": 0.4, "cap": 0.25}
}
```

- `exposure`：曝光过度惩罚，扣分 = `min(曝光比例 × factor, cap)`
- `unadopted`：近期未被采纳惩罚，扣分 = `min(未采纳比例 × factor, cap)`
- 两者相加后从总分里扣。**上限必须生效**，否则大比例输入会把分数扣成负数。

### 打分口径

```
score = Σ(因子值 × 权重) − 惩罚
```

- 全部用**定点整数**（六位小数）累加，避免浮点噪声导致 replay 比对出现假差异
- 因子累加顺序固定为上面表格的顺序（浮点累加顺序会影响末位）
- 排序：得分降序；**得分相同时按 candidate_id 升序**。没有这条 tie-break，
  同分候选的顺序会随 dict 迭代顺序漂移，replay 就不可能一致

## 4. replay 复现

`match_run` 记录三件：`weight_version_id`、`algo_version`、`input_snapshot`。
`replay(run_id)` 的行为：

1. 按 `weight_version_id` 取出**当时那一版**权重（不是当前 active）
2. 用 `input_snapshot` 重算得分与排序
3. 与记录逐候选比对（得分按定点整数比）并比对排序列表
4. 返回 `identical` 与 `differences`

**算法版本不一致直接报 409 `ALGO_VERSION_MISMATCH`**，而不是静默给出不同分数。
算法一改，旧记录就不可能复现，这时候必须明确说出来。

## 5. 「只能一个 active」怎么保证

```sql
CREATE UNIQUE INDEX uq_weight_version_one_active
    ON match_weight_version (status) WHERE status = 'active';
```

- 必须是**部分**唯一索引（带 `WHERE`）。普通唯一索引会限制 draft 也只能有一条，
  业务上直接不可用。
- 应用层仍保留一次显式检查，目的只是给出可读的错误消息；真正的保证在索引上。
  并发激活时应用层检查会双双通过，只有索引拦得住。
- 这个索引在**迁移文件**与**ORM 的 Table 声明**里各写了一份：PostgreSQL 档走迁移，
  SQLite 离线档走 `create_all`。只写迁移的话，离线档的这个约束会静默失效（实测踩过）。

## 6. 审计

激活与切换都写 `audit_log`（S2-AUDIT 的桩）：`entity=match_weight_version`、
`action=activate|retire`、`actor_id`、`actor_role`、`detail` 含 code 与权重快照。

## 7. 数据与保密

全部为虚构数据：候选 id 形如 `b00-c1`，站点 `site-east`，组织 `org-demo`。
`python tools/pii_scan.py` 期望 `hits=0`（跳过文件逐条打印）。

## 8. 对接点

| 位置 | 现状 | 集成时换成 |
|---|---|---|
| S2-AUDIT | `app/service.py::audit` 落 `audit_log` 表 | 换发到审计服务 |
| S2-IAM | `app/api.py::resolve` 读请求头 | 换成 IAM token 解析 |
| 候选特征来源 | 由 `snapshot` 直接传入 | 接 CRM/资源库工单产出的特征 |
| 生效版本读取 | `get_active()` | 真实场景可加 Redis 缓存，注意失效时机 |
