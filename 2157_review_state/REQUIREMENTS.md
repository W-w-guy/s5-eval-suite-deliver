# 2157 需求提取（来自工单原文）

## 本单范围（原文片段）
实现 ReviewStateMachine 服务，所有状态变化只能经由它，并在同一事务内写 ai_review_actions。
L0（参考）：生成即为 reference，不能转为 effective，只能标记 adopt，业务模块不得把 L0 内容当作已生效内容使用。
L1（员工确认）：pending_review →（confirm）effective；pending_review 内允许 edit；reject → rejected；起草人可 withdraw。
L2（主管审批）：pending_review →（submit_for_approval）pending_approval →（approve）effective；
  pending_approval 不允许 edit，主管只能 approve、return（退回 pending_review）或 reject，
  return 与 reject 必须填写意见；审批人必须具备「主管」角色且与草稿同一 site，
  且不能是 drafter_id 或提交审批的人，违者返回 SELF_APPROVAL_FORBIDDEN。
级别取功能注册的最低级别与调用方请求级别中较高者，调用方不能降级。
pending 状态超过 GW_REVIEW_EXPIRE_DAYS（默认 7）由每日任务置为 expired。
用 lock_version 乐观锁防止并发重复审批。
生效只代表内容可在系统内使用，状态机不具备任何对外发送能力。

## 交付物
状态机服务代码、状态转换表与转换图（README）、过期任务、单元测试（覆盖全部合法与非法转换）

## 统一技术约定（逐条对照用）
1 后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16(pgvector) / Redis
2 工作台前端 React + TS + TDesign；小程序微信原生
3 业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at
4 金额以分存整数
5 配置与密钥只从环境变量读取
6 不得引入向境外发送数据的第三方 SDK
7 依赖其他工单接口时用桩/mock，README 写明对接点

## 数据与保密
只用虚构测试数据；交付物中不出现客户名称；本单信息仅用于完成本单。

## AC（5 条，原文）
1. 状态转换表中每个合法转换至少 1 条测试、每个非法转换返回 INVALID_TRANSITION（测试覆盖报告）
2. 起草人自己审批 L2 草稿返回 SELF_APPROVAL_FORBIDDEN（单元测试）
3. L0 草稿尝试 confirm 或 approve 均失败（单元测试）
4. 两个主管并发 approve 同一草稿只有 1 次成功、另 1 次返回版本冲突（并发测试）
5. 超过 7 天的 pending 草稿在过期任务后为 expired 并有一条 expire 动作记录

## 设计决定
- 状态常量与转换表集中在 app/states.py 作为单一真相源；service 只按表执行
- 级别：level = max(registry_min_level, requested_level)，严格拒绝降级（LEVEL_DOWNGRADE）
- 乐观锁：UPDATE ... WHERE id=? AND lock_version=? ；影响 0 行 → VERSION_CONFLICT
- 过期：expire_pending(now) 处理 pending_review/pending_approval，写 expire 动作
- 客户名称：交付物中一律用「商务会员制服务商」，不出现工单里的简称
