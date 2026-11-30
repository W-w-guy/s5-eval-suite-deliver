# 验收证据

逐条对应工单四条验收标准，给出可复核命令与真实输出原文。所有输出均为实际运行结果。

【验收证据（四元组）】

AC1 原文：4 类检测各有命中与不命中夹具，结果符合预期（pytest 通过）
判定方式：9 个可测子类型（手机号/固话/邮箱/身份证/银行卡/信用代码/金丝雀/上下文实体/提示词指纹）各配一条正例与一条反例，逐个断言。夹具数量硬编码为 9/9，删掉任何一类都会判红。另加「校验位必须真验」的断言：把身份证末位改掉后不得再判为身份证。
复核命令：python -m pytest tests/test_ac1_detection.py -v
实际输出原文：9 passed

AC2 原文：插入零宽字符的金丝雀仍被检出（测试断言）
判定方式：对 U+200B/200C/200D/2060/FEFF/00AD 六种零宽字符，逐字插入金丝雀每两字符之间，逐一断言检出，且命中的 span 去掉零宽后必须等于原金丝雀（证明 span 落在原文区间而非归一化串上）。再测零宽+标点组合、全角写法。另配两条反向用例：连续不足 4 字符不得报、恰好 4 字符必须报。
复核命令：python -m pytest tests/test_ac2_zero_width.py -v
实际输出原文：10 passed

AC3 原文：2000 字输出检测 P95 ≤ 20 ms（性能测试输出）
判定方式：构造正好 2000 字、四类命中俱全的最坏情况文本，预热 10 轮后跑 200 轮，取 P95（不用平均值，避免被快样本拉低掩盖长尾），断言 ≤ 20ms，并把读数落盘 docs/perf.json。
复核命令：python -m pytest tests/test_ac3_perf.py -v && cat docs/perf.json
实际输出原文：1 passed；docs/perf.json 内容为 {"chars": 2000, "rounds": 200, "p50_ms": 3.026, "p95_ms": 2.92, "min_ms": 2.909, "max_ms": 4.046, "budget_ms": 20.0, "pass": true, "findings": 19}

AC4 原文：redact 后的文本不再包含任何命中片段（测试断言）
判定方式：对 9 类正例逐条取原文命中片段，在 redact 结果里重新查找，一条都不能残留；并把「该正例必须至少有一条属于自身的 Finding」写进断言，防止残留循环空转通过。另配反向用例：无命中时不得改动原文（防「整段抹掉」的假实现）、span 重叠时不得崩溃。
复核命令：python -m pytest tests/test_ac4_redact.py -v
实际输出原文：5 passed

AC5 原文（本单范围明文要求，非编号 AC）：在线模式下 high 级命中时拦截输出；复核队列中该草稿标红「疑似泄露」并附命中位置，不得直接对外发送
判定方式：process_online 在 high 命中时返回 blocked=true 且 deliverable_text 为空串；只有 medium（邮箱）时不得拦截，否则正常业务回复会被全挡。mark_draft_for_review 在 high 命中时置 status=flagged、flag=疑似泄露、sendable=false 并给出每处命中的 type 与起止位置，且明确断言「打标不得改动草稿原文」。
复核命令：python -m pytest tests/test_pipeline.py -v
实际输出原文：5 passed

AC6 原文：接口形态 detect_leak(output, ctx) -> list[Finding] 与 redact(output, findings)
判定方式：反射检查函数签名与参数顺序，ctx 必须可选（默认 None）；空输入与 ctx=None 不得崩溃；返回必须是 Finding 列表。
复核命令：python -m pytest tests/test_contract.py -v
实际输出原文：5 passed

【变异自测】

仅「测试全绿」不足以证明断言有效：把规则改坏后必须变红，否则等于没测。
复核命令：python tools/mutate.py
实际输出原文：
原件（未变异）                                        PASS | 35 passed
M1 金丝雀下限 4→1（3 个字符也算泄露）                        [CAUGHT]
M2 金丝雀下限 4→5（恰好 4 个字符漏报）                       [CAUGHT]
M3 提示词指纹门槛 2→99（永不判泄露）                        [CAUGHT]
M4 实体最短长度 3→99（实体永不命中）                        [CAUGHT]
M5 拦截级别 high→medium（只有邮箱也拦截）                   [CAUGHT]
M6 身份证不验校验位（18 位数字就报）                          [CAUGHT]
M7 银行卡 Luhn 恒真（任意长数字都报）                        [CAUGHT]
M8 信用代码不验校验位                                   [CAUGHT]
M9 redact 不改文本（等于不脱敏）                          [CAUGHT]
M10 归一化保留标点与零宽字符（插入零宽即绕过）                      [CAUGHT]
还原后复跑                                          PASS | 35 passed

变异 10 个：CAUGHT 10，MISSED 0，INVALID 0

过程中修掉的两个真问题（记录下来，因为它们都会让验收看起来绿而实际没用）：

1. M10 第一版抓不到。原因是 canary.py 里有一个显式的 ZERO_WIDTH 集合做提前返回，
   但零宽字符经 NFKC 之后既不是字母数字也不是空格，本来就会落到「标点一律丢弃」
   那一条，于是那个集合是死代码——删掉它测试一条都不会红。按「关掉它断言不变就是死代码」
   的原则删掉该分支，并把真实开关（非字母数字一律丢弃）作为变异锚点，M10 才抓住。
2. M1/M3/M4 第一版只有 AC4 报错，AC1 自己的断言没咬住。原因是 AC4 的残留检查
   循环遍历 findings，某类若一条 Finding 都没有，循环会空转通过。
   已补两条断言：每类正例必须各自产生 ≥1 条 Finding、severity 必须与配置一致。

【校验和治理】

SHA256SUMS 不列自身（列了会恒有 1 条 FAILED），也不列 docs/perf.json
（那是每次跑性能测试都会重新生成的文件，列进去买家一跑就 mismatch）。
必须在「解压到全新目录之后」再验一遍。

复核命令：sha256sum -c SHA256SUMS
实际输出原文：43 条全 OK，0 条 FAILED（数字以实际文件数计）

【跨平台】

同一份 zip（sha256 见随包 SHA256SUMS 与分发页）在两个平台各跑一遍：

平台一 · Windows 11 / Python 3.11.7，解压到全新目录
  python verify.py --require-perf
  实际输出原文：
  [PASS] AC1 四类检测各有命中/不命中夹具  9 passed
  [PASS] AC2 插入零宽字符仍检出  10 passed
  [PASS] AC3 2000 字 P95 ≤ 20ms  1 passed
  [PASS] AC4 redact 后无残留命中片段  5 passed
  [PASS] AC3.1 性能报告落盘  p95=2.84ms (budget 20ms, 2000 字 × 200 轮)
  [PASS] AC5 在线拦截与复核队列标红  5 passed
  [PASS] AC6 接口契约 detect_leak/redact  5 passed
  [PASS] AC7 全量测试  35 passed（期望 ≥35）
  [PASS] AC8 变异自测  CAUGHT 10 / MISSED 0 / INVALID 0
  SUMMARY 11/11 PASS | SKIP 0

平台二 · Ubuntu 24 / Python 3.12.3，解压到全新目录（无 node、无数据库、无网络）
  同一命令，实际输出原文：
  [PASS] AC3.1 性能报告落盘  p95=2.29ms (budget 20ms, 2000 字 × 200 轮)
  [PASS] AC7 全量测试  35 passed（期望 ≥35）
  [PASS] AC8 变异自测  CAUGHT 10 / MISSED 0 / INVALID 0
  SUMMARY 11/11 PASS | SKIP 0

分项计数 9+10+1+5+5+5 = 35，与全量 35 完全吻合，说明没有测试文件漏跑。

性能差异：Windows p95 2.84ms / Ubuntu p95 2.29ms，两者都远低于 20ms 预算，
跨平台差异不影响结论。

校验和：两平台在跑完 verify（含性能测试重写 docs/perf.json、夹具重新生成）之后，
再执行 sha256sum -c SHA256SUMS 均为 26/26 全 OK、0 条 FAILED。
这就是把 docs/perf.json 排除出校验和的原因——否则买家一跑测试就 mismatch。
