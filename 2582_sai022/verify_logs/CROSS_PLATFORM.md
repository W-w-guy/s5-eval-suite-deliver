# 跨平台验证（Windows 11 + Ubuntu 24.04）

同一份源码在两侧各跑一遍三套自检，两侧全部通过。日志原样附上：
`WINDOWS_20261202.log`、`UBUNTU_20261202.log`。

## 一、两侧读数对照

| 项目 | Windows 11 | Ubuntu 24.04 |
| --- | --- | --- |
| Python | 3.11.9 | 3.12.3 |
| verify_2582.py | **TOTAL 52, PASS 52, FAIL 0** | **TOTAL 52, PASS 52, FAIL 0** |
| 变异测试 | **MUTATION PASS（7/7，MISSED 0，INVALID 0）** | **MUTATION PASS（7/7，MISSED 0，INVALID 0）** |
| PII 检测器自测 | SELFTEST 4/4 命中，误报 0 | SELFTEST 4/4 命中，误报 0 |
| PII 全树扫描 | hits=0 | scanned=36 hits=0 |
| 解压后校验和 | 22 条，不一致 0 | — |
| 跑完全套后再校验 | 22 条，不一致 0 | — |

两侧 scanned 数量不同（33 vs 36）是因为 Ubuntu 侧的验证目录里多了 `s.zip` 与几个
`ub_*.log` 中间日志 —— 那是我传输与执行时留下的临时文件，不属于交付件。
扫描对象始终是同一批业务文件，hits 都是 0。

## 二、跨平台逐字节相同（10 个文件）

这是本包最强的跨平台证据：不只是「两侧都通过」，而是**源码、数据、文档的每一个字节都相同**。

| 文件 | 两侧 sha256 |
| --- | --- |
| verify_2582.py | `0888f250...65a9133` |
| README.md | `7dda2eb3...408532` |
| ACCEPTANCE.md | `5c9539c5...e1d757` |
| DATA_PROVENANCE.md | `26167380...39ab8a024` |
| docs/METRICS.md | `714278c1...399ee5e` |
| docs/SCORING_RULES.md | `de362f1a...272aaf` |
| docs/AB_COMPARISON.md | `8b07cf51...0d1e6bd` |
| cases/lead_enrich.jsonl | `2899f57a...1643fa` |
| cases/lead_assess.jsonl | `9391d10b...edad11` |
| cases/lead_dedup.jsonl | `6d92f935...e7fafbe` |

评测集能逐字节相同，是因为生成器**完全不使用随机数**：企业名、六维信号、查重对都是
手写常量或按序号确定性派生，重跑即字节级复现。

## 三、在干净环境复现

```
unzip <包名>.zip -d fresh && cd fresh
python -m app.modules.sai.eval run --task all --prompt-version v1   # rc=0，全达标
python -m app.modules.sai.eval run --task all --prompt-version v0   # rc=1，四处未达标
python verify_2582.py        # 52 项 AC 断言
python tools/mutate.py       # 7 处变异必须全部被抓到
python tools/pii_scan.py --selftest && python tools/pii_scan.py
```

零第三方依赖：全部用 Python 标准库，`python 3.9+` 即可（本包在 3.11 与 3.12 上实测）。

## 四、Windows 上的一个细节

`verify_2582.py` 与 `tools/mutate.py` 里所有 `subprocess.run` 都传了
`creationflags=CREATE_NO_WINDOW`。不加的话，verify 内部要跑十几次 runner 子进程，
在 Windows 上会一个接一个弹出控制台黑窗，直接干扰正在用电脑的人。
