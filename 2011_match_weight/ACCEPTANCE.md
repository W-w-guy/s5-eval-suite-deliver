# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py --require-pg`（PostgreSQL 16 档）

【验收证据（四元组）】

AC1 原文：无法同时存在两个 active 版本（测试）
判定方式：三层验证，缺一不可。① 正常切换：激活 v2 时 v1 自动 retired，库里同时只有 1 个 active；② 数据库层：绕过应用层直接改第二个版本为 active，必须被部分唯一索引拒绝——这一条才是真保证，应用层 if 检查在并发下会双双通过；③ 索引定义本身：查 pg_indexes 断言 DDL 里既含 UNIQUE 又含 WHERE，不是「索引名存在」就算过。另配两条共存测试：三个 draft 必须能共存、active+retired+draft 三种状态可同时存在（这是「部分」索引的意义，普通唯一索引会把 draft 也限成一条）。
复核命令：python -m pytest tests/test_ac1_single_active.py -v
实际输出原文：10 passed。test_only_one_active_after_switch：切换后 actives 长度为 1，v1.status == "retired"；test_database_rejects_second_active_directly：绕过 service 直接置 active 抛 IntegrityError，事后 actives 仍为 1；test_partial_unique_index_exists：索引名 uq_weight_version_one_active 在库中存在；test_multiple_drafts_can_coexist：drafts 长度 3；test_draft_active_retired_can_coexist：active 1 个、retired ≥1 个、draft 2 个；test_retired_cannot_be_reactivated：409 ALREADY_RETIRED。

AC2 原文：权重之和不等于 1 时激活返回 422（测试）
判定方式：边界必须用会产生差异的输入——和=0.999 在容差（±0.001）内必须通过，和=0.99 必须拒绝；和=1.001 通过、和=1.01 拒绝。只测「和=0.5 被拒」测不出容差是否真的实现。容差比较用定点整数而非浮点：0.349+0.2+0.2+0.1+0.1+0.05 在 IEEE 双精度下得 0.9989999999999999，与 1 的差略大于 0.001，浮点比较会误拒这条边界用例（实测踩过，已修）。另断言激活失败后版本仍留在 draft、非主管激活是 403 而非 422（两者必须能分辨）。
复核命令：python -m pytest tests/test_ac2_weight_sum.py -v
实际输出原文：8 passed。test_weights_sum_below_tolerance_boundary：0.999 → 200 且可激活，0.99 → 422；test_weights_sum_above_tolerance_boundary：1.001 → 200，1.01 → 422；test_failed_activate_leaves_version_in_draft：状态仍 draft、activated_at 仍为 None；test_negative_weight_rejected / test_missing_factor_rejected：均 422 WEIGHTS_INVALID；test_non_supervisor_activate_returns_403：403 FORBIDDEN；test_validate_weights_directly：detail.tolerance == 0.001。

AC3 原文：20 个虚构批次 replay 后得分与排序与原记录完全一致（测试）
判定方式：20 个批次由确定性递推生成（不用随机数，保证任何人任何机器重跑都得到同一批数据）。比对做到字面量级：得分按定点整数（六位小数）逐候选比，避免 0.30000000000000004 这类浮点噪声造成假失败；排序按列表逐元素比。另配三条反证——把记录里的得分改掉必须报「得分不同」、把排序反转必须报「排序不同」、把 algo_version 改掉必须 409（证明比对函数不是恒真、且算法版本不一致时不会静默给出不同分数）。再加一条 tie-break 测试：同分候选必须按 id 升序，否则顺序会随 dict 迭代漂移。
复核命令：python -m pytest tests/test_ac3_replay.py -v
实际输出原文：11 passed。test_twenty_batches_replay_identical：20 条全部 identical=True、differences 为空列表；test_replay_scores_match_recorded_exactly：逐候选 to_fixed 相等且 ranking 列表相同；test_replay_detects_tampering：改分后 identical=False 且 differences 含「得分不同」；test_replay_detects_ranking_tampering：反转后含「排序不同」；test_replay_rejects_algo_version_mismatch：409 ALGO_VERSION_MISMATCH；test_tie_break_is_deterministic：三者同分，ranking == ["a","m","z"]。

AC4 原文：切换生效版本后历史推荐的得分不变（测试）
判定方式：这条最容易做成恒真，所以刻意构造**排序会变**的新版本，并先断言「新版本跑同样的输入确实给出不同结果」，再断言「历史记录一字未变」且「它的 replay 仍一致」。两个断言缺一不可：只有前者证明不了历史没被改写，只有后者可能只是因为新旧版本碰巧等价、测的是空集。另有一条直接验证 replay 读的是记录里的版本而不是当前 active——用新权重重算一遍，断言结果与 replay 不同。
复核命令：python -m pytest tests/test_ac4_switch_history.py -v
实际输出原文：4 passed。test_switch_changes_new_runs_but_not_history：新版本排序确实不同（断言通过），历史 scores/ranking 与切换前逐字相同，replay 的 weight_version_id 仍为 v1、code 仍为 w1、identical=True；test_replay_uses_recorded_version_not_active：replay 结果与新权重重算结果不同，且 identical=True；test_multiple_switches_keep_all_history：连续切 3 版，每条 run 均可复现；test_audit_log_written_on_activate：audit_log 有 activate 记录，actor_role=ops_supervisor，detail 含 code=w1。

E0 原文（交付物：模型与迁移、管理接口、replay 函数、测试、README（权重与参数说明））
判定方式：持久层不 mock、直接查库，与 ORM 声明走两条独立路径。①真 PG：show server_version；②建表权归 Alembic：回读 alembic_version；③原生类型：查 information_schema 逐列比对，另把 ORM 列类型编译成 PostgreSQL DDL 与迁移建出的类型逐列比对（防静默漂移）；④索引：查 pg_indexes 取 DDL 原文，断言含 UNIQUE 与 WHERE；⑤迁移双向：降到底后业务表残留数必须为 0，再升级回 head 全部重建。
复核命令：python tools/pg_evidence.py
实际输出原文：DIALECT=postgresql；SERVER_VERSION=16.2（Windows）/16.15（Ubuntu）；ALEMBIC_VERSION=0001_initial；COLUMN match_weight_version.id => uuid；COLUMN match_weight_version.activated_at => timestamp with time zone；COLUMN match_weight_version.created_at => timestamp with time zone；COLUMN match_run.id => uuid；COLUMN match_run.weight_version_id => uuid；COLUMN match_run.created_at => timestamp with time zone；COLUMN audit_log.at => timestamp with time zone；NATIVE_OK=7/7；PARTIAL_INDEX_DDL=CREATE UNIQUE INDEX uq_weight_version_one_active ON public.match_weight_version USING btree (status) WHERE ((status)::text = 'active'::text)；INDEX_IS_UNIQUE=yes；INDEX_IS_PARTIAL=yes；DOWNGRADE_DROPPED=3；REUPGRADE_OK=yes。

【质量：改坏必须变红】python tools/mutate.py
实际输出原文：MUTATION SUMMARY  CAUGHT 20 / MISSED 0 / INVALID 0 / WEAK 0；交付树未改动 PASS。覆盖：激活不退役旧版本、迁移里索引改成非唯一、迁移里索引去掉 WHERE、权重和容差改成严格等于、权重和不校验、负权重不拦、缺因子不拦、非主管也能激活、replay 用当前 active、replay 不比排序、replay 不比得分、算法版本不一致不报错、排序 tie-break 反向、惩罚不扣分、惩罚无上限、切换时改写历史得分、激活不写审计、match_run 不存算法版本、不记快照、active 也能被修改。

【数据与保密】全部虚构：候选 id 形如 b00-c1，组织 org-demo，站点 site-east。
复核命令：python tools/pii_scan.py 与 python tools/selftest_pii.py
实际输出原文：SELFTEST 5/5 命中 | 误报 0；PII SCAN scanned=25 hits=0（跳过文件逐条打印：SHA256SUMS 与检查器自身）。本单信息仅用于完成本单，交付物中不出现客户名称。
