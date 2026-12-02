# 跨平台验证（Windows 11 + Ubuntu）

同一份源码在两侧各跑一遍 `tools/verify.py`，两侧均 **33/33 PASS**。
日志原样附上：`WINDOWS_20261202.log`、`UBUNTU_20261202.log`。

## 一、两侧读数对照

| 项目 | Windows 11 | Ubuntu |
| --- | --- | --- |
| Python | 3.11 | 3.x |
| Node | v20.18.1 | v18.19.1 |
| npm | 10.8.2 | 9.2.0 |
| Chromium (Playwright) | 1255 | 159.0.8154.6 |
| verify.py 断言 | **33/33 PASS** | **33/33 PASS** |
| Vitest 用例 | 17 passed | 17 passed |
| 页面请求数 / 外部域名 | 6 / 0 | 6 / 0 |

## 二、构建产物逐字节相同（本次最强的跨平台证据）

两侧的 Node 大版本不同（20 vs 18），但 `vite build` 的产物 sha256 完全一致：

```
index-CRPhGopa.js    737320 B  ac2b9ee72d0212a0ae951c8d0dd77b084755d73de5de74d2b4f832562375a676
index-D-pzvuCp.css   206214 B  3166b56665e686cdee3459803b3977bab387d11fd3486201304909974015f2ae
index.html              412 B  b94fb226eb46d16fba8ff92f581393ffccbba118bfa32d927521317f3b1d9470
```

上面三个 sha256 与三个字节数在 Windows 与 Ubuntu 上**逐位相同**。
（vite 的产物文件名本身带内容哈希，两侧都产出 `index-CRPhGopa.js` 与
`index-D-pzvuCp.css`，这一点独立地印证了同一结论。）

## 三、截图不一样，这是预期的（如实说明）

| 截图 | Windows | Ubuntu | 结论 |
| --- | --- | --- | --- |
| 01_board_day.png | 87,780 B | 130,312 B | 不同 |
| 02_board_week.png | 86,895 B | 129,288 B | 不同 |
| 03_drilldown.png | 205,608 B | 338,448 B | 不同 |
| 04_network_panel.png | 35,046 B | 49,862 B | 不同 |

**为什么不一致，以及为什么这不构成缺陷**：PNG 字节取决于字形栅格化结果。同一个中文字符在
Windows 与 Linux 上用的是不同字体（本包未内嵌字体，直接交给系统渲染），笔画像素不同，
压缩后字节自然不同。四张图的内容、尺寸与所证明的事实两侧一致（截图内容由同一次运行的
DOM 读数与请求记录决定，那部分在两侧完全相同）。

补充两点实测细节，避免买家以为是渲染错了：

- 04_network_panel.png **在同一平台上每次跑也会差几十字节**：本地静态服务用的是临时端口，
  端口号出现在请求 URL 里，端口不同则表格文字不同。本机三次实测 35,272 / 34,951 / 35,046 字节。
  这是数据本身在变，不是渲染不稳。
- 01/02/03 三张在 Windows 上重跑是**字节稳定**的（多次都是 87,780 / 86,895 / 205,608），
  所以「同一平台内可复现」成立，跨平台不可比。

所以：**跨平台可比的是构建产物，不是截图。** 见下一节。

**截图与 `docs/network.json`、`frontend/dist/` 都不进 `SHA256SUMS.txt`**：
它们随每次运行/构建变化，纳入校验和会让买家跑完一遍就 mismatch。
校验和只覆盖源码、数据、文档与工具。

## 四、在干净环境复现的步骤

```
unzip <包名>.zip -d fresh && cd fresh
python -m pip install -r requirements.txt   # 仅 playwright（可选，缺则 V23 判 FAIL 而非跳过）
cd frontend && npm ci && cd ..
python tools/verify.py
```

`verify.py` 自己做完整的四步：`npm ci`（若缺 node_modules）→ `npm run build`
→ `npm test -- --reporter=verbose` → 真 Chromium 抓图 + 记录请求 → 再到
全新目录解压重跑一次确认校验和。

## 五、两侧只差环境、不差行为的地方

- Vitest 在 Windows 上首次 collect 明显更慢（71~88 秒 vs Ubuntu 数秒），
  属于杀软实时扫描与文件系统差异，两侧结论相同（17 passed）。
- `verify.py` 里所有 `subprocess.run` 都带 `CREATE_NO_WINDOW`（仅 Windows 生效），
  否则每 spawn 一个子进程就弹一个控制台黑窗，买家在自己电脑上跑时会看到满屏窗口。
