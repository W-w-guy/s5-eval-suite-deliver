# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`

【验收证据（四元组）】

AC1 原文：全部非法跳转返回 409（矩阵测试）
判定方式：两份配置 × 全部 (起点, 终点) 组合穷举，共 6×6×2=72 格，逐格断言：非法 → HTTP 恰为 409 且 code=ILLEGAL_TRANSITION；合法 → 不得是 409。引擎层与接口层各跑一遍。另配两条定向用例：跳阶段（follow_up 直推 outcome）与反向推进（meeting 回 follow_up）、终态再推进。
复核命令：python -m pytest tests/test_ac1_illegal_matrix.py -v
实际输出原文：4 passed。test_engine_level_matrix_all_illegal_are_409：total=72 格、illegal=54 格（撮合 26 + 采购演示 28），54 格逐格抛 409 ILLEGAL_TRANSITION；test_api_level_matrix_all_illegal_are_409：36 格、illegal=26 格，非法格全部 409 且 code=ILLEGAL_TRANSITION；test_skip_stage_rejected：409 且 detail.allowed 含 meeting；test_backward_advance_rejected_and_terminal_locked：meeting→follow_up 409，no_deal 再推进 409。

AC2 原文：双方意愿未全部确认时推进到 meeting 返回 422 并说明原因（测试）
判定方式：422 与 409 必须能分辨，所以断言码恰为 422 且 code=PRECONDITION_FAILED。说明原因这一条不只断言有字段，而是断言文案里点名缺哪一方：只有 buyer 确认时必须出现「缺少 seller 的确认」且不出现 buyer。另配无副作用断言（失败后阶段、lock_version、历史长度全不变、且不写事件）与正向对照（两方确认后 200 并发出 opportunity.stage_changed）。
复核命令：python -m pytest tests/test_ac2_willingness.py -v
实际输出原文：5 passed。test_advance_to_meeting_without_both_willing_is_422：422，code=PRECONDITION_FAILED，detail.unmet=["both_willing"]，explain 含「双方意愿未全部确认：缺少 buyer、seller 的确认」；test_only_one_side_confirmed_names_the_missing_side：explain 含「缺少 seller 的确认」且「缺少」之后不含 buyer；test_422_has_no_side_effect：stage 仍 follow_up、lock_version 不变、history 长度 1、event_outbox 为 0 条；test_both_confirmed_then_meeting_and_event_emitted：200，stage=meeting，事件 payload 含 "from_stage": "follow_up" 与 "to_stage": "meeting"；test_meeting_to_outcome_needs_meeting_record：先 422（explain 含「至少需要 1 条约见记录，当前 0 条」），补 1 条约见后 200。

AC3 原文：非主管回退返回 403；超过 90 天的搁置商机无法重新打开（测试）
判定方式：403 与 409/422 分开测——非主管回退断言码恰为 403 且 code=FORBIDDEN_REVERT，且阶段原地不动；主管无原因回退断言 422 REASON_REQUIRED。90 天窗口做成三点边界：89 天可重开、**恰好 90 天仍可重开**、91 天返回 409 REOPEN_WINDOW_EXPIRED（detail.limit=90，且阶段仍停在 on_hold）。另配「非搁置阶段调重开 → 409 ILLEGAL_TRANSITION」与「回退只退一步」。
复核命令：python -m pytest tests/test_ac3_revert_reopen.py -v
实际输出原文：10 passed。test_employee_revert_is_403：403 FORBIDDEN_REVERT，stage 仍 meeting；test_supervisor_revert_requires_reason：422 REASON_REQUIRED；test_supervisor_revert_one_step_only：200，stage=follow_up，history 阶段序列 ["follow_up","meeting","follow_up"]，末条 action=revert；test_no_previous_stage_when_at_entry：409 NO_PREVIOUS_STAGE；test_hold_requires_reason：先 422 REASON_REQUIRED，补原因后 200 且 held_at 非空；test_reopen_within_90_days_ok：89 天 200、stage=follow_up、held_at 清空；test_reopen_exactly_90_days_still_ok：90 天 200；test_reopen_after_90_days_is_409：91 天 409 REOPEN_WINDOW_EXPIRED、detail.limit=90、stage 仍 on_hold；test_reopen_on_non_hold_stage_is_409：409 ILLEGAL_TRANSITION；test_revert_two_step_history_goes_back_only_one：history 长度 4 时回退后 stage=meeting（不是退回 follow_up）。

AC4 原文：用一份虚构的六阶段配置也能跑通同一引擎（测试）
判定方式：另写一份与撮合毫无共同阶段名的六阶段配置（intake→scoping→quoting→review→awarded，外加 parked），用同一个 load() / Engine 走完全程；并做三组反证——撮合的阶段名在该配置下必须 409、重开窗口取自配置（30 天而非 90 天）、四类非法配置（未知终态、自环、不可达阶段、入口不存在）必须在 load() 阶段被拒。自环一条特意加在仍有正常出边的阶段上，否则会被「不可达阶段」抢先拦下，看起来通过但其实没测到自环规则。
复核命令：python -m pytest tests/test_ac4_alt_config.py -v
实际输出原文：8 passed。test_demo_config_loads_and_has_six_stages：6 阶段、reopen_days=30，同批断言撮合配置 reopen_days=90；test_demo_config_full_path_runs_on_same_engine：intake→scoping→quoting→review→awarded 全程通过，终态 allowed_targets=()；test_demo_config_rejects_matchmaking_stage_names：intake→meeting 得 409 ILLEGAL_TRANSITION；test_demo_reopen_window_is_30_days：30 天可重开、31 天 409；test_bad_config_is_rejected：entry=nope 抛 SpecError；test_unknown_terminal_stage_is_rejected：terminal 含 ghost 抛 SpecError；test_self_loop_transition_is_rejected：quoting→quoting 抛 SpecError 且消息含「自环」；test_unreachable_stage_is_rejected：多一个 island 阶段抛 SpecError。

E1 原文（交付物：状态机引擎包、撮合商机配置、流转接口、测试、README（配置格式））
判定方式：逐项清点文件，并让分项测试数之和等于全量（漏跑文件立刻红），同时断言全量 SKIPPED=0。
复核命令：python verify.py
实际输出原文：全量 35 passed、0 skipped；分项之和 6+4+5+10+8+2=35 等于全量 35；README 第 3 节给出配置格式逐键含义与校验规则；配置矩阵格数 CELLS=72=6×6×2；打包连打两次 sha256 一致。

E2 原文（质量要求：规则被改坏时测试必须变红，不许把坏代码留在交付件里）
判定方式：20 处关键规则逐个改坏，每处都必须让测试变红；变异只在临时副本做、交付树只读，跑完断言源文件 sha256 未变；打包前另有闸门扫残留，命中即拒绝打包并报编号。
复核命令：python tools/mutate.py
实际输出原文：CAUGHT 20 / MISSED 0 / INVALID 0，交付树未改动 PASS。改坏项举例：任意阶段出口全删、允许自环、前置条件失败改成 409、不检查前置条件、必填原因不校验、回退不限主管、回退不要求原因、回退一路退到入口、重开窗口不限制、重开不看当前阶段、非法跳转返回 400、前置条件恒真、不点名缺哪一方、配置允许自环、配置不校验未知终态。

【数据与保密】
全部虚构：企业 id 为 ent-buyer-001 / ent-seller-002，站点 site-east / site-west，无真实企业或个人。
复核命令：python tools/pii_scan.py
实际输出原文：PII SCAN scanned=34 hits=0（手机号、身份证、邮箱、银行卡、客户名称五类模式均 0 命中）。本单信息仅用于完成本单。

AC5 原文：【统一技术约定】后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis；业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数；配置与密钥只从环境变量读取
判定方式：不 mock、直接查库，与 ORM 声明走两条独立路径。①连的是不是真 PostgreSQL 16：`show server_version` 与 `current_setting('server_version_num')`；②建表权是不是归 Alembic：回读 `alembic_version` 表；③id 与时间列是不是原生类型：查 `information_schema.columns` 逐列比对，另做 `::uuid` 强转与 timestamptz 偏移换算两条行为验证；④ORM 声明会不会与迁移漂移：把 ORM 列类型编译成 PostgreSQL DDL 与迁移建出的类型逐列比对（这条是补的，因为它能抓到「库里是 uuid、ORM 写成 String(36)」这种静默漂移）；⑤连接串来源：只读 `DATABASE_URL` 环境变量。
复核命令：python tools/pg_evidence.py
实际输出原文：DIALECT=postgresql；SERVER_VERSION=16.2；SERVER_VERSION_NUM=160002；ALEMBIC_VERSION=0001_initial；COLUMN opportunity.id => uuid；COLUMN opportunity.created_at => timestamp with time zone；COLUMN opportunity.updated_at => timestamp with time zone；COLUMN opportunity.deleted_at => timestamp with time zone；COLUMN opportunity.held_at => timestamp with time zone；COLUMN opportunity_stage_log.id => uuid；COLUMN opportunity_stage_log.opportunity_id => uuid；COLUMN opportunity_stage_log.at => timestamp with time zone；NATIVE_OK=8/8。

AC6 原文：请补一个 Alembic 迁移（opportunity 与 opportunity_stage_log，用原生 uuid 与 timestamptz，upgrade / downgrade 都要有），把用例改成从环境变量取 DATABASE_URL、在真 PostgreSQL 16 上跑一遍并附原始输出
判定方式：迁移文件 `migrations/versions/0001_initial.py` 成对实现 upgrade 与 downgrade；双向性做成测试而不是靠肉眼——降到底后查 `information_schema` 断言四张业务表残留数为 0，再升级回 head 断言全部重建且 `alembic_version` 回到 `0001_initial`。用例连接串统一从 `DATABASE_URL` 取；`verify.py --require-pg` 在缺少 PG 时直接判 FAIL 而不是跳过，`EXPECT_DB_DIALECT` 在测试内当场核对「本次真的跑在声明的那个库上」。变异清单含 `downgrade` 改成空操作这一条，用来证明上述断言确实咬住了降级。
复核命令：python -m pytest tests/test_ac0_persistence.py tests/test_ac5_migration.py -v 与 python verify.py --require-pg
实际输出原文：AC0 持久层/迁移双向 6 passed；AC5 upgrade/downgrade 2 passed；DOWNGRADE_DROPPED=4；REUPGRADE_OK=yes；`--require-pg` 档 SUMMARY 29/29 PASS | SKIP 0（未真跑，不计入通过），其中全量用例 35 passed。变异 M20_downgrade变空操作 被 test_downgrade_drops_every_table 抓到：FAILED tests/test_ac5_migration.py::test_downgrade_drops_every_table - AssertionError: downgrade 之后不应残留业务表，实际残留 ['audit_log','event_outbox','opportunity','opportunity_stage_log']。
