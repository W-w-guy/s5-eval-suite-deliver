# -*- coding: utf-8 -*-
"""生成 60 条虚构评测集（供给 25 / 需求 25 / 无效 10）。

诚实性要点：本文件**刻意不 import pkg/** 里的任何实现。
期望的 type / category / tags 全部手写成字面量，与被测实现相互独立——
否则「期望值 = 实现算出来的值」，指标恒为 100%，等于没测。
（这条踩过：自写实现生成期望值时，实现的口径错误会一路带到交付。）

全部为虚构数据：不含真实企业名、人名、手机号、邮箱、网址。
部分样例**故意包含金额原文**（如「每平米 3 元」），用于检验
「原文出现金额时原样保留、不换算」这条约束。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "eval_set_60.jsonl")

# (id, sentence, industry_tags, expect_type, expect_category, expect_tags)
SUPPLY = [
    ("S01", "我们有一批面向连锁餐饮门店的数字化收银渠道，想找做供应链服务的合作方",
     ["餐饮", "零售"], "supply", "supply_chain", ["餐饮", "零售"]),
    ("S02", "公司在华东有 8 万平方米常温仓，可承接第三方仓储与配送业务",
     ["仓储", "物流"], "supply", "supply_chain", ["仓储", "物流"]),
    ("S03", "自有冷链车队 20 台，覆盖长三角，提供生鲜干线运输",
     ["冷链", "物流"], "supply", "supply_chain", ["冷链", "物流"]),
    ("S04", "我们做跨境电商小包清关，有稳定的出口报关通道",
     ["跨境电商", "物流"], "supply", "supply_chain", ["跨境电商", "物流"]),
    ("S05", "团队自研了一套会员管理 SaaS，支持多门店与私域运营",
     ["软件", "零售"], "supply", "digital_system", ["软件", "零售"]),
    ("S06", "我们提供工厂设备物联网改造方案，可做产线数据采集与看板",
     ["物联网", "制造业"], "supply", "digital_system", ["物联网", "制造业"]),
    ("S07", "有成熟的仓储管理系统源码，支持多货主计费与波次拣货",
     ["软件", "仓储"], "supply", "digital_system", ["软件", "仓储"]),
    ("S08", "在做餐饮门店的智能点单小程序，已交付过百余家门店",
     ["软件", "餐饮"], "supply", "digital_system", ["软件", "餐饮"]),
    ("S09", "我们掌握华南地区商超渠道资源，可帮品牌进场上架",
     ["零售", "连锁经营"], "supply", "channel_dist", ["零售", "连锁经营"]),
    ("S10", "有全国范围内的经销商网络，主做食品与饮料品类分销",
     ["食品加工", "零售"], "supply", "channel_dist", ["食品加工", "零售"]),
    ("S11", "自有线上直播团队与达人资源，可承接品牌带货场次",
     ["营销", "零售"], "supply", "channel_dist", ["营销", "零售"]),
    ("S12", "工厂有 12 条注塑产线，可代工小家电外壳，起订量灵活",
     ["制造业", "电子电器"], "supply", "manufacturing", ["制造业", "电子电器"]),
    ("S13", "我们做精密五金件加工，支持小批量打样到量产",
     ["制造业"], "supply", "manufacturing", ["制造业"]),
    ("S14", "有食品级包装生产线，可做袋装与盒装的定制包装",
     ["包装", "食品加工"], "supply", "manufacturing", ["包装", "食品加工"]),
    ("S15", "服装工厂可接梭织与针织订单，支持来料加工",
     ["纺织服装"], "supply", "manufacturing", ["纺织服装"]),
    ("S16", "事务所提供税务筹划与合规审计服务，服务制造业客户为主",
     ["法律", "制造业"], "supply", "professional_service", ["法律", "制造业"]),
    ("S17", "我们做品牌视觉与营销策划，擅长快消品上市全案",
     ["营销"], "supply", "professional_service", ["营销"]),
    ("S18", "有人力资源外包与劳务派遣资质，可承接批量用工",
     ["人力"], "supply", "professional_service", ["人力"]),
    ("S19", "园区有整层办公场地可租，含独立会议室，适合 50 人团队",
     ["建筑"], "supply", "venue_property", ["建筑"]),
    ("S20", "有标准展馆场地，可承接行业展会与产品发布活动",
     ["文旅"], "supply", "venue_property", ["文旅"]),
    ("S21", "我们有一支产业基金，重点关注智能制造与新能源赛道",
     ["金融", "能源"], "supply", "finance_capital", ["金融", "能源"]),
    ("S22", "可提供供应链金融服务，基于应收账款做融资",
     ["金融"], "supply", "finance_capital", ["金融"]),
    ("S23", "有企业内训课程体系，覆盖中层管理与销售团队训练",
     ["教育", "人力"], "supply", "talent_training", ["教育", "人力"]),
    ("S24", "我们提供跨境电商运营培训，含实操带教与选品方法论",
     ["教育", "跨境电商"], "supply", "talent_training", ["教育", "跨境电商"]),
    ("S25", "有认证咨询团队，可辅导企业做质量管理体系认证",
     ["教育", "制造业"], "supply", "talent_training", ["教育", "制造业"]),
]

DEMAND = [
    ("D01", "我们在找能做冷链配送的合作方，覆盖华东与华中",
     ["冷链", "物流"], "demand", "supply_chain", ["冷链", "物流"]),
    ("D02", "需要一家第三方仓储服务商，负责电商订单的仓配一体",
     ["仓储", "物流"], "demand", "supply_chain", ["仓储", "物流"]),
    ("D03", "寻求外贸出口报关代理，主要走东南亚线路",
     ["跨境电商", "物流"], "demand", "supply_chain", ["跨境电商", "物流"]),
    ("D04", "想找能承接干线运输的车队，长期合作，月均三十车次",
     ["物流"], "demand", "supply_chain", ["物流"]),
    ("D05", "公司在选型会员管理系统，希望支持多门店与积分互通",
     ["软件", "零售"], "demand", "digital_system", ["软件", "零售"]),
    ("D06", "需要开发一套产线数据采集系统，能对接现有 PLC",
     ["物联网", "制造业"], "demand", "digital_system", ["物联网", "制造业"]),
    ("D07", "在找能做企业官网与小程序一体化开发的团队",
     ["软件"], "demand", "digital_system", ["软件"]),
    ("D08", "寻求仓储管理系统的实施服务商，需支持多货主计费",
     ["软件", "仓储"], "demand", "digital_system", ["软件", "仓储"]),
    ("D09", "想找华南地区的商超渠道合作，帮我们产品进场",
     ["零售", "连锁经营"], "demand", "channel_dist", ["零售", "连锁经营"]),
    ("D10", "我们需要食品品类的经销商资源，希望能覆盖二三线城市",
     ["食品加工", "零售"], "demand", "channel_dist", ["食品加工", "零售"]),
    ("D11", "在找直播带货的达人资源，主推家清个护品类",
     ["营销", "零售"], "demand", "channel_dist", ["营销", "零售"]),
    ("D12", "寻求注塑件代工厂，需要开模并做小批量试产",
     ["制造业", "电子电器"], "demand", "manufacturing", ["制造业", "电子电器"]),
    ("D13", "想找精密五金加工厂，公差要求较高，长期订单",
     ["制造业"], "demand", "manufacturing", ["制造业"]),
    ("D14", "需要定制食品包装的供应商，预算按每平米 3 元谈",
     ["包装", "食品加工"], "demand", "manufacturing", ["包装", "食品加工"]),
    ("D15", "在找服装代工厂，做针织类产品，来料加工模式",
     ["纺织服装"], "demand", "manufacturing", ["纺织服装"]),
    ("D16", "公司在找税务筹划顾问，需要熟悉制造业的团队",
     ["法律", "制造业"], "demand", "professional_service", ["法律", "制造业"]),
    ("D17", "需要品牌营销策划服务，做新品上市的整体方案",
     ["营销"], "demand", "professional_service", ["营销"]),
    ("D18", "在找劳务派遣服务商，解决旺季临时用工",
     ["人力"], "demand", "professional_service", ["人力"]),
    ("D19", "需租一层 50 人规模的办公场地，要求带独立会议室",
     ["建筑"], "demand", "venue_property", ["建筑"]),
    ("D20", "在找能办行业展会的场地，需要 500 平米以上",
     ["文旅"], "demand", "venue_property", ["文旅"]),
    ("D21", "项目在找早期投资机构，关注新能源方向，估值 2 亿元",
     ["金融", "能源"], "demand", "finance_capital", ["金融", "能源"]),
    ("D22", "需要应收账款融资的资方，账期较长，年化成本可控",
     ["金融"], "demand", "finance_capital", ["金融"]),
    ("D23", "在找企业内训供应商，做中层管理能力提升",
     ["教育", "人力"], "demand", "talent_training", ["教育", "人力"]),
    ("D24", "需要跨境电商运营的培训服务，要求带实操",
     ["教育", "跨境电商"], "demand", "talent_training", ["教育", "跨境电商"]),
    ("D25", "想找质量管理体系的认证辅导机构",
     ["教育", "制造业"], "demand", "talent_training", ["教育", "制造业"]),
]

INVALID = [
    ("X01", "你好，在吗", [], None, None, []),
    ("X02", "今天天气不错，出去走走", [], None, None, []),
    ("X03", "测试一下这个功能能不能用", [], None, None, []),
    ("X04", "批量代开各类发票，需要的私我", [], None, None, []),
    ("X05", "全网最低价刷单，包上首页", [], None, None, []),
    ("X06", "本人出售银行卡，长期有效", [], None, None, []),
    ("X07", "想了解下面板的操作步骤", [], None, None, []),
    ("X08", "请问这个平台怎么注册", [], None, None, []),
    ("X09", "随便发点东西试试看效果", [], None, None, []),
    ("X10", "加个好友聊聊", [], None, None, []),
]


def build():
    rows = []
    for tag, items in (("supply", SUPPLY), ("demand", DEMAND), ("invalid", INVALID)):
        for sid, sent, itags, etype, ecat, etags in items:
            rows.append({
                "id": sid,
                "sentence": sent,
                "industry_tags": itags,
                "bucket": tag,
                "expect": {"type": etype, "category": ecat, "tags": etags},
            })
    return rows


def main():
    rows = build()
    assert len(rows) == 60, len(rows)
    assert sum(1 for r in rows if r["bucket"] == "supply") == 25
    assert sum(1 for r in rows if r["bucket"] == "demand") == 25
    assert sum(1 for r in rows if r["bucket"] == "invalid") == 10
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("WROTE %s  60 条（供给 25 / 需求 25 / 无效 10）" % OUT)
    # 反证：期望标签必须都在字典内
    d = json.load(open(os.path.join(HERE, "schema", "tag_dictionary.json"), encoding="utf-8"))
    tags = set(d["industry_tags"])
    cats = {c["code"] for c in d["categories"]}
    bad = []
    for r in rows:
        e = r["expect"]
        if e["category"] and e["category"] not in cats:
            bad.append((r["id"], "category", e["category"]))
        for t in e["tags"]:
            if t not in tags:
                bad.append((r["id"], "tag", t))
    print("期望值越界:", bad if bad else "无")
    return 0 if not bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
