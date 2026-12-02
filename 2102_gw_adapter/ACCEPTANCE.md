# 验收证据（逐条 AC）

本文件由真实运行输出整理，每条给可复跑的复核命令与实际输出原文。
全量复核：`python verify.py`

【验收证据（四元组）】

AC1 原文：3 套厂商 fixture 经适配器归一后输出结构一致，结构比对测试通过
判定方式：结构一致的判据不是「字段都存在」，而是三条硬判据——三家 to_dict() 的键集合完全相同（多一个少一个都算不一致）、每个字段的 Python 类型相同、同一场景下归一后的 finish_reason 相同。「走适配器」是实打实的：用 httpx.MockTransport 把 fixture 喂进 OpenAICompatibleAdapter.chat()，走的是生产代码同一条路径，没有绕过 adapter 直接调归一函数。另配流式归一并断言分片拼接结果与结束原因。
复核命令：python -m pytest tests/test_ac1_structure.py -v
实际输出原文：21 passed。test_all_vendors_normalize_to_identical_key_set：三家键集合均为 {text, finish_reason, usage, model, vendor, vendor_finish_reason}，frozenset 去重后只剩 1 种；test_field_types_identical_across_vendors：text/finish_reason/usage/model/usage.estimated/usage.total_tokens 六个字段类型三家全同；test_same_case_gives_same_normalized_finish_reason：normal→stop、truncated→length、tool_calls→tool_calls，三家归一结果一致而原始取值分别为（stop/length/function_call 与 stop/max_tokens/tool_call 与 end_turn/max_length/tool_use）；test_stream_normalized_across_vendors：三家 SSE 分片拼接结果均为「你好」，末片 finish_reason 均为 stop，index 为 0..n-1。

AC2 原文：finish_reason 各原始取值到 5 个归一值的映射均有单元测试
判定方式：参数化遍历配置里出现的**每一个**原始取值（从 gw_quirks.yaml 推导，不手写样例），逐个断言映射结果；再补三条结构断言——五个归一值都必须有厂商能到达（否则该值是死代码）、每家都能产生 stop/length/content_filter/tool_calls 四个核心值、未知取值必须归 error 而不是原样透传。另测「映射大小写敏感」把宽松行为排除在外。
复核命令：python -m pytest tests/test_ac2_finish_reason.py -v
实际输出原文：28 passed。参数化覆盖 20 条映射（alpha 5 条 + beta 5 条 + gamma 5 条 + 其余），逐条断言通过；test_all_five_normalized_values_are_reachable：五个归一值全部可达，missing=∅；test_unknown_value_falls_back_to_error：'something_new' / '' / 'STOP' / 'length ' 四种输入在 alpha/beta/gamma 上一律归 error；test_none_falls_back_to_error：缺字段归 error 而非 stop。

AC3 原文：fixture 中删掉 usage 后，归一结果 usage.estimated 为 true 且 token 数大于 0
判定方式：按 AC 原文的动作做——从 normal fixture 里**真的把 usage 路径删掉**再跑（不是只用现成的 no_usage fixture），并断言删除真生效（删不掉则判测试本身失效）。token>0 不靠拍脑袋：与本地分词器的独立计算结果交叉核对，证明估算不是写死常数。另配三条反证：厂商给了 usage 时 estimated 必须为 false 且数值取自厂商、只给一半字段也要走估算、估算器对任何非空文本都返回正数。
复核命令：python -m pytest tests/test_ac3_usage.py -v
实际输出原文：17 passed。test_estimates_when_usage_deleted_from_normal：三家 usage 路径删除成功，chat 后 estimated=True 且 total_tokens>0；test_estimate_matches_local_tokenizer：prompt/completion/total 三个数值与 tokenizer.estimate_usage 独立计算完全相等；test_not_estimated_when_vendor_provides_usage：estimated=False 且 prompt_tokens 等于 fixture 里的原值（alpha 128 / beta 140 / gamma 132）；test_partial_usage_falls_back_to_estimate：删掉 completion 后 estimated=True。

AC4 原文：代码中不 import 任何厂商官方 SDK（依赖清单可核对）
判定方式：两条独立路径——AST 扫全部 .py 的 import 语句（不用字符串搜索，避免被注释与文档字符串误伤），以及扫 requirements.txt 的包名。检测器自身必须先能命中：构造 `import openai` 与 `from anthropic import Client` 断言被识别，再断言注释、文档字符串、相对导入不算违规。附加一条「正面清单」断言 requirements.txt 只有 httpx / PyYAML / pytest。
复核命令：python -m pytest tests/test_ac4_no_sdk.py -v
实际输出原文：7 passed。test_detector_catches_violation：'openai' 与 'anthropic' 两个包名均被识别；test_detector_ignores_mentions_in_strings_and_comments：注释与文档字符串里提到 openai/anthropic 返回 []; test_no_vendor_sdk_imported_in_source：全包 .py 扫描违规 0 条；test_requirements_has_no_vendor_sdk：依赖清单违规 0 条；test_requirements_lists_only_allowed_packages：只出现 httpx、PyYAML、pytest。

E5 原文（本单核心卖点：新增一家厂商 = 加一段 YAML，不改代码）
判定方式：现场追加第四家虚构厂商 delta，它的结构与前三家**又不一样**（正文在 candidates.0.parts.0.payload、结束原因叫 finished_by、usage 在 meta.counts 下、错误体是 fault.reason），只写配置，gateway/ 下一行代码不改，断言归一结果与前三家同形、映射与估算自动生效。再加一条 AST 断言扫描 gateway/*.py，不允许出现任何厂商名字面量——防的是「测试过了但代码里偷偷加了 if vendor == 'x'」。该扫描器本身也有正例自证。
复核命令：python -m pytest tests/test_ac5_plugin_vendor.py -v
实际输出原文：8 passed。test_fourth_vendor_normalizes_with_zero_code_change：delta 归一后键集合与前三家完全一致，text 取出、finish_reason=stop、vendor_finish_reason=done、usage 111/22/133 全部正确；test_fourth_vendor_finish_reason_mapping：done→stop、cut_off→length、blocked→content_filter、used_tool→tool_calls、whatever→error；test_fourth_vendor_estimates_usage_when_missing：estimated=True 且 token>0；test_fourth_vendor_content_filter：400+fault.reason=unsafe 归为 CONTENT_FILTERED 且 vendor_code 保留；test_no_gateway_source_file_was_touched 与 test_vendor_names_only_appear_in_config：gateway/*.py 内厂商名字面量 0 处；test_vendor_literal_scanner_catches_violation：扫描器能抓到 'delta' 与 'alpha' 硬编码（自证有效）。

E0 原文（配置校验：写错的 quirks 必须在加载期就炸）
判定方式：逐条构造非法配置断言被拒并指出违反哪条规则——声明 json_schema 却不支持 json_object（降级链会断）、映射目标不在五个归一值内、缺 response_path、缺 capabilities 键、vendors 为空。另测 defaults 与厂商段的合并优先级。
复核命令：python -m pytest tests/test_ac0_config.py -v
实际输出原文：8 passed。test_rejects_json_schema_without_json_object：抛 QuirksError 且消息含 'json_object'；test_rejects_bad_finish_reason_target：目标写成 'truncated' 被拒且消息含 'finish_reason_map'；test_vendor_override_wins_over_defaults：beta 的 read_s=90.0（厂商值覆盖 defaults 的 60.0），alpha 的 connect_s=3.0 继承自 defaults。

【交付物清点】
适配器抽象与通用实现（gateway/adapter.py、gateway/types.py）、gw_quirks.yaml、3 套虚构响应 fixture（实际 18 个文件：3 家 x 6 场景）、单元测试（89 条）、README（含「新增厂商差异的配置方法」四步）。另附 gateway/tokenizer.py（usage 估算）、gateway/quirks.py（配置加载与校验）、tools/mutate.py（22 处变异）。

【质量：改坏必须变红】
复核命令：python tools/mutate.py
实际输出原文：MUTATION SUMMARY  CAUGHT 22 / MISSED 0 / INVALID 0 / WEAK 0；交付树未改动 PASS。22 处覆盖代码侧 15 处（未知值不归 error、缺失归 stop、usage 缺失不估算、估算不标记、有 usage 也强行估算、CJK 按 ASCII 计价、降级链跳过 json_object、降级不注入 schema、原生也注入、内容拦截不判、错误码统一、不回读原始 finish_reason、200+success:false 不判失败、health 把 401 判为不健康、流式序号不自增、硬编码厂名、降级只认 schema）与配置侧 6 处（beta 的 max_tokens 映射、gamma 的 end_turn 映射、gamma 的 json_object 能力、alpha 声明 schema 但关 object、gamma 的 usage 路径）。

【数据与保密】
18 个 fixture 全部虚构：厂商名 alpha/beta/gamma/delta 与域名 *.fict.example.invalid 为占位，正文为自撰文案。
复核命令：python tools/pii_scan.py 与 python tools/selftest_pii.py
实际输出原文：SELFTEST 5/5 命中 | 误报 0；PII SCAN scanned=36 hits=0（跳过文件逐条打印：SHA256SUMS 与检查器自身）。本单信息仅用于完成本单，交付物中不出现客户名称。
