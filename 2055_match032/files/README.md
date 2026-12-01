# 商机阶段状态机（可配置）与流转接口

配置驱动的阶段状态机：**阶段列表、合法跳转、前置条件、搁置与重开规则全部写在 JSON 配置里**，
`opp_engine` 不硬编码任何阶段名。撮合商机用 `configs/matchmaking.json`，
另一份完全不同的六阶段流程（`configs/procurement_demo.json`，采购演示）跑的是同一套引擎。

## 1. 运行与测试（两档）

本包按订单【统一技术约定】接 PostgreSQL 16 + SQLAlchemy 2 + Alembic，同时保留一档
零外部依赖的离线自检，两档跑的是同一份业务代码。

### 1.1 交付档：PostgreSQL 16（评审以此档为准）

```bash
pip install -r requirements.txt
createdb opp_demo                                     # 或用已有库
export DATABASE_URL="postgresql+psycopg2://user:pass@127.0.0.1:5432/opp_demo"
python -m alembic upgrade head                        # 建表权归迁移
python -m pytest -v                                   # 35 passed
python verify.py --require-pg                         # 一键复跑，缺 PG 直接判 FAIL
python tools/pg_evidence.py                           # 单出持久层读数
uvicorn app.api:app --port 8000
```

`DATABASE_URL` 是唯一连接参数来源（也接受 `OPP_DATABASE_URL`）。PG 上 `id` 落成原生
`uuid`、`created_at/updated_at/deleted_at/held_at` 落成 `timestamptz`；
建表一律走 Alembic，`upgrade` 与 `downgrade` 都有实现与被测。

### 1.2 离线档：内存 SQLite（仅供快速自检，不作为交付证据）

```bash
unset DATABASE_URL
python -m pytest -v          # 需要 PostgreSQL 的用例在此档不参与
python verify.py             # SUMMARY 会显示 SKIP n
```

两档差别只在存储层：DML 走同一份 ORM，字段语义逐列相同（`tests/test_ac0_persistence.py`
用 `EXPECT_DB_DIALECT` 当场核对本次真的跑在哪个库上，声明与实际不符即失败）。

## 2. 接口清单

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/opps` | 员工人工引荐创建商机（`origin=staff_intro`，须选双方企业） |
| GET | `/api/opps` | 列表（只返回本 org 本 site） |
| GET | `/api/opps/{id}` | 详情（含允许目标与完整流转历史） |
| POST | `/api/opps/{id}/advance` | 推进阶段 `{to_stage, reason?, lock_version?}` |
| POST | `/api/opps/{id}/revert` | 回退一步 `{reason, lock_version?}`（仅主管） |
| POST | `/api/opps/{id}/reopen` | 搁置商机重新打开 |
| POST | `/api/opps/{id}/close` | 结项 `{outcome, reason}` |
| POST | `/api/opps/{id}/willingness` | 确认某一方意愿 `{party, value}` |
| POST | `/api/opps/{id}/meetings` | 记一条约见 `{note}` |
| GET | `/api/stage-log/{id}` | 流转日志 |
| GET | `/healthz` | 健康检查 |

`willingness` 与 `meetings` 是前置条件的输入源，不是独立业务能力：没有它们，
`follow_up → meeting`（需双方意愿）与 `meeting → outcome`（需约见记录）就无法被验收。

## 3. 配置格式（本单交付物之一）

```json
{
  "name": "matchmaking",
  "stages": ["follow_up", "meeting", "outcome", "closed", "no_deal", "on_hold"],
  "entry": "follow_up",
  "terminal": ["closed", "no_deal"],
  "hold_stage": "on_hold",
  "reopen_to": "follow_up",
  "reopen_days": 90,
  "revert_max_steps": 1,
  "any_stage_exits": ["no_deal", "on_hold"],
  "transitions": {
    "follow_up": [{"to": "meeting", "requires": ["both_willing"]}],
    "meeting":   [{"to": "outcome", "requires": ["has_meeting_record"]}],
    "outcome":   [{"to": "closed",  "requires": ["closing_record"]}]
  }
}
```

| 键 | 含义 | 校验 |
|---|---|---|
| `stages` | 阶段全集（有序） | 不得重复 |
| `entry` | 入口阶段 | 必须在 `stages` 内，且不能是终态 |
| `terminal` | 终态，无任何出口 | 必须在 `stages` 内 |
| `hold_stage` | 搁置阶段 | 必须在 `stages` 内 |
| `reopen_to` | 重开后回到哪 | 必须在 `stages` 内 |
| `reopen_days` | 重开窗口（自然日） | ≥0；第 N 日当日仍可重开 |
| `revert_max_steps` | 回退步数 | ≥1 |
| `any_stage_exits` | 任意阶段可直达的阶段 | 必须在 `stages` 内，且不能自环 |
| `transitions` | 每阶段的合法跳转与前置条件 | 起点终点必须在 `stages` 内；禁自环、禁重复、禁不可达 |

`requires` 里的名字由调用方注入的断言函数解析（`opp_engine.engine.DEFAULT_PREDICATES` 给了
`both_willing` / `has_meeting_record` / `closing_record` 三个；换业务时传自己的映射即可）。
配置不合法一律在 `load()` 阶段抛 `SpecError`，不会带病运行。

**换流程的实例**：`configs/procurement_demo.json` 是另一份六阶段配置
（`intake → scoping → quoting → review → awarded`，外加 `parked`），
阶段名、前置条件名、重开窗口（30 天）都与撮合配置不同，跑的仍是同一个 `Engine`。

## 4. 错误码 → HTTP

| 错误码 | HTTP | 含义 |
|---|---|---|
| `ILLEGAL_TRANSITION` | 409 | 跳阶段、反向推进、终态再推进、阶段不存在 |
| `PRECONDITION_FAILED` | 422 | 前置条件未满足（`detail.explain` 说明缺什么） |
| `REASON_REQUIRED` | 422 | 搁置/结项/回退必须填原因 |
| `FORBIDDEN_REVERT` | 403 | 回退只能由主管 |
| `NO_PREVIOUS_STAGE` | 409 | 已在入口，无可回退 |
| `REOPEN_WINDOW_EXPIRED` | 409 | 超过重开窗口 |
| `VERSION_CONFLICT` | 409 | `lock_version` 过期 |
| `OPP_NOT_FOUND` | 404 | 不存在或跨 org |

409 与 422 的分工是刻意的：**409 表示「这个动作在当前状态/规则下不允许」，422 表示「动作本身成立，但缺条件或缺原因」**。

## 5. 回退与重开口径

- 回退只看**实际流转历史**（`opportunity_stage_log`），不看配置的反向边——因此「退一步」退到的是它实际来过的上一阶段。
- `revert_max_steps=1` 时退一步；历史多长都只退一步。
- 搁置天数按**自然日**算：`held_at` 的日期与当前日期之差。第 90 天当日仍可重开，第 91 天起拒绝。
  不用小数天——那会让「恰好 90 天」因几微秒的执行间隔被判过期（本包实测踩过）。

## 6. 对接点（桩）

| 依赖 | 本包实现 | 真实对接点 |
|---|---|---|
| S2-IAM（身份、角色、数据范围） | `app/iam_stub.py`：从 `X-Actor-Id / X-Actor-Role / X-Org-Id / X-Site-Id` 取身份，缺头按最小权限 `employee` | 换成 IAM 的 token 解析；角色码保持 ASCII（`employee` / `supervisor` / `gw_admin`） |
| S2-AUDIT（审计日志） | `app/stubs.py::audit` 落 `audit_log` 表 | 换发到审计服务 |
| 事件总线 | `app/stubs.py::emit` 落 `event_outbox`，事件名 `opportunity.stage_changed` | 换发到 MQ |

## 7. 持久层约定

| 约定项 | 实现 | 取证方式 |
|---|---|---|
| PostgreSQL 16 | `DATABASE_URL` 连接串，`show server_version` = 16.2 | `tools/pg_evidence.py` 打 `SERVER_VERSION=16.2` |
| SQLAlchemy 2 | `DeclarativeBase` + `Mapped[]` + `mapped_column()` | `app/db.py` |
| Alembic | `alembic.ini` + `migrations/versions/0001_initial.py`，`upgrade`/`downgrade` 成对 | 回读 `alembic_version` = `0001_initial`；降级后业务表残留数 = 0 |
| id 为 UUID | `app/types.py::UUIDStr`（PG 上 `with_variant(PG_UUID)`），迁移里 `sa.Uuid()` | 查 `information_schema` 得 `id => uuid`；并做 `::uuid` 强转验证 |
| 时间列为 timestamptz | `app/types.py::ISODateTime`（PG 上 `TIMESTAMP WITH TIME ZONE`） | 查 `information_schema` 得 `timestamp with time zone` |
| 业务表统一字段 | `id/org_id/site_id/created_at/created_by/updated_at/deleted_at` | `opportunity` 表逐列核对 |

`opportunity_stage_log`（每次流转写一行）与 `audit_log`、`event_outbox` 都在同一份迁移里建出，
集成方拿迁移即可建表，不依赖 ORM 的 `create_all`。

列类型用 `TypeDecorator` + `with_variant` 实现：业务代码仍按 ISO-8601 字符串收发时间、
以字符串传 uuid，由类型层双向转换，所以迁移到原生列类型不需要改任何 service / api / engine 代码。

## 8. 数据与保密

全部为虚构数据：企业 id 形如 `ent-buyer-001`，站点 `site-east` / `site-west`。
包内 PII 扫描（`python tools/pii_scan.py`）覆盖手机号、身份证、邮箱、银行卡与客户名称，期望 `hits=0`。
