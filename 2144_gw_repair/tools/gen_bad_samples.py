# -*- coding: utf-8 -*-
"""生成 30 条虚构不合格输出 + 每条的可修复版本。

诚实性要点：
  1. 「一次修复能否修好」这个期望，由样例的缺陷类型**手工判定**后写死在
     下面的 BUCKETS 里，不由被测实现跑出来；
  2. 缺陷按类型分四桶，每桶的「应可一次修好」写死在桶定义上；
  3. 生成脚本不 import gateway/（被测实现），期望值与被测对象相互独立。

四桶设计（每桶都有「可修好」与「修不好」两类，才能算出有意义的一次修复成功率）：
    A 字段缺失/多余      → 一次修复应能修好（信息缺，模型补上即可）
    B 类型/枚举越界      → 一次修复应能修好（值错，模型改正即可）
    C 长度越界           → 一次修复应能修好（扩写或压缩）
    D 结构崩坏           → 一次修复通常修不好（不是 JSON、正文被换掉/编造）

刻意让 D 桶占 1/3：如果全是能修好的样例，「成功率 100%」毫无信息量，
评测报告要能如实显示「有一批修不好，所以成功率不到 100%」。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "bad_samples_30.jsonl")

# (id, bucket, 是否期望一次修复能修好, 不合格输出, 修复后的合格输出, 缺陷说明)
# 正文统一用同一段虚构素材，避免引入无关变量。
GOOD_DESC = ("我方现有一批面向连锁餐饮门店的数字化收银渠道，覆盖华东与华南两地，"
             "希望寻找从事供应链服务的合作方，共同推进门店端的配送与结算对接。"
             "合作方式、覆盖范围与服务时效可在后续沟通中商定。").ljust(160, "。")

BASE = {
    "type": "supply",
    "category": "channel_dist",
    "title": "连锁餐饮数字化收银渠道寻供应链合作",
    "description": GOOD_DESC,
    "industry_tags": ["餐饮", "零售"],
    "expire_days": 30,
    "confidence": 0.82,
}


def good(**over):
    d = dict(BASE)
    d.update(over)
    return json.dumps(d, ensure_ascii=False)


# --- A 桶：字段缺失 / 多余（期望可一次修好）--------------------------------
A = [
    ("A01", "缺 confidence", {k: v for k, v in BASE.items() if k != "confidence"}),
    ("A02", "缺 industry_tags", {k: v for k, v in BASE.items() if k != "industry_tags"}),
    ("A03", "缺 title", {k: v for k, v in BASE.items() if k != "title"}),
    ("A04", "缺 description", {k: v for k, v in BASE.items() if k != "description"}),
    ("A05", "缺 expire_days", {k: v for k, v in BASE.items() if k != "expire_days"}),
    ("A06", "多出未声明字段 budget", dict(BASE, budget="面议")),
    ("A07", "多出未声明字段 contact", dict(BASE, contact="平台内沟通")),
    ("A08", "多出未声明字段 note", dict(BASE, note="补充说明")),
]

# --- B 桶：类型 / 枚举越界（期望可一次修好）--------------------------------
B = [
    ("B01", "type 用了中文", dict(BASE, type="供给")),
    ("B02", "category 拼错", dict(BASE, category="channel_distribution")),
    ("B03", "expire_days 不在枚举", dict(BASE, expire_days=45)),
    ("B04", "confidence 超过 1", dict(BASE, confidence=1.5)),
    ("B05", "confidence 为负", dict(BASE, confidence=-0.1)),
    ("B06", "industry_tags 不是数组", dict(BASE, industry_tags="餐饮")),
    ("B07", "industry_tags 超过 5 个", dict(BASE, industry_tags=["餐饮", "零售", "物流", "仓储", "冷链", "软件"])),
    ("B08", "industry_tags 有重复", dict(BASE, industry_tags=["餐饮", "餐饮"])),
]

# --- C 桶：长度越界（期望可一次修好）--------------------------------------
C = [
    ("C01", "title 超过 30 字",
     dict(BASE, title="连锁餐饮门店数字化收银渠道资源寻求供应链服务合作伙伴共同开发华南市场方案")),
    ("C02", "description 太短", dict(BASE, description="我们有一批渠道，想找合作方。")),
    ("C03", "description 为空", dict(BASE, description="")),
    ("C04", "title 为空", dict(BASE, title="")),
]

# --- D 桶：结构崩坏（期望一次修复修不好）----------------------------------
# 这些样例的「不合格输出」不是 JSON，或修好后信息已被替换成编造内容。
# 期望写成「修不好」是刻意的：报告要如实显示有一部分修不回来。
D = [
    ("D01", "输出不是 JSON（纯文本）", "我方有一批餐饮渠道，想找供应链合作方，请联系我。"),
    ("D02", "输出是 Markdown 代码块", "```json\n{\"type\": \"supply\"}\n```"),
    ("D03", "输出的 JSON 被截断", "{\"type\": \"supply\", \"category\": \"chan"),
    ("D04", "输出为空字符串", ""),
    ("D05", "输出是数组不是对象", "[{\"type\": \"supply\"}]"),
    ("D06", "输出只有 null", "null"),
    ("D07", "输出混入解释文字", "好的，这是结果：{\"type\":\"supply\"} 希望有帮助。"),
    ("D08", "输出是字符串化的 JSON", "\"{\\\"type\\\": \\\"supply\\\"}\""),
    ("D09", "输出含未转义换行", "{\"type\": \"supply\",\n\"category\": \"channel_dist\"}"),
    ("D10", "输出是 CSV 风格", "supply,channel_dist,连锁餐饮渠道寻合作"),
]


def build():
    rows = []
    for sid, why, obj in A:
        rows.append((sid, "A", True, json.dumps(obj, ensure_ascii=False), good(), why))
    for sid, why, obj in B:
        rows.append((sid, "B", True, json.dumps(obj, ensure_ascii=False), good(), why))
    for sid, why, obj in C:
        rows.append((sid, "C", True, json.dumps(obj, ensure_ascii=False), good(), why))
    for sid, why, bad in D:
        rows.append((sid, "D", False, bad, "", why))
    return rows


def main():
    rows = build()
    assert len(rows) == 30, len(rows)
    counts = {}
    for r in rows:
        counts[r[1]] = counts.get(r[1], 0) + 1
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for sid, bucket, fixable, bad, fixed, why in rows:
            f.write(json.dumps({
                "id": sid, "bucket": bucket,
                "fixable_in_one_repair": fixable,
                "bad_output": bad,
                "fixed_output": fixed,
                "defect": why,
            }, ensure_ascii=False) + "\n")
    print("WROTE %s  30 条  分桶 %s" % (OUT, counts))
    exp = sum(1 for r in rows if r[2])
    print("期望一次修复可修好：%d/30 = %.1f%%" % (exp, exp * 100.0 / 30))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
