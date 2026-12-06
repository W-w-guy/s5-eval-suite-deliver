# ReviewStateMachine 复核状态机服务

AI 复核草稿的状态机服务。所有状态变化只能经由 `ReviewStateMachine.apply()`，
且状态更新与 `ai_review_actions` 动作记录在**同一事务**内完成。

## 1. 运行与测试

```bash
pip install -r requirements.txt
python -m pytest -v                 # 全量测试
python verify.py --require-all      # 一键复跑（含覆盖报告、变异、PII、打包幂等）
python tools/make_coverage.py       # 单独生成状态转换覆盖报告
```

运行时零第三方依赖，只有 `SQLAlchemy 2`；测试用 `pytest`。
默认数据库是内存 sqlite（`GW_REVIEW_DATABASE_URL` 可覆盖），
因此买家 clone 下来不需要任何数据库服务即可跑通全部测试。

## 2. 配置（只从环境变量读取）

| 变量 | 默认 | 说明 |
|---|---|---|
| `GW_REVIEW_EXPIRE_DAYS` | `7` | pending 状态超过多少天由每日任务置为 expired。非正整数直接抛错，不静默回退 |
| `GW_REVIEW_DATABASE_URL` | `sqlite+pysqlite:///:memory:` | 数据库连接串 |

## 3. 状态集合

| 状态 | 含义 | 终态 |
|---|---|---|
| `reference` | L0 生成即为参考 | 否 |
| `adopted` | L0 被业务标记采纳（**仍不生效**） | 是 |
| `pending_review` | L1/L2 待复核 | 否 |
| `pending_approval` | L2 待主管审批 | 否 |
| `effective` | 已生效（仅系统内可使用） | 是 |
| `rejected` | 已驳回 | 是 |
| `withdrawn` | 起草人撤回 | 是 |
| `expired` | 超期 | 是 |

## 4. 状态转换表（15 条合法边）

| 级别 | 从 | 动作 | 到 | 附加约束 |
|---|---|---|---|---|
| L0 | reference | adopt | adopted | 无 |
| L1 | pending_review | confirm | effective | 无 |
| L1 | pending_review | edit | pending_review | 未指定内容则不覆盖原内容 |
| L1 | pending_review | reject | rejected | 意见可选 |
| L1 | pending_review | withdraw | withdrawn | 仅起草人（`NOT_DRAFTER`） |
| L1 | pending_review | expire | expired | 系统任务 |
| L2 | pending_review | edit | pending_review | 同上 |
| L2 | pending_review | reject | rejected | 意见可选 |
| L2 | pending_review | withdraw | withdrawn | 仅起草人 |
| L2 | pending_review | submit_for_approval | pending_approval | 记录 `submitted_by` |
| L2 | pending_review | expire | expired | 系统任务 |
| L2 | pending_approval | approve | effective | 主管 + 同 site + 非自审 |
| L2 | pending_approval | return | pending_review | 主管 + 同 site + 非自审，**意见必填** |
| L2 | pending_approval | reject | rejected | 主管 + 同 site + 非自审，**意见必填** |
| L2 | pending_approval | expire | expired | 系统任务 |

其余 **201 个 (级别, 状态, 动作) 组合全部非法**，一律返回 `INVALID_TRANSITION`。
逐单元的实际行为见 `docs/transition_coverage.csv`（由 `tools/make_coverage.py` 真跑生成）。

关键设计：级别是转换表的**一个维度**。同一 `(pending_review, confirm)` 在 L1 合法、
在 L2 非法；同一 `(pending_review, submit_for_approval)` 在 L2 合法、在 L1 非法。
若只按 `(state, action)` 建表，就得在服务里散写 `if level == ...`，规则会变成两份。

## 5. 状态转换图

```mermaid
stateDiagram-v2
    [*] --> reference : L0 生成
    [*] --> pending_review : L1/L2 生成

    reference --> adopted : adopt（唯一出路，到不了 effective）

    pending_review --> effective : L1 confirm
    pending_review --> pending_review : edit
    pending_review --> rejected : reject
    pending_review --> withdrawn : withdraw（仅起草人）
    pending_review --> pending_approval : L2 submit_for_approval
    pending_review --> expired : expire

    pending_approval --> effective : L2 approve（主管+同site+非自审）
    pending_approval --> pending_review : return（意见必填）
    pending_approval --> rejected : reject（意见必填）
    pending_approval --> expired : expire

    adopted --> [*]
    effective --> [*]
    rejected --> [*]
    withdrawn --> [*]
    expired --> [*]
```

纯文本版（便于 diff 与终端阅读）：

```
L0  [*] -> reference --adopt--> adopted                    (终态，永不 effective)

L1  [*] -> pending_review --confirm--> effective
                        --edit-----> pending_review
                        --reject---> rejected
                        --withdraw-> withdrawn
                        --expire---> expired

L2  [*] -> pending_review --edit-----> pending_review
                        --reject---> rejected
                        --withdraw-> withdrawn
                        --submit_for_approval-> pending_approval
                        --expire---> expired
             pending_approval --approve-> effective
                              --return--> pending_review
                              --reject--> rejected
                              --expire--> expired
```

## 6. 错误码与判定顺序

判定顺序即契约（改顺序会改变错误码归属，`tests/test_contract.py` 有测试锁住）：

| # | 判据 | 错误码 |
|---|---|---|
| 1 | 草稿存在性 | `DRAFT_NOT_FOUND` |
| 2 | `expect_version` 前置检查（仅显式传时） | `VERSION_CONFLICT` |
| 3 | `(level, state, action)` 查转换表 | `INVALID_TRANSITION` |
| 4 | 权限与自审 | `NOT_DRAFTER` / `SELF_APPROVAL_FORBIDDEN` |
| 5 | 意见必填 | `COMMENT_REQUIRED` |
| 6 | `lock_version` 乐观锁 CAS | `VERSION_CONFLICT` |

为什么「转换表」排在「权限」之前：AC 要求每个非法转换都返回 `INVALID_TRANSITION`。
若权限先拦，同一个非法转换在权限不足的用户手里会返回权限错误，
那条要求就只能对特定用户成立，断言会变得可疑。状态机先判形状，再判人。

为什么 `expect_version` 排在转换表之前：两个主管并发 approve 时，晚到的那个
在对方已落库后会看到新版本，此时报 `VERSION_CONFLICT`（「已被他人处理」）才准确；
若先查转换表，它会因 `(L2, effective, approve)` 不存在而得到 `INVALID_TRANSITION`，
语义变成「这个动作不允许」，与 AC4 要求的版本冲突不符。
**不传 `expect_version` 的调用者完全不受影响**，非法转换仍返回 `INVALID_TRANSITION`。

`SELF_APPROVAL_FORBIDDEN` 覆盖四种情形（`reason` 字段区分）：
`not_supervisor` / `site_mismatch` / `is_drafter` / `is_submitter`。

## 7. 并发控制

`ai_review_drafts.lock_version` 单调递增，每次合法动作 +1，失败不推进。
写入用 CAS：`UPDATE ... WHERE id = ? AND lock_version = ?`，影响 0 行即
`VERSION_CONFLICT`。动作记录的唯一约束 `(draft_id, lock_after)` 是第二道保险：
即使 CAS 被改坏，重复写入也会在数据库层撞约束并把整个事务回滚。

## 8. 过期任务

```bash
python -c "from app.service import *; ..."   # 或由调度器每日调用 expire_pending
```

`expire_pending(now)` 扫描 `pending_review` 与 `pending_approval` 两种状态，
把 `now - pending_since > GW_REVIEW_EXPIRE_DAYS` 的草稿置为 `expired` 并各写一条
`expire` 动作记录。边界口径：**恰好等于 7 天不过期**。
判据用 `pending_since` 而不是 `updated_at`——`edit` 会推后 `updated_at`，
按后者判则反复编辑的草稿永远不过期（这一点有专门的测试）。
重复执行幂等：第二次不会产生新动作。

## 9. 依赖工单的对接点（S2-IAM）

工单【依赖】写明 S2-IAM 可先用接口桩。本包用 `app/iam_stub.py` 模拟，
真实实现只需替换下面两个方法，签名不变：

| 桩方法 | 真实对接 |
|---|---|
| `IamStub.has_role(user_id, "supervisor")` | 调 IAM 取用户角色，判断是否含主管 |
| `IamStub.in_site(user_id, site_id)` | 调 IAM 取数据范围，判断 site 是否可见 |

`IamStub.calls` 记录每次查询，`tests/test_contract.py::test_iam_stub_is_actually_consulted`
用它证明权限判定真的走了 IAM，而不是本地硬编码。

## 10. 目录结构

```
app/states.py     状态、动作、转换表（单一真相源）
app/service.py    ReviewStateMachine：唯一写入口 + 过期任务
app/models.py     两张表的 ORM（含统一审计字段）
app/errors.py     错误码
app/registry.py   功能注册的最低级别
app/config.py     环境变量读取
tests/            按 AC 分文件，另加契约测试
tools/            覆盖报告、变异、PII 扫描、校验和、打包
docs/             覆盖报告（md + csv）
```

## 11. 边界说明

- 生效只代表内容可在系统内使用。本服务不具备任何对外发送能力：没有网络调用、
  没有出站依赖，包内不引入任何会向境外发送数据的第三方 SDK。
- 本单不含前端页面；工单【交付物】只要求服务代码、转换表与转换图、过期任务、单元测试。
- 未实现 L2 的多级会签、审批代理、批量审批：工单【本单范围】未要求。
