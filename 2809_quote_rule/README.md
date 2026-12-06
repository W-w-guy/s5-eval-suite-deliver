# 会员空间平台 · 招商闭环：九五折以内报价按价格规则表算价的用例

本包为「招商闭环报价算价」交付物：价格规则表 v1（金额以分存整数）、算价引擎（Decimal + ROUND_HALF_UP、分期尾差全部计入最后一期）、报价页（服务端渲染 + 真实 JS，Playwright 可驱动）、preview 接口、中文报价单 PDF（reportlab + 内嵌 Noto Sans SC 子集，字节可复现）、夹带自定义单价的 422 拦截、已租与已预留房间的可选性控制、6 组期望金额 JSON 与 6 份 PDF 样例、6 张真实浏览器截图。

## 一条命令复跑

```
python tools/gen.py             # 重新生成 docs/ 下全部交付物
python tools/verify.py          # 逐条断言 AC（42 条），任何一条失败即非零退出
python -m pytest tests -q       # 用例逐条比对 CSV 期望值
python tools/mutate.py          # 变异测试：改坏引擎 7 处，每处都必须让 verify 变红
python tools/build_docs.py      # 由实跑结果重生成 README / DATA_PROVENANCE / ACCEPTANCE
python tools/make_zip.py        # 打包 + SHA256SUMS
```

## 环境依赖

- Python 3.11+（已在 3.11.7 与 3.12.3 实跑）。
- **必需**：`reportlab`（生成中文报价单 PDF）、`pypdf`（PDF 文本提取的第一条路径）。
- **可选**：`playwright` + Chromium（AC1 的浏览器路径）。装了则 6 条浏览器断言真跑；没装则记 SKIP（不带 --require-browser 时不判失败），零依赖路径仍可完整复跑。
- **可选**：`fonttools`（重做字体子集时需要；只用已随包的 data/fonts/NotoSansSC-Subset.ttf 则不需要）。
- 安装：`pip install reportlab pypdf` ；要做浏览器路径再 `pip install playwright && python -m playwright install --with-deps chromium`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `pkg/engine.py` | 业务规则引擎 + 示例定义 + 情形编号 |
| `pkg/render.py` | 逐例 Markdown 渲染 |
| `pkg/engine.py` | 价格规则表 v1、算价引擎（Decimal + ROUND_HALF_UP）、6 组报价定义 |
| `pkg/quote_service.py` | 预览算价、报价记录与中文 PDF 生成、自定义单价 422、房间可选性校验 |
| `pkg/pdfwriter.py` | 中文报价单 PDF（reportlab + 内嵌 Noto Sans SC 子集，invariant=1 字节可复现） |
| `pkg/pdfreader.py` | PDF 文本提取两条路径（自写 ToUnicode 解析 + pypdf），互相比对 |
| `pkg/webapp.py` | 报价页与 preview 接口（零依赖 http.server，页面含真实 JS） |
| `pkg/browser.py` | Playwright 驱动：真实点选、等待 JS 回填、读 DOM、截图 |
| `pkg/page.py` | 服务端渲染报价页（零依赖路径，买家无需装浏览器即可复算） |
| `pkg/scenarios.py` | 11 个场景：双路径三方相等、中文 PDF 提取、字形覆盖、自定义单价、错误码、版本号、房间可选性（后端 + DOM）、四舍五入方向 |
| `data/price_rules_v1.csv` | 价格规则表 v1 |
| `data/expected/Q1~Q6.json` | 6 份期望金额 JSON |
| `data/quotes/*.pdf` | 6 份中文报价单 PDF |
| `data/fonts/NotoSansSC-Subset.ttf + OFL.txt` | 内嵌中文字体子集与 SIL OFL 许可文本 |
| `report/screenshots/*.png` | 6 张真实 Chromium 渲染截图 |
| `docs/quotes.md` | 6 组报价的逐组说明与分期明细 |
| `tools/verify.py` | AC 断言器（42 条，非零退出可接 CI） |
| `tools/mutate.py` | 变异测试（7 处） |
| `tools/pii_scan.py` | PII 扫描（手机 / 邮箱 / 身份证 / 银行卡） |
| `report/` | 本次双平台实跑日志（打包时快照，不参与校验和） |

## 口径说明

- 价格只来自规则表 v1：基准月价按（档位, 空间类型）取值，金额一律整数分。
- 租期系数：6 个月 1.00 / 12 个月 0.95 / 24 个月 0.90；付款系数：月付 1.00 / 季付 0.98 / 年付 0.95。
- 报价折扣固定 0.95，请求里若给出别的折扣一律 422。
- 总额 = 月单价 × 租期月数 × 租期系数 × 付款系数 × 0.95，四舍五入到分（ROUND_HALF_UP）；不能用 Python 内置 round()（银行家舍入），Q1 原始值恰好 .5，两者差 1 分。
- 分期数 = ceil(月数 / 每期月数) 且至少 1 期：月付每期 1 个月、季付 3 个月、年付 12 个月。
- 每期金额 = 总额 // 分期数，尾差全部计入最后一期，保证各期之和严格等于总额。
- 请求里出现 unit_price / monthly_price_cents / total_cents / price 等自定义单价字段一律 422，不静默忽略。
- 房间状态三态：available 可选；reserved / leased 均不可选，强行提交 422。
- 房间的空间类型必须与请求的 space_type 一致，否则 422。
- 报价记录、preview 返回与 PDF 文本三处都写规则表版本号 v1。
- PDF 为中文报价单：reportlab 排版 + 内嵌 Noto Sans SC 子集（OFL 许可），页面结构由 JS 调接口回填，后端是唯一算价来源。
- 页面金额用两条路径验：服务端渲染按 id 读值（零依赖，买家可直接复跑）与真实 Chromium 点选后读 DOM（需 playwright）。两条路径读数必须与接口、期望三方相等。

## 第三方资源与许可

| 资源 | 版本/来源 | 许可 |
| --- | --- | --- |
| Noto Sans SC（思源黑体） | Google / Adobe，取自 github.com/google/fonts（OFL 目录），本包内为 wght=400 静态实例再子集化，仅保留本单用到的 292 个码位（约 54KB） | SIL Open Font License 1.1（允许再分发，见 data/fonts/OFL.txt） |
| reportlab | 5.1.1（两侧实测同版本） | BSD |
| pypdf | Windows 6.19.0 / Ubuntu 7.1.1（跨 10 个主版本，提取结论一致） | BSD-3-Clause |
| playwright | 1.5x（Chromium 159.0.8154.6） | Apache-2.0 |

第三方资源仅用于生成交付物，不改变上述任何判定口径；其许可见包内 `data/fonts/OFL.txt`（字体）等随附文件。

## 复跑的两种模式

- `python tools/verify.py` —— 默认模式：浏览器相关断言在缺 playwright 时记 SKIP，SUMMARY 会单独报 `SKIP n（未真跑，不计入通过）`，不会混进 PASS。
- `python tools/verify.py --require-browser` —— 严格模式：缺 playwright 时浏览器断言直接判 FAIL。交付方自验用这个（本包双平台日志即是此模式的 42/42 PASS、0 SKIP）。
- `CLAWHUNT_SKIP_BROWSER=1` —— 变异测试内部使用：连跑 7 轮 verify 时跳过浏览器以省时间；被变异影响的规则仍由零依赖断言抓到。
