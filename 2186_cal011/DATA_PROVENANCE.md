# 数据来源与可复核性声明

本包内所有数据均为**虚构**，不含任何真实企业或个人信息。

## 1. 生成方式（可完整重跑）

| 项 | 值 |
|---|---|
| 生成脚本 | `tools/gen_fixtures.py` |
| 随机种子 | `SEED = 20261206`（写死在脚本里，改种子会得到不同数据） |
| 重跑命令 | `python tools/gen_fixtures.py --force` |
| 规模 | 4000 对 = 100 张需求卡 × 每卡 40 个候选 |
| 产出文件 | `data/eval_set.jsonl`、`data/demand_index.json` |

`gen_fixtures.py` **刻意不 import `matchscore`**：只有两条独立实现算出的排序一致，
AC1 的 Kendall tau = 1 才算真证据。若生成器直接调用被测模块，那就是自证自话。

## 2. 虚构标识的形态

- `demand_pid`：`d-0001` … `d-0100`
- `candidate_pid`：`c-100001` … `c-104000`
- 特征分项：`industry` / `region` / `scale` / `intent` / `history`，取值 0–100 的整数
- 模型名等其它标识：`m-a` / `m-b` 这类中性串

## 3. 刻意构造的同分候选

每 7 张卡里有 1 张（共 14 张），把最后一个候选的特征整份复制成倒数第二个，
使两者得分必然相同。这样 `data/demand_index.json` 里 `n_distinct_scores` 比
`n_candidates` 少 1，用于验证「得分相同时按 candidate_pid 升序」这条规则。
如果数据里没有同分候选，AC3 等于没测。

## 4. PII 扫描结果（可复核）

```
python tools/selftest_pii.py   # 先证明检测器有效
python tools/pii_scan.py       # 再看扫描结论
```

- 检测器自测：`SELFTEST 4/4 命中 | 误报 0` —— 手机号、身份证、邮箱、银行卡四类各有一条违规样例必须被命中
- 实际扫描：`PII SCAN scanned=19 hits=0`（扫描数不含 `SHA256SUMS`、`pii_scan.py`、`selftest_pii.py` 三个刻意跳过的文件，跳过原因在输出里逐条打印）
- 客户名称：包内凡需指代处一律写「商务会员制服务商」，不出现客户名称

## 5. 保密

本单信息仅用于完成本单。包内无外部账号、密钥、内网地址，完全离线可跑，
不依赖任何外部服务或网络。
