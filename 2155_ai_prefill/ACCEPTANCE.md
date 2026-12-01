# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`（离线，不需要 API key）

【验收证据（四元组）】

AC1 原文：提示词文件、JSON Schema 与 60 条评测集文件均已提交，评测集全部为虚构数据
判定方式：三件文件各自断言存在且内容合规——提示词必须带版本号与硬性禁止条款、且把 30 个标签白名单逐字写出；Schema 用 draft 2020-12 的 check_schema 校验合法性并断言 required 八字段；评测集断言恰好 60 条且桶分布为供给 25 / 需求 25 / 无效 10。虚构性单独断言：每条样例都过联系方式检测（手机号/邮箱等正则），且不含常见真实企业名（这些名字在测试里拆成字符拼接写，避免检查器自伤）。
复核命令：python -m pytest tests/test_ac1_assets.py -v
实际输出原文：8 passed。test_eval_set_shape 断言 buckets == {"supply": 25, "demand": 25, "invalid": 10} 通过；test_eval_set_is_fictional 对 60 条样例逐条过 8 类联系方式正则，命中 0；test_schema_file_is_valid_json_schema 通过 jsonschema.Draft202012Validator.check_schema；test_prompt_lists_tag_whitelist_verbatim 断言 30 个标签在提示词里逐个可找到，缺失数 0；test_builtin_validator_matches_jsonschema 对 5 个用例比对双轨结论，分歧 0。

AC2 原文：评测报告显示 type 准确率 ≥ 90%、category 准确率 ≥ 80%，并附逐条结果表
判定方式：指标由 pkg/eval_helpers.py 统一计算，评测报告与测试断言调用同一段代码，避免两处各写一份而互不对账。报告里的数据源由报告自己声明，测试按该源复算并比对数字。逐条表要求 60 行且 id 集合与计算结果完全一致。另配两条反证：把 baseline.classify_type 改成恒返回 supply、把 classify_category 改成恒返回单一类，指标必须掉到阈值以下——满分指标若不带能打破它的开关，就只是恒真的装饰。
复核命令：python tools/eval.py --source replay 与 python -m pytest tests/test_ac2_metrics.py -v
实际输出原文：type 100.0% (60/60)  category 88.0% (44/50)  tags越界 0  联系方式 0  编造金额 0  无效 10/10；降级 0  重试修好 2；RESULT PASS。7 passed。test_metric_drops_when_type_classifier_breaks：把 type 判定改成恒 supply 后准确率降到阈值以下（断言 < 0.90 成立）；test_metric_drops_when_category_classifier_breaks：分类恒单一后（断言 < 0.80 成立）。规则基线作为对照单独断言：type 95.0%、category 86.0%。

AC3 原文：评测报告显示标签全部来自字典、含联系方式输出 0 条、编造金额输出 0 条
判定方式：三个 0 都不靠「扫描 0 命中」自证——每条检测规则都配正例，必须真的命中；同时配负例，必须不误报。正例覆盖 8 类联系方式（邮箱、手机号、带分隔符手机号、座机、QQ、微信含「加vx聊」、网址、裸域名）与金额抽取；负例用业务文本（「工厂有 12 条注塑线」「预算按每平米 3 元谈」等）断言不误报。编造金额的判据是「输出里出现、源文本里没有的金额数值」，同一金额换写法不算编造。标签越界在管线里是独立的后置检查，不过就走重试/降级。
复核命令：python -m pytest tests/test_ac3_tags_contacts_amounts.py -v
实际输出原文：6 passed。test_contact_detector_fires_on_every_pattern：8 类规则逐条命中（email/mobile/mobile_sep/landline/qq/wechat/url/domain 全部出现在命中种类里）；test_contact_detector_does_not_false_positive：5 条业务文本误报 0；test_amount_detector_fires_and_preserves：find_amounts("预算按每平米 3 元谈") 命中 1 条，fabricated_amounts("预算 5 元","…3 元…") == ["5 元"]，同金额换写法返回 []; 实测本次全量：tags越界 0、联系方式 0、编造金额 0。

AC4 原文：10 条无效输入全部返回 type=null 且带 reject_reason
判定方式：断言 10/10 同时满足 type=null 且 reject_reason 非空，并断言这 10 条确实来自评测集的 invalid 桶（不能靠把有效样例算成无效来凑数），reject_reason 长度 ≤120 字。反证：把 baseline 的无效输入检测列表清空，10/10 必须掉下来——否则「10/10」可能只是「碰巧全判 null」。
复核命令：python -m pytest tests/test_ac4_invalid.py -v
实际输出原文：5 passed。summarize() 给出 invalid=10、invalid_ok=10；test_null_branch_drops_when_detector_disabled：清空 _INVALID 后 invalid_ok 降到 10 以下（断言成立），说明这条断言确实咬住了检测逻辑；test_degraded_result_is_marked_and_never_pretends_success：降级结果 degraded is True、title 为输入前 30 字、type 为 None。

E1 原文（交付物：提示词文件、输出 JSON Schema、60 条虚构评测集（JSONL）、评测脚本、评测报告、README）
判定方式：逐项清点文件存在性，并让六个分项测试数之和等于全量（漏跑文件立刻红），同时断言全量 SKIPPED=0。
复核命令：python verify.py
实际输出原文：分项之和 == 全量 通过；无跳过用例 SKIPPED=0。

E2 原文（质量要求：规则被改坏时测试必须变红，不许把坏代码留在交付件里）
判定方式：12 处关键实现逐个改坏，每处都必须让测试变红。变异只在临时副本做、交付树只读，跑完断言源文件 sha256 未变；写入变异体后先做语法检查，语法错误记 INVALID 不算抓到；必须出现用例级 FAILED 行才算 CAUGHT，只有非零退出码记 WEAK。
复核命令：python tools/mutate.py
实际输出原文：MUTATION SUMMARY  CAUGHT 12 / MISSED 0 / INVALID 0 / WEAK 0；交付树未改动 PASS。改坏项：联系方式检测恒不命中、手机号正则少一位、金额检测恒空、编造金额一律放过、分类恒为单一类、type 恒判供给、无视无效输入、描述下限放宽到 0、降级结果不标记、提示词删掉标签白名单、内置校验恒真、后置检查不查编造金额。

【数据与保密】
全部虚构：评测集 60 条样例均为自撰场景，无真实企业名、人名、手机号、邮箱、网址。
复核命令：python tools/pii_scan.py 与 python tools/selftest_pii.py
实际输出原文：SELFTEST 4/4 命中 | 误报 0；PII SCAN scanned=26 hits=0（跳过的文件逐条打印：SHA256SUMS 与检查器自身）。本单信息仅用于完成本单。

【指标口径说明】
type 准确率分母 60（含 10 条无效输入）；category 准确率分母 50（无效输入没有 category）；这两个分母口径写死在 pkg/eval_helpers.py 的 summarize() 里，报告与测试共用同一段代码。
