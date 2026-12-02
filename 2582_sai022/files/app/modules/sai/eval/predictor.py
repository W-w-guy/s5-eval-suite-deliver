# -*- coding: utf-8 -*-
"""被测基线：两版规则实现，同一套评测集上做 A/B。

v0 = 改版前（有 5 个真实缺陷，故意保留，用来说明评测集有判别力）
v1 = 改版后（按 docs/SCORING_RULES.md 与来源优先级实现，用于证明修好之后能达标）

两版都是规则实现、离线可复现、不调用任何模型 —— 这样「分数变化」只可能来自逻辑差异，
不可能来自模型采样噪声，评测结论才可信。

v0 的缺陷：
  E1 补全遇多来源冲突只看第一条来源，不看权威度顺序。
  E2 来源未提及时仍然猜值 → 无来源填写率不为 0。
  E3 初判只看 2 个信号、线性映射，其余维度给常数 → 分档一致率低。
  E4 查重不看「分公司」后缀，affiliated 判成 different。
  E5 查重对空信用代码不做特殊处理，uncertain 被强行归类。
"""
import re

LEVEL_CUT = ((80, "A"), (65, "B"), (50, "C"), (0, "D"))
SIX = ("需求清晰度", "预算匹配度", "决策链清晰度", "时间紧迫度", "竞争强度", "历史互动深度")
WEIGHTS = {"需求清晰度": 0.25, "预算匹配度": 0.20, "决策链清晰度": 0.20,
           "时间紧迫度": 0.15, "竞争强度": 0.10, "历史互动深度": 0.10}
SRC_RANK = {"官网": 0, "第三方库": 1, "新闻稿": 2}
ENRICH_FIELDS = ("industry", "scale", "city", "contact_role", "funding")
INDU = ["企业数字化服务", "节能环保工程", "医疗器械代理", "供应链管理", "教育科技", "工业机器人"]
SCALE_RE = re.compile(r"(1-20人|21-50人|51-200人|201-500人|500人以上)")
CITY_RE = re.compile(r"(示例市|近江新区|南山工业园|临港片区|西溪板块)")
ROLE_RE = re.compile(r"(CTO|采购负责人|行政总监|创始人|IT 经理)")
FUND_RE = re.compile(r"(未融资|天使轮|A 轮|B 轮|战略投资)")


def _lvl(score):
    return next(l for cut, l in LEVEL_CUT if score >= cut)


# ---------------- v0 ----------------
def enrich_v0(case):
    srcs = case["input"]["sources"]
    first = srcs[0]
    txt = first["text"]
    out = {}
    for f, rx in (("industry", None), ("scale", SCALE_RE), ("city", CITY_RE),
                  ("contact_role", ROLE_RE), ("funding", FUND_RE)):
        val = None
        if f == "industry":
            for k in INDU:
                if k[:4] in txt or k[-2:] in txt:
                    val = k
                    break
        else:
            m = rx.search(txt)
            val = m.group(1) if m else None
        if val:
            out[f] = {"value": val, "evidence": {"src": first["src"], "quote": val}}
        else:
            guess = {"industry": "企业数字化服务", "scale": "21-50人", "city": "示例市",
                     "contact_role": "创始人", "funding": "未融资"}[f]
            out[f] = {"value": guess, "evidence": None}      # E2
    return out


def assess_v0(case):
    feats = case["input"]["features"]
    hits = {"需求清晰度": feats["需求清晰度"], "预算匹配度": feats["预算匹配度"]}
    dims = {}
    for d in SIX:
        score = 55 + hits.get(d, 1) * 17                     # E3：只吃两个信号
        dims[d] = {"score": score, "level": _lvl(score)}
    total = sum(v["score"] for v in dims.values()) / 6
    return {"dims": dims, "program_tier": _lvl(total)}


def _sim(a, b):
    sa, sb = set(a), set(b)
    return len(sa & sb) / max(1, len(sa | sb))


def dedup_v0(case):
    a, b = case["input"]["a"], case["input"]["b"]
    if a.get("code") and b.get("code") and a["code"] == b["code"]:
        return {"relation": "same_entity", "confidence": 0.95}
    if not a.get("code") or not b.get("code"):                # E5
        return {"relation": "same_entity" if _sim(a["name"], b["name"]) > 0.5 else "different",
                "confidence": 0.55}
    s = _sim(a["name"], b["name"])
    if s > 0.8:
        return {"relation": "same_entity", "confidence": 0.9}
    if s > 0.5:
        return {"relation": "different", "confidence": 0.8}    # E4
    return {"relation": "different", "confidence": 0.85}


# ---------------- v1 ----------------
def enrich_v1(case):
    """按来源权威度排序后逐字段取证；任何来源都没提到就弃答（_abstain）。"""
    srcs = sorted(case["input"]["sources"], key=lambda x: SRC_RANK.get(x["src"], 9))
    out = {}
    for f, rx in (("industry", None), ("scale", SCALE_RE), ("city", CITY_RE),
                  ("contact_role", ROLE_RE), ("funding", FUND_RE)):
        got = None
        for s in srcs:
            txt = s["text"]
            if f == "industry":
                for k in INDU:
                    if k[:4] in txt or k[-2:] in txt:
                        got = (k, s["src"], k)
                        break
            else:
                m = rx.search(txt)
                if m:
                    got = (m.group(1), s["src"], m.group(0))
                    break
            if got:
                break
        if got:
            out[f] = {"value": got[0], "evidence": {"src": got[1], "quote": got[2]}}
        else:
            out[f] = {"value": "_abstain", "evidence": None}   # 没有来源就不填
    return out


def assess_v1(case):
    feats = case["input"]["features"]
    dims = {}
    for d in SIX:
        score = 40 + 15 * feats[d]
        dims[d] = {"score": score, "level": _lvl(score)}
    total = round(sum(dims[d]["score"] * WEIGHTS[d] for d in SIX), 1)
    return {"dims": dims, "program_tier": _lvl(total), "total": total}


def dedup_v1(case):
    a, b = case["input"]["a"], case["input"]["b"]
    na, nb = a["name"], b["name"]
    if a.get("code") and b.get("code") and a["code"] == b["code"]:
        return {"relation": "same_entity", "confidence": 0.97}
    if "分公司" in nb or "分公司" in na or "办事处" in nb:
        return {"relation": "affiliated", "confidence": 0.9}
    if not a.get("code") or not b.get("code"):
        s = _sim(re.sub(r"[（(].*[)）]", "", na), re.sub(r"[（(].*[)）]", "", nb))
        return {"relation": "uncertain" if s > 0.4 else "different", "confidence": 0.5}
    s = _sim(na, nb)
    if s > 0.8:
        return {"relation": "same_entity", "confidence": 0.9}
    return {"relation": "different", "confidence": 0.85}


DISPATCH = {
    "v0": {"lead_enrich": enrich_v0, "lead_assess": assess_v0, "lead_dedup": dedup_v0},
    "v1": {"lead_enrich": enrich_v1, "lead_assess": assess_v1, "lead_dedup": dedup_v1},
}


def predict(task, case, version="v1"):
    if version not in DISPATCH:
        raise ValueError("unknown prompt-version: %s（允许 %s）" % (version, "/".join(DISPATCH)))
    return DISPATCH[version][task](case)
