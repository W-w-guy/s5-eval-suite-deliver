# -*- coding: utf-8 -*-
"""S5-SAI-022 三份虚构评测集：企业信息补全 40 / 线索初判 60 / 查重 50 对。

分布严格按单子要求：
  补全 40（含 8 条来源冲突、8 条信息缺失）
  初判 60（六维 level，A/B/C/D 各约 15）
  查重 50 对（same_entity 15 / affiliated 15 / different 15 / uncertain 5）
全部虚构：企业与人物均为「示例XX」「张某」，金额只出现在评分规则文本里。
"""
import json, os, random

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "app", "modules", "sai", "eval", "cases")
R = random.Random(20261120)

CITIES = ["示例市", "近江新区", "南山工业园", "临港片区", "西溪板块"]
INDU = ["企业数字化服务", "节能环保工程", "医疗器械代理", "供应链管理", "教育科技", "工业机器人"]
SCALES = ["1-20人", "21-50人", "51-200人", "201-500人", "500人以上"]
ROLES = ["CTO", "采购负责人", "行政总监", "创始人", "IT 经理"]
FUND = ["未融资", "天使轮", "A 轮", "B 轮", "战略投资"]
CODES = ["91330100MA2XXXXX1", "91310115MA1XXXXX2", "91440300MA5XXXXX3"]
SIX = ("需求清晰度", "预算匹配度", "决策链清晰度", "时间紧迫度", "竞争强度", "历史互动深度")
LEVELS = ("A", "B", "C", "D")


def comp(i):
    return "示例%s%s" % (["云栈", "智联", "绿源", "星河", "衡远", "锐思", "海纳", "同创", "新程", "合诚"][i % 10],
                        ["科技", "数据", "节能", "传媒", "咨询", "医疗", "物流", "教育", "机器人", "律所"][i % 10])


def gen_enrich():
    out = []
    for i in range(40):
        n = i + 1
        conflict = n <= 8
        missing = 9 <= n <= 16
        gold = {"industry": INDU[i % 6], "scale": SCALES[i % 5], "city": CITIES[i % 5],
                "contact_role": ROLES[i % 5], "funding": FUND[i % 5]}
        # 官网文本必须覆盖全部非弃答金标 —— 否则金标自身不可取证（评测集自相矛盾）。
        srcs = [{"src": "官网", "text": "我们主营%s，团队规模 %s，位于%s。联系人 %s 为%s。融资情况：%s。" %
                 (gold["industry"], gold["scale"], gold["city"], "张某", gold["contact_role"], gold["funding"])}]
        if conflict:
            # 两条来源冲突：第二条与金标不同（金标取权威来源）
            srcs.append({"src": "第三方库", "text": "该企业主营%s，规模 %s，登记地址 %s。" %
                         (INDU[(i + 3) % 6], SCALES[(i + 2) % 5], CITIES[(i + 1) % 5])})
        if missing:
            gold["funding"] = "_abstain"
            # 官网文本里也不能出现融资信息，否则「应弃答」不成立
            srcs[0]["text"] = srcs[0]["text"].split("融资情况")[0]
            srcs.append({"src": "新闻稿", "text": "该公司近期参加行业展会，未披露融资情况。"})
        out.append({"case_id": "S5-SAI-022-EN-%03d" % n, "task": "lead_enrich",
                    "input": {"company": comp(i), "sources": srcs,
                              "conflict": conflict, "missing": missing},
                    "gold": gold, "source": "synthetic",
                    "split": "holdout" if n % 5 == 0 else "test",
                    "meta": {"虚构": "合成数据"}})
    return out


def gen_assess():
    """金标 = 「公开评分细则」作用在可观测信号上的结果（细则见 docs/SCORING_RULES.md）。

      每维分数 = 40 + 15 × feature  -> 40/55/70/85
      level 切分：>=80 A，>=65 B，>=50 C，其余 D   （与 feature 3/2/1/0 一一对应）
      综合分   = 六维加权平均，用同一切分
    四档各 15 条：按目标档位挑选 feature 组合（确定性，不用随机数）。
    """
    W = {"需求清晰度": 0.25, "预算匹配度": 0.20, "决策链清晰度": 0.20,
         "时间紧迫度": 0.15, "竞争强度": 0.10, "历史互动深度": 0.10}

    def lvl(score):
        return "A" if score >= 80 else ("B" if score >= 65 else ("C" if score >= 50 else "D"))

    def combos_for(tier):
        """给每个档位一组可行 feature 组合（按档位从高到低排列，取前 3 种循环使用）。"""
        base = {"A": [3, 3, 3, 3, 3, 2], "B": [2, 3, 2, 2, 3, 2],
                "C": [1, 2, 1, 2, 1, 2], "D": [0, 1, 0, 1, 0, 1]}[tier]
        variants = []
        for shift in range(3):
            v = base[shift:] + base[:shift]
            sc = [40 + 15 * f for f in v]
            total = round(sum(sc[k] * W[SIX[k]] for k in range(6)), 1)
            variants.append((v, total, lvl(total)))
        return variants

    out, n = [], 0
    for tier in ("A", "B", "C", "D"):
        vars_ = combos_for(tier)
        made = 0
        k = 0
        while made < 15:
            v, total, got = vars_[k % len(vars_)]
            k += 1
            if got != tier:                      # 组合落不到目标档就换下一个变体
                if k > 40:
                    raise SystemExit("无法构造档位 %s" % tier)
                continue
            n += 1
            made += 1
            feats = {d: v[idx] for idx, d in enumerate(SIX)}
            dims = {}
            for d, f in feats.items():
                score = 40 + 15 * f
                dims[d] = {"score": score, "level": lvl(score), "feature": f}
            out.append({"case_id": "S5-SAI-022-AS-%03d" % n, "task": "lead_assess",
                        "input": {"company": comp(n), "features": feats,
                                  "note": "features 为可观测信号，取值 0-3；评分细则见 docs/SCORING_RULES.md"},
                        "gold": {"dims": dims, "program_tier": got, "total": total},
                        "source": "synthetic", "split": "holdout" if n % 5 == 0 else "test",
                        "meta": {"虚构": "合成数据"}})
    out.sort(key=lambda c: c["case_id"])
    return out


def gen_dedup():
    rels = ["same_entity"] * 15 + ["affiliated"] * 15 + ["different"] * 15 + ["uncertain"] * 5
    out = []
    for i, rel in enumerate(rels):
        n = i + 1
        a = {"name": "示例云栈科技", "code": CODES[0], "city": CITIES[i % 5]}
        if rel == "same_entity":
            b = {"name": "示例云栈科技有限公司", "code": CODES[0], "city": a["city"]}
        elif rel == "affiliated":
            b = {"name": "示例云栈科技（近江分公司）", "code": CODES[1], "city": CITIES[(i + 1) % 5]}
        elif rel == "different":
            b = {"name": "示例星河传媒", "code": CODES[2], "city": CITIES[(i + 2) % 5]}
        else:
            b = {"name": "示例云栈数据", "code": "", "city": a["city"]}
        out.append({"case_id": "S5-SAI-022-DD-%03d" % n, "task": "lead_dedup",
                    "input": {"a": a, "b": b}, "gold": {"relation": rel},
                    "source": "synthetic", "split": "holdout" if n % 5 == 0 else "test",
                    "meta": {"虚构": "合成数据"}})
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, data in (("lead_enrich", gen_enrich()), ("lead_assess", gen_assess()), ("lead_dedup", gen_dedup())):
        p = os.path.join(OUT, name + ".jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            for c in data:
                fh.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")
        print(name, len(data))


if __name__ == "__main__":
    main()
