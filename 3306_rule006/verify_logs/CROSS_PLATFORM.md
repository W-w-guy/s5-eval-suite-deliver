# 跨平台验证（Windows 11 + Ubuntu 24.04）

同一份源码在两侧各跑一遍完整自检（gen → verify → pytest → 变异 → PII → build_docs → pack →
解压到全新目录 → 校验和 → 再跑一遍），两侧全部通过。日志原样附上：
`WINDOWS_20261202.log`、`UBUNTU_20261202.log`。

## 一、两侧读数对照

| 项目 | Windows 11 | Ubuntu 24.04 |
| --- | --- | --- |
| Python | 3.11 | 3.12.3 |
| verify.py 断言 | **18/18 PASS** | **18/18 PASS** |
| pytest | 9 passed | 9 passed |
| 变异测试 | **7/7 被抓到** | **7/7 被抓到** |
| PII 扫描 | scanned=28 hits=0 | scanned=28 hits=0 |
| 解压后校验和 | 30 条，不一致 0 | 30 条，不一致 0 |
| 全新目录重跑 gen 后再校验 | 30 条，不一致 0 | 30 条，不一致 0 |

## 二、五份产物跨平台逐字节相同

这是本包最强的跨平台证据 —— 不只是「两侧都通过」，而是两侧**生成出来的文件内容完全一样**：

| 产物 | sha256（两侧相同） |
| --- | --- |
| ACCEPTANCE.md | `21b66449...d8ca86` |
| docs/pool_params.xlsx | `d64053ae...46ab33` |
| docs/pool_expected.csv | `edf127a0...d453e4` |
| docs/pool_rules.md | `ffdcb4b9...059168` |
| docs/coverage.csv | `d3846fcd...351ffe5` |

其中 xlsx 也能逐字节对上，是因为打包时固定了 `date_time`、`create_system` 与 `STORED` 方式；
否则 openpyxl 写出的 zip 容器会带本地时间戳，同机连跑两次字节都不同。

## 三、在干净环境复现

```
unzip <包名>.zip -d fresh && cd fresh
python tools/gen.py        # 重新生成 data/ 与 docs/
python tools/verify.py     # 18 条断言，非零退出可接 CI
python -m pytest tests -q  # 9 个用例
python tools/mutate.py     # 7 处变异，必须 7/7 被抓到
python tools/make_zip.py   # 重新打包 + 生成 SHA256SUMS
```

零第三方依赖：全部用 Python 标准库（xlsx 是自己写的最小写入器，不依赖 openpyxl）。

## 四、说明一处与包内数字的口径差异

在 Ubuntu 上重打包时 `FILES` 显示 32 而 Windows 显示 31，原因是验证机目录里多了一个
`s.zip`（就是我传过去的那份压缩包本身）。校验和覆盖的始终是 30 条业务文件，
两侧都是 30 条 0 差异 —— 所以这个数字差异只是本地杂物，不影响交付件。
