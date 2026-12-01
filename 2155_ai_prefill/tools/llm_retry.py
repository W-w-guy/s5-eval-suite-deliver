# -*- coding: utf-8 -*-
"""对首轮不合格的输出做一次修复重试，并把结果录制下来。

范围说明：本单（AI 预填）只要求「不合法时重试 1 次，仍失败返回降级结果」，
不涉及多模型切换——那是网关侧工单的职责，这里不越界。

修复消息的构成按最小必要原则：原始输入 + 首轮输出 + 校验错误 + 一句固定指令。
把全量约束再贴一遍会稀释指令，实测效果更差。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from pkg import schema_check  # noqa: E402

EVAL_SET = os.path.join(HERE, "data", "eval_set_60.jsonl")
RAW = os.path.join(HERE, "data", "llm_raw_outputs.jsonl")
PROMPT = os.path.join(HERE, "prompts", "prefill_v2.md")
OUT = os.path.join(HERE, "data", "llm_retry_outputs.jsonl")
ENDPOINT = "https://api.deepseek.com/chat/completions"
REPAIR_INSTRUCTION = "只输出修正后的 JSON，不要任何解释。"


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def repair_call(rec, raw_text, errs, model, key):
    with open(PROMPT, encoding="utf-8") as f:
        system = f.read()
    user = (
        "【发布企业行业标签】%s\n【会员输入】%s\n\n"
        "【你上一次的输出】\n%s\n\n"
        "【校验错误】\n%s\n\n%s"
    ) % (",".join(rec.get("industry_tags") or []) or "（未填）",
         rec["sentence"], raw_text, "\n".join("- " + e for e in errs), REPAIR_INSTRUCTION)
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    req = urllib.request.Request(
        ENDPOINT, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    t0 = time.time()
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
            return {"id": rec["id"], "ok": True,
                    "raw_text": d["choices"][0]["message"]["content"],
                    "model": d.get("model") or model,
                    "latency_ms": int((time.time() - t0) * 1000),
                    "attempt": attempt + 1}
        except Exception as e:
            last = repr(e)[:300]
            time.sleep(2 * (attempt + 1))
    return {"id": rec["id"], "ok": False, "error": last,
            "latency_ms": int((time.time() - t0) * 1000)}


def main(argv=None):
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        print("缺少 DEEPSEEK_API_KEY")
        return 2
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    schema = schema_check.load_schema()
    recs = {r["id"]: r for r in load_jsonl(EVAL_SET)}
    raw = {r["id"]: r for r in load_jsonl(RAW)}

    todo = []
    for sid, r in raw.items():
        try:
            obj = json.loads(r["raw_text"])
        except Exception:
            todo.append((sid, r["raw_text"], ["输出不是合法 JSON"]))
            continue
        ok, errs, _ = schema_check.validate(obj, schema)
        if not ok:
            todo.append((sid, r["raw_text"], errs))

    print("首轮不合格 %d 条：%s" % (len(todo), [t[0] for t in todo]))
    if not todo:
        open(OUT, "w", encoding="utf-8", newline="\n").close()
        print("无需修复，已写入空文件")
        return 0

    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(repair_call, recs[sid], txt, errs, model, key)
                for sid, txt, errs in todo]
        for f in futs:
            results.append(f.result())
    results.sort(key=lambda x: x["id"])

    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    fixed = 0
    for r in results:
        try:
            obj = json.loads(r["raw_text"])
            ok = schema_check.validate(obj, schema)[0]
        except Exception:
            ok = False
        fixed += 1 if ok else 0
        print("  %s 修复后%s" % (r["id"], "合格" if ok else "仍不合格（将走降级）"))
    print("WROTE %s  修复成功 %d/%d" % (OUT, fixed, len(results)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
