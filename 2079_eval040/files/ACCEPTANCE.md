# ACCEPTANCE — 逐条 AC（原文 / 判定方式 / 复核命令 / 实际输出原文）

下面「实际输出原文」全部是工具在交付包内的真实 stdout，未经改写；同一份源码在
Windows 11 与 Ubuntu 两侧各跑一遍，均 SUMMARY 33/33 PASS，日志见 verify_logs/。

【验收证据（四元组）】

AC1 原文：7 个工具在条形图中都可见（截图）
判定方式：三条独立判据 —— ① mock 侧断言恰好 7 个非 low_sample 工具 + 1 个 low_sample 分组，且 low 标记与样本数一致（<20）；② 组件测试（Vitest）渲染看板后逐个 getByTestId(bar-<tool_key>) 取 7 个条形，并断言条形图容器内 7 个中文工具名逐个可见（不是只有图例）；③ 真 Chromium 打开页面后数 [data-testid^="bar-"] 得 8 条（7 正常 + 1 low_sample），条形图截图落盘为 docs/shots/01_board_day.png
复核命令：python tools/verify.py   （看 V01-V03、V27）；cd frontend && npm test -- --reporter=verbose   （看 AC1 三条用例）
实际输出原文：
[PASS] V01 mock 覆盖 7 个正常工具（工单要求至少 7 个） 实测 7 个
[PASS] V02 mock 覆盖 1 个 low_sample 分组 contract_clause（样本 11）
[PASS] V03 low_sample 标记与样本数一致（<20 才算 low） 正常最小 391 ／ low 最大 11
[PASS] V27 条形图中可见的工具条数 ≥7 实测 8 条
✓ src/__tests__/board.test.tsx > AC1 七个工具都在条形图中可见 > 恰好 7 个非 low_sample 工具，且每个都有独立条形 455ms
✓ src/__tests__/board.test.tsx > AC1 七个工具都在条形图中可见 > 条形图内的工具名逐个可见（不是只有图例）
✓ src/__tests__/board.test.tsx > AC1 七个工具都在条形图中可见 > mock 数据里确实有 7 个正常工具 + 1 个 low_sample 分组
截图：docs/shots/01_board_day.png（Windows 87,780 字节 / Ubuntu 130,312 字节，中文字体渲染不同，内容一致）

AC2 原文：low_sample 分组灰显并显示提示文案（截图与组件测试）
判定方式：灰显与文案两件事分别断言，都不断言「像不像」，只断言信号是否存在且互不混同 —— ① 组件测试取 low_sample 条形的 opacity 必须恰为 0.45，正常分组必须恰为 1（两条都写死常量，不是「小于」）；② 该分组内必须出现「样本不足 20，不作结论」，且与 charts.tsx 的 LOW_SAMPLE_TEXT 常量逐字比对、该常量本身必须等于工单原句；③ 看板顶部另有一处汇总提示，同样含该文案；④ 真 Chromium 在 DOM 里数到 1 处 low-sample-hint 节点，并断言四张截图都非空白、内容互不相同
复核命令：python tools/verify.py   （看 V02-V03、V28、V31-V32）；cd frontend && npm test -- --reporter=verbose   （看 AC2 四条用例）
实际输出原文：
[PASS] V02 mock 覆盖 1 个 low_sample 分组 contract_clause（样本 11）
[PASS] V03 low_sample 标记与样本数一致（<20 才算 low） 正常最小 391 ／ low 最大 11
[PASS] V28 low_sample 分组显示提示文案（DOM 里读到 1 处） 实测 1 处
[PASS] V31 四张截图都非空白（>8KB，且来自本次运行） 字节数 {'01_board_day.png': 87780, '02_board_week.png': 86895, '03_drilldown.png': 205608, '04_network_panel.png': 35046}
[PASS] V32 四张截图内容不同（不是同一张复制三次） [35046, 86895, 87780, 205608]
✓ src/__tests__/board.test.tsx > AC2 low_sample 灰显并显示提示文案 > low_sample 分组的条形带提示文案
✓ src/__tests__/board.test.tsx > AC2 low_sample 灰显并显示提示文案 > low_sample 条形透明度低于正常分组
✓ src/__tests__/board.test.tsx > AC2 low_sample 灰显并显示提示文案 > 看板顶部汇总一句 low_sample 提示
✓ src/__tests__/board.test.tsx > AC2 low_sample 灰显并显示提示文案 > 提示文案常量与工单原文一致
截图：docs/shots/01_board_day.png（灰显分组与提示文案同框，Windows 87,780 B）、docs/shots/02_board_week.png（86,895 B）

AC3 原文：下钻列表中不出现草稿正文字段（组件测试断言）
判定方式：按「该出现什么」与「不该出现什么」两侧夹住 —— ① 组件测试断言可见列恰为 ['draft_id','scenario','reject_reason','rejected_at'] 四个，且渲染后每行只渲染 4 个 td（列数等于可见列）；② 正文字段判定读表头的 data-colkey 与 td 数量，不做整页 innerHTML 子串匹配（那会命中 <body> 标签本身，是假阳性写法）；③ 接口侧断言响应字段集合与正文字段名（body/content/text/draft_body/draft_content）无交集，且响应正文写明「不返回草稿正文、查看正文需跳转并按权限校验」；④ 另有一条用例断言页面确实给出了该说明，避免「不显示正文」变成「连说明也没有」
复核命令：python tools/verify.py   （看 V08-V10、V29-V30）；cd frontend && npm test -- --reporter=verbose   （看 AC3 五条用例）
实际输出原文：
[PASS] V08 下钻接口返回的字段里没有正文（只有 draft_id/场景/原因/时间） 字段 ['draft_id', 'reject_reason', 'rejected_at', 'scenario', 'tool_key']
[PASS] V09 下钻字段集合与设计一致 ['draft_id', 'reject_reason', 'rejected_at', 'scenario', 'tool_key']
[PASS] V10 接口响应里写明「不返回正文、查看正文需跳转并按权限校验」 本接口不返回草稿正文；查看正文请跳转复核队列并按权限校验
[PASS] V29 下钻页表格恰好 4 列，无正文字段 ['draft_id', 'scenario', 'reject_reason', 'rejected_at']
[PASS] V30 下钻页列键里没有正文字段
✓ src/__tests__/board.test.tsx > AC3 下钻列表不出现草稿正文 > 可见列恰好 4 个：draft_id / scenario / reject_reason / rejected_at
✓ src/__tests__/board.test.tsx > AC3 下钻列表不出现草稿正文 > 渲染后表格里没有正文字段（按 data-colkey 判，不做整页子串匹配）
✓ src/__tests__/board.test.tsx > AC3 下钻列表不出现草稿正文 > 表格里每一行只渲染 4 个单元格（列数等于可见列）
✓ src/__tests__/board.test.tsx > AC3 下钻列表不出现草稿正文 > mock 的被拒接口本身就不返回正文字段
✓ src/__tests__/board.test.tsx > AC3 下钻列表不出现草稿正文 > 页面上给出「查看正文需跳转并按权限校验」的说明
下钻页截图：docs/shots/03_drilldown.png（Windows 205,608 字节 / Ubuntu 338,448 字节，内容一致）

AC4 原文：页面加载时没有任何外部域名的网络请求（网络面板截图）
判定方式：不拿源码扫描代替网络记录（源码没外链不等于运行时没请求，依赖库可能在运行时注入） —— ① 真 Chromium 监听 page.on('request')，逐条记下 URL，把每个请求的域名写进 docs/network.json，断言主机集合只含 {127.0.0.1, localhost}、external_hosts 为空数组；② 把这份真实记录原样渲染成 Network 面板再截图，存为 docs/shots/04_network_panel.png（表格每一行都来自实际请求，不是手绘示意图）；③ 另两条独立判据兜住「运行时没请求但静态引入了 CDN」：dist/index.html 里不含 http(s) 外链、dependencies 里没有 echarts/chart.js/recharts/highcharts；④ 组件测试另有三条扫描源码与 package.json 的用例
复核命令：python tools/verify.py   （看 V13、V20、V26、V33）；cd frontend && npm test -- --reporter=verbose   （看 AC4 三条用例）；cat docs/network.json
实际输出原文：
[PASS] V13 未引入图表库依赖（图表为内联 SVG 自绘，天然不依赖 CDN）
[PASS] V20 dist/index.html 里没有外部链接（不引用 CDN）
[PASS] V26 页面加载时**没有任何外部域名请求**（AC4 核心） 主机 ['127.0.0.1']；请求 6 个
[PASS] V33 AC4 网络面板截图存在（由真实请求清单渲染，非示意图） 04_network_panel.png 35046 字节
✓ src/__tests__/no-external.test.ts > AC4 不引用任何外部域名 > 源码里不存在外部 http(s) 链接
✓ src/__tests__/no-external.test.ts > AC4 不引用任何外部域名 > 源码里不出现 cdn / unpkg / jsdelivr 等关键字
✓ src/__tests__/no-external.test.ts > AC4 不引用任何外部域名 > package.json 的 dependencies 不含图表库的 CDN 版本（图表为自绘 SVG）
docs/network.json：request_count=6、hosts=["127.0.0.1"]、external_hosts=[]
网络面板截图：docs/shots/04_network_panel.png（Windows 35,046 字节；Ubuntu 49,862 字节。该图字节数在同一平台每次跑也会差几十字节，因本地服务用临时端口、端口号出现在请求 URL 里）

【整体读数】

汇总：SUMMARY 33/33 PASS（Windows 11）
汇总：SUMMARY 33/33 PASS（Ubuntu）
汇总：Vitest 17 passed（2 个测试文件）
汇总：断言编号恰为 V01..V33 连续无缺（33 个不同编号，无漏跑、无重号）
汇总：分项 数据结构与接口 V01-V10 = 10 / 前端源码 V11-V15 = 5 / 环境与构建 V16-V22 = 7 / 浏览器 V23-V30 = 8 / 截图 V31-V33 = 3，合计 10+5+7+8+3 = 33，与全量相等
