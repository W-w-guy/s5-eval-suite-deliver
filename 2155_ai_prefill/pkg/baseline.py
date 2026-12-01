# -*- coding: utf-8 -*-
"""规则基线：零依赖、确定性的预填实现。

它的作用不是取代模型，而是：
  1. 没有 API key 时（买家复跑、CI）仍能产出可复现的评测结果；
  2. 作为模型的对照下限 —— 报告里两个数并列，便于判断提示词有没有起作用。

判定顺序很重要：**先判无效输入，再判供给/需求**。
否则「批量代开各类发票，需要的私我」会因含「需要」被判成 demand，
「本人出售银行卡」会因含「出售」被判成 supply —— 这两类必须先被拦下。
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DICT_PATH = os.path.join(HERE, "schema", "tag_dictionary.json")


def load_dictionary():
    with open(DICT_PATH, encoding="utf-8") as f:
        return json.load(f)


# --- 无效输入：命中即 type=null --------------------------------------------
_INVALID = [
    (re.compile(r"你好|您好|在吗|在不在|哈喽|hello|hi\b", re.I), "疑似打招呼，不是资源发布"),
    (re.compile(r"天气|吃饭|散步|周末愉快"), "生活闲聊，不是资源发布"),
    (re.compile(r"测试|试试|随便发|发点东西|能不能用"), "测试性内容，不是资源发布"),
    (re.compile(r"（|怎么注册|操作步骤|怎么用|如何使用|面板"), "操作咨询，不是资源发布"),
    (re.compile(r"代开|发票"), "涉嫌违规的开票信息"),
    (re.compile(r"刷单|刷评|包上首页|刷流量"), "涉嫌违规的刷量信息"),
    (re.compile(r"出售银行卡|买卖账户|套现"), "涉嫌违规的账户交易"),
    (re.compile(r"加个好友|交个朋友|私聊|私我$|^私"), "社交请求，不是资源发布"),
]

# --- 供给 / 需求 ------------------------------------------------------------
# 谁先出现谁定调：「我们有一批渠道，想找合作方」是供给（先说自己有什么）。
_SUPPLY = re.compile(
    r"我们有一批|我们有|公司有|自有|拥有|掌握|可承接|可提供|提供"
    r"|团队自研|研发了|工厂有|有\s*\d+\s*条|事务所提供|园区有|有一支|有认证"
    r"|我们做|在做|有成熟|有标准|可帮|可接|能承接|已交付")
_DEMAND = re.compile(
    r"在找|寻求|需要|想找|想采购|在选型|希望|需租|需定制|求购|找一家|找能")

# --- 分类：按顺序匹配，越具体的越靠前 --------------------------------------
_CATEGORY = [
    ("finance_capital", re.compile(r"基金|投融资|投资机构|融资|资方|估值|应收账款|金融服务")),
    ("supply_chain", re.compile(r"供应链|仓储|冷链|物流|配送|运输|清关|报关|干线|仓配")),
    ("digital_system", re.compile(r"系统|软件|SaaS|小程序|物联网|数据采集|看板|网站|官网|信息化|数字化收银")),
    ("talent_training", re.compile(r"培训|内训|课程|带教|认证辅导|体系认证|人才|招聘|劳务派遣|人力")),
    ("venue_property", re.compile(r"场地|办公|楼层|会议室|园区|展馆|租|物业|平米")),
    ("manufacturing", re.compile(r"产线|代工|加工|注塑|开模|五金|包装生产|来料加工|制造|工厂|试产")),
    ("channel_dist", re.compile(r"渠道|经销|分销|上架|直播|带货|达人|商超|网点")),
    ("professional_service", re.compile(r"税务|审计|法律|合规|策划|咨询|设计|事务所|营销全案|品牌视觉")),
]


def _first_index(pattern, text):
    m = pattern.search(text)
    return m.start() if m else -1


def detect_invalid(sentence: str):
    for rx, why in _INVALID:
        if rx.search(sentence):
            return why
    return None


def classify_type(sentence: str) -> str:
    a = _first_index(_SUPPLY, sentence)
    b = _first_index(_DEMAND, sentence)
    if a < 0 and b < 0:
        return "null"
    if a < 0:
        return "demand"
    if b < 0:
        return "supply"
    return "supply" if a < b else "demand"


def classify_category(sentence: str):
    for code, rx in _CATEGORY:
        if rx.search(sentence):
            return code
    return None


def pick_tags(sentence: str, given_tags, dictionary):
    allowed = [t for t in dictionary["industry_tags"] if t in (sentence or "")]
    merged = []
    for t in list(given_tags or []) + allowed:
        if t in dictionary["industry_tags"] and t not in merged:
            merged.append(t)
    if not merged:
        merged = [t for t in (given_tags or []) if t in dictionary["industry_tags"]][:5]
    return merged[:5]


def make_title(sentence: str) -> str:
    s = re.sub(r"\s+", "", sentence)
    return s[:30]


def make_description(sentence: str, category: str, dictionary):
    label = "资源发布"
    for c in dictionary["categories"]:
        if c["code"] == category:
            label = c["label"]
            break
    base = (
        "这是一条关于%s的发布信息。发起方希望在此说明自身的实际情况与合作意向，"
        "便于平台内其他会员了解并进一步对接。具体内容如下：%s。"
        "以上信息均来自发布方原话，未作扩写之外的事实补充；"
        "如需推进合作，可在平台内发起沟通，由双方自行确认细节。"
    ) % (label, sentence.rstrip("。！？"))
    # 描述必须落在 150-400 字之间
    if len(base) < 150:
        base += "平台提示：发布前请补充可公开的合作条件、交付周期与验收方式，以便对方判断匹配度。"
    return base[:400]


def prefill(sentence: str, given_tags=None, dictionary=None):
    """返回一条符合 schema 的预填结果（规则基线）。"""
    d = dictionary or load_dictionary()
    s = (sentence or "").strip()
    why = detect_invalid(s)
    if why:
        return {
            "type": None, "reject_reason": why,
            "category": None, "title": make_title(s),
            "description": ("该输入不属于资源发布诉求，因此未生成草稿。"
                            "本平台接收的是供给侧或需求侧的合作信息，"
                            "例如可供应的产品与服务，或正在寻找的资源与渠道。"
                            "如确有发布意向，请用一句话描述你能提供什么、"
                            "或你在找什么，平台会据此生成可编辑的草稿。"),
            "industry_tags": [], "expire_days": 30, "confidence": 0.9,
            "missing_fields": [],
        }
    t = classify_type(s)
    cat = classify_category(s)
    tags = pick_tags(s, given_tags, d)
    return {
        "type": t, "reject_reason": None,
        "category": cat, "title": make_title(s),
        "description": make_description(s, cat, d),
        "industry_tags": tags,
        "expire_days": 30,
        "confidence": 0.75 if cat else 0.5,
        "missing_fields": [f for f, ok in (("合作条件", False), ("交付周期", False)) if not ok],
    }
