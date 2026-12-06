# -*- coding: utf-8 -*-
"""把各条 AC 的【实测值】直接打印出来，供交付正文逐字引用。

为什么单独一个脚本：验收证据里的「实际输出原文」如果由我手写，就与真实运行脱钩
（板上 A10 判据就是抓这个）。这里让程序把测量值算出来打印，正文照抄这些行，
于是「正文里的数字」和「日志里的数字」必然一致 —— 不是靠自觉。

只读，不改任何被测文件。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

from gateway import repair as R                    # noqa: E402
from gateway.types import GwError                  # noqa: E402
from tests.conftest import ScriptedProvider, BASE_MSGS  # noqa: E402
import eval_repair as EV                           # noqa: E402

BAD = json.dumps({"type": "supply"}, ensure_ascii=False)
SAMPLES = os.path.join(HERE, "data", "bad_samples_30.jsonl")
REPORT = os.path.join(HERE, "docs", "repair_report.md")


def good():
    with open(SAMPLES, encoding="utf-8") as f:
        s = [json.loads(l) for l in f if l.strip()]
    for x in s:
        if x["bucket"] == "A":
            return x["fixed_output"]
    raise SystemExit("样例里找不到 A 桶")


def msgs():
    return [dict(m) for m in BASE_MSGS]


# ---------------- AC1 ----------------
prov = ScriptedProvider({"m-primary": [BAD, good()]}, usage_per_call=(100, 20))
out = R.RepairPipeline(prov, primary_model="m-primary").run(msgs())
print("[AC1] 首次缺字段->修复合格: len(prov.calls)=%d models=%s repaired_at_step=%s validate_ok=%s"
      % (len(prov.calls), prov.models_called(), out["log"].repaired_at_step,
         out["log"].status == "valid"))

prov2 = ScriptedProvider({"m-primary": [good()]}, usage_per_call=(100, 20))
out2 = R.RepairPipeline(prov2, primary_model="m-primary").run(msgs())
print("[AC1] 首次即合格（反向对照）: len(prov.calls)=%d repaired_at_step=%s"
      % (len(prov2.calls), out2["log"].repaired_at_step))

repair_msgs = [m for (model, ms) in prov.calls[1:2] for m in ms]
last = repair_msgs[-1]["content"] if repair_msgs else ""
n_err = len(re.findall(r"缺少必填字段|不在允许取值|长度", last))
print("[AC1] 修复消息: 含不合格输出原文=%s 含固定指令=%s 出现错误条数=%d"
      % (BAD in last, "只输出修正后的 JSON，不要任何解释" in last, min(n_err, 5)))

# ---------------- AC2 ----------------
prov3 = ScriptedProvider({"m-primary": [BAD], "m-backup": [BAD]}, usage_per_call=(100, 20))
try:
    R.RepairPipeline(prov3, primary_model="m-primary", fallback_model="m-backup").run(msgs())
    print("[AC2] 未抛异常（异常！）")
except GwError as e:
    body = e.to_response()
    print("[AC2] 两步全失败: http_status=%d code=%s status=%s errors_is_list=%s errors_len=%d"
          % (e.http_status, body["code"], body["status"],
             isinstance(body["errors"], list), len(body["errors"])))
    print("[AC2] 首条错误原文=%r" % (body["errors"][0] if body["errors"] else None))
    print("[AC2] 日志: attempts=%s len(errors)=%d result_in_detail=%s"
          % (e.detail["attempts"], len(e.detail["log"]["errors"]), "result" in e.detail))

# ---------------- AC3 ----------------
p_a = ScriptedProvider({"m-primary": [BAD, good()]}, usage_per_call=(100, 20))
o_a = R.RepairPipeline(p_a, primary_model="m-primary").run(msgs())
u_a = o_a["log"].usage
print("[AC3] 2 次调用: prompt=%d completion=%d total=%d"
      % (u_a.prompt_tokens, u_a.completion_tokens, u_a.total_tokens))

p_b = ScriptedProvider({"m-primary": [BAD], "m-backup": [BAD]}, usage_per_call=(100, 20))
try:
    R.RepairPipeline(p_b, primary_model="m-primary", fallback_model="m-backup").run(msgs())
except GwError as e:
    u_b = e.detail["usage"]
    print("[AC3] 3 次全失败（失败路径也计入）: prompt=%d completion=%d total=%d"
          % (u_b["prompt_tokens"], u_b["completion_tokens"], u_b["total_tokens"]))

p_c = ScriptedProvider({"m-primary": [good()]}, usage_per_call=(100, 20))
u_c = R.RepairPipeline(p_c, primary_model="m-primary").run(msgs())["log"].usage
print("[AC3] 首次合格（反向对照）: prompt=%d total=%d" % (u_c.prompt_tokens, u_c.total_tokens))

# ---------------- AC4 ----------------
rows = [EV.run_one(s) for s in (json.loads(l) for l in open(SAMPLES, encoding="utf-8") if l.strip())]
ok = sum(1 for r in rows if r["ok"] and r["repaired_at_step"] == 1)
bucket = {}
for r in rows:
    b = bucket.setdefault(r["bucket"], [0, 0])
    b[1] += 1
    if r["ok"] and r["repaired_at_step"] == 1:
        b[0] += 1
print("[AC4] 一次修复成功: %d / %d = %.1f%%" % (ok, len(rows), ok * 100.0 / len(rows)))
print("[AC4] 分桶: " + " ".join("%s=%d/%d" % (k, v[0], v[1]) for k, v in sorted(bucket.items())))
failed = [r["id"] for r in rows if not r["ok"]]
txt = open(REPORT, encoding="utf-8").read()
sec = txt.split("## 失败样例清单")[1].split("##")[0] if "## 失败样例清单" in txt else ""
print("[AC4] 失败样例 %d 条: %s" % (len(failed), failed))
print("[AC4] 全部列在报告清单里=%s" % all(i in sec for i in failed))
mism = [r["id"] for r in rows if r["expect_fixable"] != (r["ok"] and r["repaired_at_step"] == 1)]
print("[AC4] 期望/实测不一致 %d 条" % len(mism))
m = re.search(r"\*\*一次修复成功\*\* \| \*\*(\d+) / (\d+) = ([\d.]+)%\*\*", txt)
print("[AC4] 报告里印的数字: %s" % (m.group(0) if m else "未找到"))
print("[AC4] 报告 sha256=%s" % hashlib.sha256(open(REPORT, "rb").read()).hexdigest()[:12])
