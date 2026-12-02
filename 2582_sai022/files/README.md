# S5-SAI-022 补全/初判/查重三任务评测集与离线评测

## 一句话
三份虚构评测集（补全 40 / 初判 60 / 查重 50 对）+ 一个可 `python -m` 调的 runner，
输出 md 与 json 两份报告，门槛不达标返回非零退出码，可直接接 CI。
另附 v0/v1 两版规则基线的 A/B 对比 —— 用同一条命令就能看出评测集能否区分两版逻辑。

## 目录
```
app/modules/sai/eval/
  __main__.py           python -m app.modules.sai.eval run --task ... --prompt-version ...
  runner.py             三任务评测 / 报告产出 / 门槛判定 / 退出码
  predictor.py          被测基线：v0（改版前，5 个已知缺陷）与 v1（改版后，按细则实现）
  cases/                lead_enrich.jsonl(40) lead_assess.jsonl(60) lead_dedup.jsonl(50)
  reports/<task>/<日期>-<版本>.{md,json}
tools/gen_cases.py      评测集生成器（确定性，无随机数）
tools/build_ab_doc.py   从报告 JSON 生成改版前后对比（与数字同源）
tools/pii_scan.py       PII 扫描（含 --selftest：先证明检测器有效，再看 hits）
tools/mutate.py         变异测试：7 处逻辑逐一改坏，断言必须变红（7/7）
docs/SCORING_RULES.md        初判六维计分与分档细则（公开，可复核）
docs/AB_COMPARISON.md    v0 vs v1 对照表
docs/METRICS.md         指标定义、口径与门槛说明（工单要求的指标说明文档）
verify_2582.py          4 条 AC 的 52 项可执行断言
```

## 怎么跑
```bash
python -m app.modules.sai.eval run --task all --prompt-version v1        # rc=0，全达标
python -m app.modules.sai.eval run --task all --prompt-version v0        # rc=1，四处未达标
python -m app.modules.sai.eval run --task lead_dedup --prompt-version v1 # 单任务
python verify_2582.py            # 52 项 AC 断言（AC1 9 / AC2 23 / AC3 13 / AC4 7）
```
任务名：`lead_enrich` / `lead_assess` / `lead_dedup` / `all`。

## 实测指标

| 任务 | 指标 | v0（改版前） | v1（改版后） | 门槛 |
|---|---|---|---|---|
| lead_enrich | Schema 通过率 | 1.0000 | 1.0000 | ≥0.98 |
| lead_enrich | 字段级准确率 | 0.9600 | 1.0000 | — |
| lead_enrich | 无来源填写率 | **0.0400** | 0.0000 | ≤0.02 |
| lead_assess | Schema 通过率 | **0.5833** | 1.0000 | ≥0.98 |
| lead_assess | 六维 level MAE | 14.5417 | 0.0000 | — |
| lead_assess | 程序分档一致率 | **0.3333** | 1.0000 | ≥0.75 |
| lead_dedup | relation 准确率 | **0.6000** | 1.0000 | ≥0.80 |

## 三件必须先说清的事
1. **v1 的 1.0000 不是「质量好」的证据。** v1 是按 `docs/SCORING_RULES.md` 实现出来的参照实现，金标也由同一份细则生成，所以它必然满分。它的作用是证明**评测链路自洽**（数据→度量→门槛→退出码能走通）。真正有信息量的是 v0→v1 的差：v0 四处不达标，v1 全达标，说明评测集能区分两版逻辑，而不是「怎么写都过」。
2. **token 用量记 0。** 两版基线都是规则实现、不调用模型。字段保留是为了换模型后能填。同理，金额拦截次数也只在有模型输出时才有意义，这里如实报 0。
3. **v0 的缺陷是真实存在的，不是为凑对比构造的。** E1 只看第一条来源、E2 无来源也猜值、E3 只吃两个信号线性映射（还把分数算到 106 越界）、E4 不看「分公司」后缀、E5 空信用代码不特殊处理。逐条都体现在上表的未达标项里。

## 与相邻工单的衔接
case 字段（case_id / task / input / gold / source / split）与 S5-EVAL、S5-INTEL 系列同构；
runner 的 `--task` 与 `--prompt-version` 就是给统一 runner 留的接轨点，评测集不需要二次转换。

## 门槛可由命令行覆盖（这是 AC3 的验证手段）

```
python -m app.modules.sai.eval run --task all --prompt-version v1 --min-schema-pass 1.01      # rc=1
python -m app.modules.sai.eval run --task all --prompt-version v1 --max-no-source-fill -0.01  # rc=1
python -m app.modules.sai.eval run --task all --prompt-version v1 --min-tier-consistency 1.0001  # rc=1
python -m app.modules.sai.eval run --task all --prompt-version v1 --min-relation-acc 1.0001    # rc=1
```

四条门槛都能单独调到「物理上不可能达到」的值，命令返回非零退出码并打印被违反的那一条。
报告文件名日期默认固定为 `2026-11-20` 以便复现，可用 `--report-date YYYY-MM-DD` 覆盖。

## 自检怎么跑（三条命令）

```
python verify_2582.py       # 52 项 AC 断言；任何一条失败即非零退出
python tools/mutate.py      # 7 处变异必须全部被抓到（MISSED 与 INVALID 都必须为 0）
python tools/pii_scan.py --selftest   # 检测器自测：三类违规样例必须命中，正常文本 0 误报
```

## 已知边界（如实说明）

- **v1 的 1.0000 是同源自洽，不是质量证据**：v1 按 `docs/SCORING_RULES.md` 实现，金标也由同一份细则生成。
  它证明的是「数据→度量→门槛→退出码」这条链路能走通，以及 v0/v1 的差异可被度量。
  真正有意义的是 v0 四处不达标、v1 全达标这个对比。
- **两版基线都是规则实现，未调用任何模型**：所以 token 用量如实记 0，平均延迟是规则计算耗时（毫秒级），
  不代表真实模型延迟。接真实模型后这两个字段才有业务含义。
- **金额拦截命中次数**：本包没有模型输出，故为 0；字段已预留并在报告中展示。
