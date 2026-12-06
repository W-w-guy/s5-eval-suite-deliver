# 跨平台实跑记录（同一份 zip，Windows 与 Ubuntu 各跑一遍）

## 传输方式

交付包先在 Windows 侧打成 `quote2809.zip`，经本机 HTTP 服务（192.168.112.1:8899）
下载到 Ubuntu 虚拟机（192.168.112.128）。两侧 zip 的 sha256 完全一致：

```
c14f7e8b54ec2b6dc463505e34a5fafe615b763e4fecc74777827a24424a43d8  quote2809.zip
```

## 结果对照（两侧都是对**同一份最终交付件**跑的）

| 检查项 | Windows 11 / Py3.11.7 | Ubuntu 24.04.5 / Py3.12.3 |
| --- | --- | --- |
| reportlab | 5.1.1 | 5.1.1 |
| pypdf | 6.19.0 | 7.1.1 |
| Chromium | chromium-1255 | chromium-1255 |
| SHA256SUMS 逐条复核 | 55/55 OK | **55/55 OK** |
| 其中 6 份 PDF | 6/6 OK | **6/6 OK** |
| 其中字体（ttf + OFL） | 2/2 OK | 2/2 OK |
| `verify.py --require-browser` | **47/47 PASS，0 SKIP** | **47/47 PASS，0 SKIP** |
| 浏览器相关断言（V11~V16） | 6 条全 PASS | 6 条全 PASS |
| `pytest tests` | 7 passed | 7 passed |
| ACCEPTANCE 四元组命中 | AC1 16 / AC2 8 / AC3 5 / AC4 3，MISS 0 | 同上，MISS 0 |
| 6 份 PDF 关键字段（编号/有效期/总额/v1） | 6/6 全 True | 6/6 全 True |
| Q1 PDF 的 md5 | `c39c8c813e1fe8891ccb8f5e64a32e79` | **同一值** |
| 字体 ttf 的 md5 | `f1da0bc481ec083110313d5931bb840d` | **同一值** |
| 重跑 gen 后校验和 | 55/55 OK | 55/55 OK |
| 真实浏览器截图 | 6 张 | 6 张 |
| PII 扫描 | 46/0 | 46/0 |

## ★ 这一版补上了第一版的两处缺口

### 缺口一：PDF 没有中文 → 已补

第一版用 Helvetica 手写 PDF，**没有中文字形**，报价单上只能写
`BASIC / OPEN_DESK / MONTHLY`，客户拿到看不懂。这是没做到，不是取舍。

现在：reportlab 排版 + **内嵌 Noto Sans SC 子集**（google/fonts 的
`NotoSansSC[wght].ttf` 取 wght=400 静态实例，再按本单实际字符集子集化，
只剩 292 个码位、54KB）。`Canvas(..., invariant=1)` 把 CreationDate 与文件 ID
固定成常量，所以产出仍是**字节可复现**的：

- 两侧 Q1 PDF 的 md5 都是 `c39c8c813e1fe8891ccb8f5e64a32e79`；
- 6 份 PDF 都进 `SHA256SUMS.txt`，Ubuntu 侧 `sha256sum -c` 6/6 OK；
- 各自重跑 `tools/gen.py` 后 md5 不变。

Ubuntu 侧 pypdf 直读 Q1 的真实输出：

```
报价单 / QUOTATION  QT-2026-0001
报价编号：QT-2026-0001
规则表版本：v1
有效期：15 天
房间编号：R-HZ-A-0101
会籍档位：基础    空间类型：开放工位
租期：12 个月    付款方式：月付
基准月价：120150 分
计价系数：租期 0.95 × 付款 1.00 × 折扣 0.95
报价总额：1301225 分（13012.25 元）
分期明细（共 12 期，尾差计入最后一期）：
    第 01 期     108435 分
```

另加一条「字体字形覆盖」断言（V24）：把 6 组报价会写进 PDF 的每个字符逐个数，
断言全部在字体子集内。缺字形不会报错，只会**静默变成空白**，所以必须显式测。

字体许可：SIL Open Font License 1.1（允许再分发），随包附 `data/fonts/OFL.txt`。

### 缺口二：Playwright 没跑 → 已补

第一版是「服务端渲染 HTML → 正则读 `#total-cents`」。那个值本来就是 Python 算好塞进去的，
**等于自己验自己**：前端 JS 若算错、或选择变了没触发重算，一条都抓不到。

现在的实现：

1. `pkg/webapp.py` —— 页面含真实 JS：条件变化 → `fetch POST /api/sales/quotes/preview`
   → 把返回的 `total_cents` 写进 `#total-cents`。**HTML 里不预置金额**，JS 不做任何计算。
2. `pkg/browser.py` —— Playwright 打开页面，真的 `check()` 单选、真的 `select_option()` 选房间，
   `wait_for_function` 等 JS 回填后才读 DOM，并截图。
3. V11~V16、V36 六条断言走这条路径，验证：
   - 6 组 DOM 金额等于期望值；
   - 进页面时 `#total-cents` 为空（不会显示上一组残留旧值）——这一条能抓出「没触发重算」；
   - DOM 分期明细也等于期望（不只总额）；
   - 6 张截图落盘（`docs/screenshots/`，非空白）；
   - 两条页面路径读数完全一致；
   - 下拉里不出现已租 / 已预留房间（DOM 层证据）。

`--require-browser` 模式下缺 playwright 会**判 FAIL**（不是 SKIP）。本包双平台日志
都是这个模式下的 42/42 PASS、0 SKIP。

## 为什么保留两条路径而不是只留浏览器

浏览器路径要额外装 playwright + Chromium（约 200MB）。只留它会让买家先配环境才能复跑，
可复核性反而下降。所以：

- **默认路径**（服务端渲染 + 零依赖断言）—— `pip install reportlab pypdf` 后即可完整复跑；
- **浏览器路径**（Playwright）—— 装了就跑；缺了记 SKIP，SUMMARY 单独报
  `SKIP n（未真跑，不计入通过）`，不混进 PASS；
- V16 再断言两条路径读数一致。

## 过程中修掉的一个假绿（值得单独记）

`tools/mutate.py` 原来只设 `CLAWHUNT_SKIP_BROWSER=1`，而自验时环境里带着
`CLAWHUNT_REQUIRE_BROWSER=1`。两者同时为真时浏览器断言**恒判 FAIL**，
于是每个变异都「被抓到」——变异测试变成假绿（实测报 `MUTATION FAIL（6/7）` 才发现）。
修法：`mutate._run` 里显式 `env.pop("CLAWHUNT_REQUIRE_BROWSER")`。修完 7/7 真实全抓。

## 两个平台的原始日志

- `report/verify_win.log` —— Windows 侧 `verify.py --require-browser` 完整输出（42/42 PASS）
- `report/verify_ubuntu.log` —— Ubuntu 侧同一命令完整输出（42/42 PASS），原样传回，sha256 `21094f8a5b41591d204bef39cfb79d61b6e5afd613ffd635d5ad4393438b3f55`（6516 字节），与虚拟机内 `/tmp/v2809_ub.log` 逐字节一致
- `report/mutate_win.log` —— Windows 侧变异测试（7/7 全抓）

## 本轮（2026-12-06）复核读数

| 检查项 | Windows | Ubuntu |
| --- | --- | --- |
| `verify.py --require-browser` | **47/47 PASS，0 SKIP** | **47/47 PASS，0 SKIP** |
| `sha256sum -c SHA256SUMS.txt` | 54 条，0 条不一致 | **54 条，0 条不一致** |
| 重跑 `tools/gen.py` 后 | 逐字节不变（差异 0 个文件） | 逐字节不变（`GEN_IDEM_OK`） |
| `tools/mutate.py`（改引擎） | 7/7 被抓到 | **7/7 被抓到** |
| `tools/inject.py`（改交付物） | 9/9 被抓到 | **9/9 被抓到** |
| 6 份报价单 PDF | sha256 6 个值 | **与 Windows 逐字节相同（6/6）** |
| Q1 PDF / 字体 ttf 的 md5 | `c39c8c813e1fe8891ccb8f5e64a32e79` / `f1da0bc481ec083110313d5931bb840d` | 同值 |
| 真实浏览器截图 | 6 张 | 6 张（字节不同，属渲染差异，故不进校验和） |

> 本版由 GitHub 全新 clone 到 Ubuntu（`git clone --sparse` + `git sparse-checkout set 2809_quote_rule`）后现场跑的，不是从 Windows 拷贝过去的目录。

> `report/` 是打包时的快照，按约定不参与 `SHA256SUMS.txt` 校验。

## 本版新增：交付物注入测试（tools/inject.py 9/9）

变异测试改的是引擎，抓不到「文件缺了」；所以另做一份交付物注入：删 README / README 截成 10 字节 /
删 ACCEPTANCE / 删 DATA_PROVENANCE / 删用例文件 / 删一份期望 JSON / 把期望值 +1 分 / 删一份 PDF /
删运行报告 —— 每类都必须让 verify 变红。两侧都是 9/9，且跑完比对交付树 sha256 前后一致（无残留）。

★ 这里踩到并修掉一个「注入测试自己失效」的坑：inject.py 第一版沿用了 mutate.py 的做法，
每次注入前先跑 `tools/gen.py` 把产物重新生成一遍。而注入的目标恰恰是 gen 的产物（期望 JSON、PDF、docs），
于是 I06/I07/I08 三类（删一份 JSON、改坏 total_cents、删一份 PDF）**全部 MISSED** ——
看起来像「断言太弱」，实际是注入被自己的 gen 覆盖掉了。修法：inject 里不跑 gen（mutate 仍要跑）。
判据：MISSED 先问「我的注入有没有被别的步骤撤销」。
