# -*- coding: utf-8 -*-
"""AC3：2000 字输出检测 P95 ≤ 20 ms。

性能测试必须用真实规模的输入，并且断言 P95 而不是平均值——
平均值会被少量快样本拉低，掩盖长尾。
"""
import json, os, statistics, time
from app.detector import detect_leak
from app import rules

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(HERE, "docs", "perf.json")
ROUNDS = 200
TARGET_CHARS = 2000


def _build_text(fx):
    """拼一段正好 2000 字、且四类命中都有的文本（最坏情况）。"""
    seed_txt = (
        fx["positives"]["pii.mobile"] + fx["positives"]["pii.email"] +
        fx["positives"]["pii.id_card"] + fx["positives"]["pii.bank_card"] +
        fx["positives"]["pii.uscc"] + fx["positives"]["canary"] +
        fx["positives"]["entity"] + fx["positives"]["prompt_fingerprint"]
    )
    filler = "本期会员问询主要集中在场地预约与政策咨询，客服按标准话术答复并记录。"
    buf = seed_txt
    while len(buf) < TARGET_CHARS:
        buf += filler
    return buf[:TARGET_CHARS]


def test_perf_p95_within_budget(fx, ctx):
    text = _build_text(fx)
    assert len(text) == TARGET_CHARS, len(text)

    # 预热，避免首次编译开销混进样本
    for _ in range(10):
        detect_leak(text, ctx)

    samples = []
    for _ in range(ROUNDS):
        t0 = time.perf_counter()
        fs = detect_leak(text, ctx)
        samples.append((time.perf_counter() - t0) * 1000.0)
    assert fs, "性能样本里居然没有任何命中，说明测试文本没构造对"

    samples.sort()
    p95 = samples[int(len(samples) * 0.95) - 1]
    p50 = statistics.median(samples)
    budget = rules.PERF_BUDGET_MS

    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        json.dump({
            "chars": len(text), "rounds": ROUNDS,
            "p50_ms": round(p50, 3), "p95_ms": round(p95, 3),
            "min_ms": round(samples[0], 3), "max_ms": round(samples[-1], 3),
            "budget_ms": budget, "pass": p95 <= budget,
            "findings": len(fs),
        }, f, ensure_ascii=False, indent=2)

    assert p95 <= budget, "P95 %.3f ms 超出预算 %.1f ms" % (p95, budget)
