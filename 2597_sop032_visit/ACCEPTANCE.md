# ACCEPTANCE — 逐条 AC 判定（原文 / 判定方式 / 复核命令 / 实际输出原文）

> 本文件由 `tools/build_accept.py` 从 `verify.py` 与 `tests/test_visit_ac.py` 的**真实 stdout** 生成，数字未经手工修改。生成命令：`python tools/build_accept.py`。

## AC1

**原文**：sop-lint 检查通过，导入后可以成功发布

**判定方式**：sop-lint 检查通过，导入后可以成功发布——对工单点名路径的正本跑 `python -m sop.lint sop/templates/visit.json`，断言 ERROR 数与 WARN 数同时为 0；再把模板置 status=published 断言发布成功且 template_id 不变。反向：另用 10 类非法配置（缺 metric、template_id 空串、example_data_virtual 非 true、trigger.type 未知、event 名不合规、cancel_on 写中文、步骤 id 重复、缺 role、escalate 非法、due.unit/anchor/offset 非法、条件步骤缺 condition、正文写真实手机号/邮箱）逐个验证 lint 真的按对应错误码拦下（E001/E002/E003/E010/E011/E012/E021/E022/E024/E025/E026/E027/E028/E029/E030），证明这条判据不是恒真。

**复核命令**：`python -m sop.lint sop/templates/visit.json；python tests/test_visit_ac.py`

**实际输出原文**：
[PASS] [AC1] 全部用例通过  sop-lint 通过（0 error）；sop-lint 无警告（0 warn）；导入后可发布（status=published 且 template_id 不变）；E001 删顶层必填 metric 被 lint 拦下且报 E001；E002 template_id 空串 被 lint 拦下且报 E002；…等 14 项  实测=14/14 通过

## AC2

**原文**：visit.scheduled 生成 1 个实例，绑定 visit，第①步 state=active、role=前台、due 等于预约时间当时

**判定方式**：visit.scheduled 生成 1 个实例，绑定 visit，第①步 state=active、role=前台、due 等于预约时间当时——在冻结时钟 2026-03-02 09:00 下发一次 visit.scheduled，断言实例数恰为 1、绑定对象为 visit、第①步 state=active、role=前台、due 与预约时刻相同（offset=0）。反向对照：换一个非本模板的事件（visit.cancelled 等）后实例数必须仍为 0，证明触发确实来自配置而不是恒触发。

**复核命令**：`python tests/test_visit_ac.py`

**实际输出原文**：
[PASS] [AC2] 全部用例通过  visit.scheduled 生成 1 个实例；实例绑定对象为 visit 且 id 正确；第①步 state=active；第①步派给前台；第①步时限为预约时间当时（offset=0）；…等 6 项  实测=6/6 通过

## AC3

**原文**：第①步 arrived=false 后实例 cancelled、通知招商顾问、cancel_reason 有记录、②至⑤步不再激活

**判定方式**：第①步 arrived=false 后实例 cancelled、通知招商顾问、cancel_reason 有记录、②至⑤步不再激活——提交第①步并令 arrived=false，逐项断言：实例 state 变为 cancelled、通知调用里出现「招商顾问」、cancel_reason 非空、②③④⑤四步 state 全不为 active。反向对照：arrived=true 时实例必须仍为 active（不能一刀切取消）。

**复核命令**：`python tests/test_visit_ac.py`

**实际输出原文**：
[PASS] [AC3] 全部用例通过  选未到访后实例被取消；已通知招商顾问；取消原因有记录；第②至⑤步不再激活；反向对照：到访时实例不取消  实测=5/5 通过

## AC4

**原文**：purpose=面试 时②③④⑤逐个为 skipped、每步 skip_reason 都写明 condition 不满足

**判定方式**：purpose=面试 时②③④⑤逐个为 skipped、每步 skip_reason 都写明 condition 不满足——以 purpose=面试 建单并完成第①步，把②③④⑤四步的 state 逐个值（②=skipped ③=skipped ④=skipped ⑤=skipped）写进断言，再逐条断言四步 skip_reason 均非空且指明条件不满足。两条反向对照：目的为招商时第②步必须 active；第①步未完成时②至⑤步必须尚未 skipped（跳过是被前一步触发的，不是初始态）。

**复核命令**：`python tests/test_visit_ac.py`

**实际输出原文**：
[PASS] [AC4] 全部用例通过  ②=skipped ③=skipped ④=skipped ⑤=skipped（四步逐个均为 skipped）；每步 skip_reason 均已记录（四步逐个）；跳过原因指明是条件不满足；反向对照：目的为招商时第②步 active；反向对照：第①步未完成时②至⑤步尚未跳过  实测=5/5 通过

## 工单点名但不在 4 条 AC 内的交付项（范围类证据）

逐项对齐工单【本单范围】与【交付物】：工单点名路径存在且与副本一致、四件交付物存在且非空、第③步 checklist 恰六条且六个点位各占一条、lint 0 error 0 warn、PII 无命中、变异无盲区、全量用例通过、打包幂等。

**复核命令**：`python verify.py` 与 `python tests/test_visit_ac.py`

**实际输出原文**：
[PASS] [范围] 工单点名路径 sop/templates/visit.json 存在  sop\templates\visit.json
[PASS] [范围] 顶层副本与工单路径正本逐字节一致  templates/visit.json
[PASS] [范围] 交付物存在且非空：模板 JSON（工单点名路径）  sop\templates\visit.json（5091 字节）
[PASS] [范围] 交付物存在且非空：步骤说明文档  docs\steps-visit.md（3522 字节）
[PASS] [范围] 交付物存在且非空：讲解话术与检查项文本  docs\scripts-visit.md（631 字节）
[PASS] [范围] 交付物存在且非空：集成测试  tests\test_visit_ac.py（14276 字节）
[PASS] [范围] 第③步 checklist 恰 6 条、六个点位各占一条  6 条 / 点位 各 1 条
[PASS] [范围] sop-lint 对正本 0 error / 0 warn  0 error / 0 warn
[PASS] [范围] 包内无真实个人信息/客户名称  scanned=23 hits=0
[PASS] [范围] 变异自测（校验器与引擎无盲区）  检出 24 / 漏检 0
[PASS] [范围] 全量验收用例  35 项：PASS 35 / FAIL 0
[PASS] [范围] 打包幂等（连打两次同 sha256）  两次一致

## 汇总

SUMMARY 16/16 PASS | SKIP 0（未真跑，不计入通过）
