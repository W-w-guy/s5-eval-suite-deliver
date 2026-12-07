# 跨平台实跑记录（同一份 zip，Windows 与 Ubuntu 各跑一遍）

> 本文件是**打包时的快照**，按约定不参与 `SHA256SUMS.txt` 校验（日志每次跑都会变）。
> zip 自身的字节数与 sha256 只写在交付说明里，**包内文档一律不自指**——否则重新打包一次就自相矛盾。

## 传输方式

源码推到 GitHub，Ubuntu 侧 `git clone` 全新拉取后解压 `dist/quote2809.zip` 到空目录再跑，
不是从 Windows 拷目录过去。六个 PDF 的 sha256 两侧逐字节相同（见下），可作为「同一份产物」的凭据。

## 结果对照（两侧都是**同一份最终交付件**）

| 检查项 | Windows 11 / Py3.11.7 | Ubuntu 24.04.5 / Py3.12.3 |
| --- | --- | --- |
| `verify.py --require-browser` | **49/49 PASS，0 SKIP** | **49/49 PASS，0 SKIP** |
| `pytest tests` | 7 passed | 7 passed |
| `sha256sum -c SHA256SUMS.txt` | 55 条 | **55 条 OK，0 条不一致** |
| 重跑 `tools/gen.py` 后校验和 | 55 条仍 OK | **55 条仍 OK（生成幂等）** |
| `tools/mutate.py`（改引擎） | **8/8 被抓到** | **8/8 被抓到** |
| `tools/inject.py`（改交付物） | **10/10 被抓到，0 失效** | **10/10 被抓到，0 失效** |
| 注入后交付树是否被改动 | 否 | **否** |
| 6 份报价单 PDF 的 sha256 | 6 个值 | **与 Windows 逐字节相同（6/6）** |
| 真实浏览器截图 | 6 张 | 6 张（渲染差异，故不进校验和） |
| PII 扫描 | 47 文件 / 0 命中 | 47 文件 / 0 命中 |

Q1~Q6 的 sha256 前 16 位（两侧完全相同）：

```
79a7bf8ffeb85ce3  q1_QT-2026-0001.pdf
d405fdac4cc64f50  q2_QT-2026-0002.pdf
8bb1d818f382ff2f  q3_QT-2026-0003.pdf
93ab54f3b9fbdab9  q4_QT-2026-0004.pdf
a6bccd6dc180df19  q5_QT-2026-0005.pdf
4344c717845f5a7d  q6_QT-2026-0006.pdf
```

## 本轮（返工 r1）只改了一处：页脚有效期与正文同源

**客户退回原文**：6 份 PDF 每份都同时出现两句有效期——正文「有效期：15 天」与页脚
「本报价单 30 天内有效」（写死）。一份报价单两种有效期，没法当模板用。

**根因**：正文取自 `ENFORCE_VALID_DAYS`（15），页脚是字面量 `30`。两处不同源。

**改法**：`pkg/engine.py` 新增 `FOOTER_VALID_DAYS = ENFORCE_VALID_DAYS`，
页脚改成 `"本报价单 %d 天内有效" % E.FOOTER_VALID_DAYS`。现在改天数只需动一处。

**为什么不是简单把 30 换成 15**：那样下次需求变 30 天时，这两处会再次脱钩。
两个数必须来自同一个常量，才不会复发。

### 配套加了两条断言（专抓这一类「同一单据里两个值不一致」）

- **V19b** —— 现场生成的 6 份 PDF，全文所有「N 天」形态的取值必须只有一种、且等于 15：
  `{'Q1': [15, 15], 'Q2': [15, 15], ... 'Q6': [15, 15]}`（每份至少两处：正文 + 页脚）
- **V41b** —— 对 `data/quotes/` 下**落盘的** 6 份样例再验一遍。
  为什么要单独看落盘文件：那才是客户直接拿走的文件，它可能被别的流程改坏。
  只断言内存里现造的那 6 份，等于只验了「我现在生成得对」，没验「交付给你的那份对」。

### 再配两条变异/注入，证明这两条断言真的咬得住

| 编号 | 做什么 | 结果 |
| --- | --- | --- |
| 变异 M8 | `FOOTER_VALID_DAYS = ENFORCE_VALID_DAYS` → `= 30`（**正是本次退回的缺陷形态**） | 抓到，`SUMMARY 40/42` |
| 注入 I10 | 把落盘那份 Q1 PDF 的页脚重建为「30 天内有效」 | 抓到，`[FAIL] V41b … 异常 ['q1_QT-2026-0001.pdf']` |

★ M8 与 I10 的区别：M8 改引擎（验证「规则坏了会被抓吗」），I10 改交付物本身
（验证「文件被改坏了会被抓吗」）。两者不可互相替代——M8 改了引擎后 gen 会重出 PDF，
若只做 M8，就永远测不到「已落盘的样例被单独改坏」这种情况。

## 两条路径的保留理由（沿用上一版结论）

- **默认路径**（服务端渲染 + 零依赖断言）：装 `reportlab pypdf` 即可完整复跑；
- **浏览器路径**（Playwright）：装了就跑，缺了记 SKIP 并在 SUMMARY 单列
  `SKIP n（未真跑，不计入通过）`，不混进 PASS；
- V16 再断言两条路径读数一致。

`--require-browser` 模式下缺 playwright 判 **FAIL** 而不是 SKIP——交付方自验必须真跑。
本包双平台日志都是这个模式：**49/49 PASS，0 SKIP**。

## 媒体/字体说明

报价单为真中文 PDF：reportlab 排版 + 内嵌 Noto Sans SC 子集（292 码位 / 54KB）。
`Canvas(..., invariant=1)` 固定 CreationDate 与文件 ID，所以产出字节可复现——
这正是六份 PDF 能在两侧逐字节相同、能进 `SHA256SUMS.txt` 的原因。
字体许可 SIL OFL 1.1（允许再分发），随包附 `data/fonts/OFL.txt`。
V24 断言字体子集覆盖所有会被写入的字符：缺字形不会报错，只会静默变空白，所以必须显式测。

## 三个「假绿」教训（都在这单真实踩到）

1. **变异与 SKIP 开关互相毒化**：`CLAWHUNT_SKIP_BROWSER=1` 与 `CLAWHUNT_REQUIRE_BROWSER=1`
   同时为真时浏览器断言恒判 FAIL，于是每个变异都「被抓到」。修法：mutate 里显式
   `env.pop("CLAWHUNT_REQUIRE_BROWSER")`。
2. **注入测试被自己的 gen 覆盖**：inject 第一版沿用 mutate 的「先跑 gen」，
   而注入目标恰恰是 gen 的产物，于是 I06/I07/I08 全部 MISSED，看起来像断言太弱。
   修法：inject 不跑 gen（mutate 仍要跑）。判据：MISSED 先问「我的注入被别的步骤撤销了吗」。
3. **注入器的「交付树未被改动」检查会把自己写的日志算进去**：
   把 inject 的日志重定向到 `report/inject_win.log`（在交付树内），运行期间该文件持续增长，
   before/after 哈希必然不同，于是报「注入残留」。修法：日志写到交付树外再拷入。

## 原始日志清单

| 文件 | 内容 |
| --- | --- |
| `report/verify_win.log` | Windows `verify.py --require-browser` 完整输出（49/49 PASS） |
| `report/verify_ubuntu.log` | Ubuntu 同一命令完整输出（49/49 PASS），经 HTTP 原样传回，sha256 与虚拟机内逐字节一致 |
| `report/mutate_win.log` / `report/mutate_ubuntu.log` | 变异测试（各 8/8） |
| `report/inject_win.log` / `report/inject_ubuntu.log` | 交付物注入（各 10/10） |
