# -*- coding: utf-8 -*-
"""调用真实模型生成预填结果，并把**原始输出**录制成 fixture。

录制的意义：买家与 CI 都没有 API key，若能拿到同一批原始输出，
`tools/eval.py --replay` 就能在本地逐条复算出同一张指标表——
指标因此是可复核的，而不是「我跑过一次，你信我」。

用法：
    python tools/llm_runner.py            # 调用模型，写 data/llm_raw_outputs.jsonl
    python tools/llm_runner.py --ids S01 D01   # 只跑指定样例
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

EVAL_SET = os.path.join(HERE, "data", "eval_set_60.jsonl")
PROMPT = os.path.join(HERE, "prompts", "prefill_v2.md")
OUT = os.path.join(HERE, "data", "llm_raw_outputs.jsonl")
ENDPOINT = "https://api.deepseek.com/chat/completions"


def build_messages(sentence, tags):
    with open(PROMPT, encoding="utf-8") as f:
        system = f.read()
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "【发布企业行业标签】%s\n【会员输入】%s"
         % (",".join(tags or []) or "（未填）", sentence)},
    ]


def call_one(rec, model, key):
    body = {
        "model": model, "temperature": 0,
        "messages": build_messages(rec["sentence"], rec.get("industry_tags")),
        "response_format": {"type": "json_object"},
    }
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
            return {
                "id": rec["id"], "ok": True,
                "raw_text": d["choices"][0]["message"]["content"],
                "model": d.get("model") or model,
                "usage": d.get("usage"),
                "latency_ms": int((time.time() - t0) * 1000),
                "attempt": attempt + 1,
            }
        except Exception as e:
            last = repr(e)[:300]
            time.sleep(2 * (attempt + 1))
    return {"id": rec["id"], "ok": False, "error": last,
            "latency_ms": int((time.time() - t0) * 1000)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)

    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        print("缺少 DEEPSEEK_API_KEY，无法调用模型")
        return 2
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

    recs = [json.loads(l) for l in open(EVAL_SET, encoding="utf-8")]
    if a.ids:
        want = set(a.ids)
        recs = [r for r in recs if r["id"] in want]

    print("准备调用 %d 条，模型 %s，并发 %d" % (len(recs), model, a.workers))
    results = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for i, res in enumerate(ex.map(lambda r: call_one(r, model, key), recs), 1):
            results.append(res)
            if i % 10 == 0:
                print("  ...%d/%d" % (i, len(recs)))
    results.sort(key=lambda x: x["id"])

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    ok = sum(1 for r in results if r["ok"])
    print("WROTE %s  ok=%d/%d" % (OUT, ok, len(results)))
    return 0 if ok == len(results) else 3


if __name__ == "__main__":
    raise SystemExit(main())
