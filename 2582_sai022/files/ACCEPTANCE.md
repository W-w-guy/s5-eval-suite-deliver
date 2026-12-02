# ACCEPTANCE — 逐条 AC（原文 / 判定方式 / 复核命令 / 实际输出原文）

下面「实际输出原文」全部是 `python verify_2582.py` 与 runner 在交付包内的真实 stdout，未经改写。
同一份源码在 Windows 11（Python 3.11）与 Ubuntu（Python 3.12）两侧各跑一遍，日志见 verify_logs/。

【验收证据（四元组）】

AC1 原文：评测集条数与类别分布符合上述要求（脚本自检通过）
判定方式：由 `verify_2582.py` 逐项数出来，而不是靠肉眼读 JSONL。① 三个文件条数分别必须恰好等于 40 / 60 / 50（等于，不是≥）；② 补全集里 `input.conflict` 为真的必须恰好 8 条、`input.missing` 为真的必须恰好 8 条；③ 初判集按 `gold.program_tier` 统计，A/B/C/D 四档各必须在 10~20 之间（工单说「各约 15 条」，这里既断上限也断下限），实测各 15；④ 查重集四个 relation 的计数必须精确等于 same_entity 15 / affiliated 15 / different 15 / uncertain 5；⑤ 另加两条数据质量断言：非弃答的金标值必须能在该条样例的来源文本里找到（防金标凭空出现），信息缺失样例的对应字段必须为 `_abstain` 且确实在所有来源中缺席（防「说缺失其实有」）
复核命令：python verify_2582.py   （看 AC1 开头的 9 条）
实际输出原文：
[ OK ] AC1 补全 40 条 | 40
[ OK ] AC1 补全含 8 条来源冲突
[ OK ] AC1 补全含 8 条信息缺失
[ OK ] AC1 初判 60 条 | 60
[ OK ] AC1 初判四档各约 15 条（10~20 之间） | {'A': 15, 'B': 15, 'C': 15, 'D': 15}
[ OK ] AC1 查重 50 对 | 50
[ OK ] AC1 查重分布 same15/affiliated15/different15/uncertain5 | {'same_entity': 15, 'affiliated': 15, 'different': 15, 'uncertain': 5}
[ OK ] AC1 金标可取证（非弃答值都能在来源里找到）
[ OK ] AC1 应弃答字段确实在所有来源中缺席

AC2 原文：3 类任务都能产出 Markdown 与 JSON 两份报告
判定方式：不看命令有没有报错，而是去数落盘文件。① 跑 `--task all --prompt-version v1`，断言退出码为 0；② 对三个任务各断言 `reports/<task>/2026-11-20-v1.md` 与同名 `.json` 两个文件都存在（共 6 个）；③ 断言 md 里含「Schema 通过率」「平均延迟」「token 用量」三行与「门槛判定」小节（防只写了个标题的空壳报告）；④ 断言查重报告的混淆矩阵真的写进了 md 而不是只躺在 json 里；⑤ 断言初判 json 里六维 MAE 的分项恰好 6 个维度、补全 json 里含字段准确率与无来源填写率；⑥ 另加 6 条「指标真实性」断言：v1 的字段级准确率、冲突样例 8/8、无来源填写率、分档一致率、六维 MAE、relation 准确率都必须等于它们的理论值，并断言分母非零（192 个被填字段 / 60 例 / 50 对）——没有这组断言的话，把来源权威度顺序改反、冲突样例全判错，测试依然全绿
复核命令：python verify_2582.py   （看 AC2 的 23 条）；或直接 ls app/modules/sai/eval/reports/*/2026-11-20-v1.*
实际输出原文：
[ OK ] AC2 v1 全任务退出码 0 | rc=0
[ OK ] AC2 lead_enrich 生成 md
[ OK ] AC2 lead_enrich 生成 json
[ OK ] AC2 lead_assess 生成 md
[ OK ] AC2 lead_assess 生成 json
[ OK ] AC2 lead_dedup 生成 md
[ OK ] AC2 lead_dedup 生成 json
[ OK ] AC2 查重报告含混淆矩阵（4x4）
[ OK ] AC2 混淆矩阵写进 md
[ OK ] AC2 初判报告含六维 MAE 与分档一致率
[ OK ] AC2 补全报告含字段准确率与无来源填写率
[ OK ] AC2 v1 补全字段级准确率为 1.0（规则基线必须与金标一致） | 1.0
[ OK ] AC2 v1 来源冲突样例全字段正确 8/8（专抓来源权威度顺序） | 8/8
[ OK ] AC2 v1 无来源填写率为 0（信息缺失必须弃答而不是猜） | 0.0
[ OK ] AC2 v1 初判分档一致率为 1.0 且六维 MAE 为 0 | tier=1.0 mae=0.0
[ OK ] AC2 v1 查重 relation 准确率为 1.0 | 1.0
[ OK ] AC2 指标分母非零（40 例×5 字段 / 60 例×6 维 / 50 对） | 192 字段 / 60 例 / 50 对
落盘文件实测：lead_enrich v1 md 852 B / json 630 B；lead_assess v1 md 933 B / json 683 B；lead_dedup v1 md 893 B / json 680 B（共 6 个文件）
混淆矩阵实测：{'same_entity': {'same_entity': 15}, 'affiliated': {'affiliated': 15}, 'different': {'different': 15}, 'uncertain': {'uncertain': 5}}

AC3 原文：把门槛调到不可能达到的值时，命令返回非零退出码
判定方式：四条门槛各做一次「对照 + 抬高」两次运行，缺一不可——只跑抬高那一次拿到 rc=1 是不够的，因为 rc=1 可能来自别的报错而不是门槛生效（那是假红）。① 先跑默认门槛断言 rc=0（对照组）；② 再把该门槛调到物理上不可能达到的值断言 rc≠0 且 stdout 里出现 `THRESHOLD NOT MET`；③ 四个门槛分别是 Schema 通过率→1.01（>1）、无来源填写率上限→-0.01（<0）、分档一致率→1.0001（>1）、relation 准确率→1.0001（>1）；④ 另用 v0（改版前基线）在真实默认门槛下跑一遍，断言 rc=1 且未达标项覆盖 Schema/无来源/分档/relation 四类——这条证明门槛在正常参数下也真的会拦
复核命令：python verify_2582.py（看 AC3 的 13 条）；或直接跑 python -m app.modules.sai.eval run --task all --prompt-version v1 --min-schema-pass 1.01; echo $?
实际输出原文：
[ OK ] AC3 v0（改版前）退出码非 0 | rc=1
[ OK ] AC3 非零时打印未达标项
[ OK ] AC3 报告 json 里写明 fails
[ OK ] AC3 门槛调到不可能达到时返回非零：Schema 通过率门槛 1.01（>1 不可能达到） | 对照 rc=0 / 抬高后 rc=1
[ OK ] AC3   └ 且报出被违反的那条门槛（--min-schema-pass） | ['THRESHOLD NOT MET: Schema 通过率 1.0000 < 1.0100']
[ OK ] AC3 门槛调到不可能达到时返回非零：无来源填写率上限 -0.01（<0 不可能达到） | 对照 rc=0 / 抬高后 rc=1
[ OK ] AC3   └ 且报出被违反的那条门槛（--max-no-source-fill） | ['THRESHOLD NOT MET: 无来源填写率 0.0000 > -0.0100']
[ OK ] AC3 门槛调到不可能达到时返回非零：分档一致率门槛 1.0001（>1 不可能达到） | 对照 rc=0 / 抬高后 rc=1
[ OK ] AC3   └ 且报出被违反的那条门槛（--min-tier-consistency） | ['THRESHOLD NOT MET: 分档一致率 1.0000 < 1.0001']
[ OK ] AC3 门槛调到不可能达到时返回非零：relation 准确率门槛 1.0001（>1 不可能达到） | 对照 rc=0 / 抬高后 rc=1
[ OK ] AC3   └ 且报出被违反的那条门槛（--min-relation-acc） | ['THRESHOLD NOT MET: relation 准确率 1.0000 < 1.0001']
[ OK ] AC3 未达标项覆盖 Schema/无来源/分档/relation 四类 | ['无来源填写率 0.0400 > 0.02', '分档一致率 0.3333 < 0.75', 'Schema 通过率 0.5833 < 0.98', 'relation 准确率 0.6000 < 0.80']
[ OK ] AC3 可接 CI（退出码语义清晰：0=全达标，1=有未达标）

AC4 原文：评测集经正则扫描不含手机号、邮箱、身份证号格式的字符串
判定方式：先证明检测器有效，再报 hits=0——顺序不能反。① 检测器自测：三类模式各配一条违规样例（手机号、邮箱、身份证号），断言每条都必须被命中；再配一条正常业务文本，断言 0 误报。不做这一步的话，hits=0 与「正则写错恒不命中」在输出上完全一样，是假绿；② 对整棵交付树扫描，断言 hits=0（扫描时跳过检测器自己的自测样例文件，否则命中的是检查器的测试数据而不是业务数据）；③ 对三份评测集拼接后的文本再做三条独立正则断言（手机号 / 邮箱 / 身份证号），不经过 pii_scan 模块，避免「两条结论都来自同一段代码」
复核命令：python verify_2582.py（看 AC4 的 7 条）；或 python tools/pii_scan.py --selftest && python tools/pii_scan.py
实际输出原文：
[ OK ] AC4 检测器自测：三类违规样例全部命中（证明 hits=0 不是正则失效） | 3/3 命中
[ OK ] AC4 检测器自测：正常业务文本 0 误报
[PASS] 检测器能命中 手机号 违规样例
[PASS] 检测器能命中 邮箱 违规样例
[PASS] 检测器能命中 身份证 违规样例
[PASS] 正常业务文本 0 误报
SELFTEST 4/4 命中 | 误报 0
[ OK ] AC4 selftest 子命令返回 0
[ OK ] AC4 全仓 PII 扫描 0 命中
[ OK ] AC4 评测集单独扫描也无手机号
[ OK ] AC4 评测集单独扫描也无邮箱
[ OK ] AC4 评测集单独扫描也无身份证号

【整体读数】

汇总：TOTAL 52, PASS 52, FAIL 0（Windows 11 / Python 3.11）
汇总：断言分布 AC1 9 条 / AC2 23 条 / AC3 13 条 / AC4 7 条，合计 52
汇总：变异测试 MUTATION PASS（7/7 被抓到，MISSED 0，INVALID 0）
汇总：PII SELFTEST 4/4 命中 | 误报 0；全树扫描 hits=0
