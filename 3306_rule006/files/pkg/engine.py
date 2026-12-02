# -*- coding: utf-8 -*-
"""公海规则引擎 + 8 个判定示例（全部虚构数据，仅用于本单交付）。

规则（虚构默认值，全部可在参数模板中调整）：
  · 私海上限：每人 80 条
  · 新线索保护期 15 天，期间仅负责人可跟进、不自动回收
  · 已带看线索保护期延长到 30 天
  · 保护期结束后，超过 7 天无「有效跟进」自动回收
    有效跟进 = 电话 / 面谈 / 带看，且内容不少于 10 字（不足 10 字不算有效）
  · 阶段进入「报价中」后不自动回收
  · 主动退回须选原因；被退回线索对原负责人 7 天冷却期
  · 每人每天最多领取 10 条；领取后 24 小时内须完成首次跟进
  · 离职或调岗：私海线索 24 小时内回收或由主管转移
  · 回收前 2 天与 1 天各提醒一次
  · 节假日是否计入天数：默认计入（可配置为不计入）
  · 跟进记录被删除后：按删除后的剩余记录重新计算（默认开启）
进公海日期 = max(分配日 + 保护期, 最后一次有效跟进日) + 无跟进回收阈值(7 天)
"""
from datetime import date, timedelta

PARAMS = [
    ("private_cap", "私海上限（每人）", 80, "条", "10~500", "超过上限时新线索不再分配，须先释放"),
    ("new_protect_days", "新线索保护期", 15, "天", "0~60", "期间仅负责人可跟进，不自动回收"),
    ("no_followup_days", "无有效跟进回收阈值", 7, "天", "1~30", "保护期结束后超过该天数无有效跟进即回收"),
    ("min_content_chars", "有效跟进内容最少字数", 10, "字", "0~200", "不足该字数不算有效跟进"),
    ("viewed_protect_days", "已带看线索保护期", 30, "天", "0~90", "已带看的线索保护期延长到该天数"),
    ("quoted_no_recycle", "报价中阶段不自动回收", 1, "开关 0/1", "0~1", "1=进入报价中后停止自动回收"),
    ("return_cooldown_days", "被退回线索对原负责人冷却期", 7, "天", "0~30", "冷却期内原负责人不可领取该线索"),
    ("daily_claim_cap", "每人每天最多领取", 10, "条", "1~100", "当日超出上限不可再领"),
    ("first_followup_hours", "领取后首次跟进时限", 24, "小时", "1~72", "超时未跟进按规则回收到公海"),
    ("offboard_hours", "离职/调岗回收时限", 24, "小时", "1~72", "超时未转移则系统自动回收到公海"),
    ("remind_days", "回收前提醒（提前天数）", "2,1", "天", "可配置多个", "回收前第 2 天与第 1 天各提醒一次"),
    ("holiday_counted", "节假日是否计入天数", 1, "开关 0/1", "0~1", "1=计入（默认）；0=顺延跳过节假日"),
    ("recalc_on_delete", "跟进记录删除后重算", 1, "开关 0/1", "0~1", "1=按删除后剩余记录重新计算（默认）"),
    ("ai_assign", "公海线索分配方式", 0, "开关 0/1", "0~1", "0=手动领取；1=系统按轮询分配"),
]
P = {k: v for k, _, v, _, _, _ in PARAMS}
HOLIDAYS = ["2026-04-04", "2026-04-05", "2026-04-06"]   # 虚构：春季调休假

VALID_TYPES = ("电话", "面谈", "带看")
VALID_MIN = 10


def add_days(d, n, holiday_counted=True):
    """加 n 天。holiday_counted=False 时跳过节假日（顺延）。"""
    if holiday_counted or n <= 0:
        return d + timedelta(days=n)
    step = 1 if n > 0 else -1
    left, cur = abs(n), d
    while left:
        cur += timedelta(days=step)
        if cur.isoformat() not in HOLIDAYS and cur.weekday() < 5:
            left -= 1
    return cur


def valid_followups(c, drop_deleted=True):
    out = []
    for f in c.get("followups", []):
        if drop_deleted and f.get("deleted"):
            continue
        if f["type"] in VALID_TYPES and f["chars"] >= VALID_MIN:
            out.append(f["d"])
    return out


def evaluate(c):
    hc = bool(c.get("holiday_counted", True))
    protect = P["viewed_protect_days"] if c.get("viewed") else P["new_protect_days"]
    p_end = add_days(c["assign"], protect, hc)
    if P["quoted_no_recycle"] and c.get("stage") == "报价中":
        return dict(protect_days=protect, protect_end=p_end.isoformat(),
                    last_valid="（不适用）", base_date="（不适用）",
                    public_date="不自动回收", reason="阶段为「报价中」，按规则不自动回收",
                    valid_count=len(valid_followups(c)))
    vf = valid_followups(c)
    last = max(vf) if vf else None
    base = p_end if last is None or last < p_end else last
    pub = add_days(base, P["no_followup_days"], hc)
    if last is None:
        why = "保护期内无任何有效跟进，从保护期结束日 %s 起算 %d 天" % (p_end.isoformat(), P["no_followup_days"])
    elif last < p_end:
        why = "最后有效跟进 %s 落在保护期内，从保护期结束日 %s 起算 %d 天" % (
            last.isoformat(), p_end.isoformat(), P["no_followup_days"])
    else:
        why = "最后有效跟进 %s 在保护期之后，从该日起算 %d 天" % (last.isoformat(), P["no_followup_days"])
    return dict(protect_days=protect, protect_end=p_end.isoformat(),
                last_valid=(last.isoformat() if last else "无"), base_date=base.isoformat(),
                public_date=pub.isoformat(), reason=why, valid_count=len(vf))


def fmt_followups(c):
    segs = []
    for f in c.get("followups", []):
        tag = "【已删除】" if f.get("deleted") else ""
        segs.append("%s %s(%d字)%s" % (f["d"].isoformat(), f["type"], f["chars"], tag))
    return "；".join(segs) or "（无跟进记录）"


D = date

STATES = [("NEW", "新线索保护期"), ("HAND", "私海跟进中"), ("SOON", "即将回收"),
          ("POOL", "公海"), ("SIGN", "已签约")]
EDGES = [
    ("NEW", "HAND", "分配后负责人首次跟进（或直接补录跟进记录）"),
    ("NEW", "SOON", "保护期结束前 2 天仍未跟进 → 进入即将回收"),
    ("HAND", "SOON", "距最后有效跟进 ≥ 5 天（回收阈值 7 天 − 提前 2 天）"),
    ("SOON", "HAND", "在回收前产生新的有效跟进（电话/面谈/带看且 ≥10 字）"),
    ("SOON", "POOL", "满 7 天无有效跟进 或 保护期结束 + 7 天（自动回收）"),
    ("HAND", "POOL", "离职/调岗超 24 小时未转移；或领取后 24 小时未首次跟进"),
    ("HAND", "SIGN", "客户签约"),
    ("POOL", "HAND", "被领取（原负责人 7 天冷却期内不可领回）"),
    ("POOL", "SIGN", "公海线索直接成交"),
    ("SOON", "SIGN", "即将回收期间成交"),
]
CATS = [
    ("G1", "保护期内无跟进，按保护期结束日 + 阈值进入公海"),
    ("G2", "保护期内有有效跟进"),
    ("G3", "已带看线索保护期延长到 30 天"),
    ("G4", "报价中阶段不自动回收"),
    ("G5", "跟进内容不足 10 字不算有效跟进"),
    ("G6", "跟进记录被删除后重新计算"),
    ("G7", "节假日不计入时日期顺延"),
    ("G8", "保护期最后一天跟进（边界）"),
]

CASES = [
    dict(id="Q01", cats=["G1"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[], scene="3 月 2 日分配新线索，全程无任何跟进记录"),
    dict(id="Q02", cats=["G2"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[dict(d=D(2026, 3, 5), type="电话", chars=42),
                    dict(d=D(2026, 3, 25), type="面谈", chars=88)],
         scene="3 月 2 日分配，3 月 5 日电话（保护期内）、**3 月 25 日面谈（保护期后）**，之后无跟进"),
    dict(id="Q03", cats=["G3"], assign=D(2026, 3, 2), viewed=True, stage="跟进中",
         followups=[dict(d=D(2026, 3, 6), type="带看", chars=120)],
         scene="3 月 2 日分配，3 月 6 日已带看 → 保护期延长到 30 天"),
    dict(id="Q04", cats=["G4"], assign=D(2026, 3, 2), viewed=True, stage="报价中",
         followups=[dict(d=D(2026, 3, 6), type="带看", chars=120),
                    dict(d=D(2026, 3, 9), type="电话", chars=30)],
         scene="已带看并进入「报价中」阶段，即使长期无跟进也不自动回收"),
    dict(id="Q05", cats=["G5"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[dict(d=D(2026, 3, 4), type="电话", chars=35),
                    dict(d=D(2026, 3, 20), type="电话", chars=6)],
         scene="3 月 20 日有一条仅 6 字的电话记录，**不足 10 字不算有效**，仍按 3 月 4 日算"),
    dict(id="Q06", cats=["G6"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[dict(d=D(2026, 3, 4), type="电话", chars=35),
                    dict(d=D(2026, 3, 22), type="面谈", chars=64, deleted=True)],
         scene="3 月 22 日的面谈记录**被删除**，按剩余记录重算，进入公海日期提前"),
    dict(id="Q07", cats=["G7"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[dict(d=D(2026, 3, 5), type="电话", chars=42)],
         holiday_counted=False,
         scene="同一时间轴，但把「节假日不计入」打开（4 月 4~6 日为虚构假日）"),
    dict(id="Q08", cats=["G8"], assign=D(2026, 3, 2), viewed=False, stage="跟进中",
         followups=[dict(d=D(2026, 3, 17), type="面谈", chars=55)],
         scene="保护期最后一天（第 15 天，3 月 17 日）跟进，验证边界归属"),
]

COLS = ["example_id", "scene", "assign_date", "viewed", "stage", "holidays",
        "followup_timeline", "protect_days", "protect_end", "last_valid",
        "expected_base_date", "expected_public_date", "expected_valid_count",
        "expected_reason"]


def case_id(c):
    return c["id"]


def cats_of(c):
    return c["cats"]


def row_of(c):
    e = evaluate(c)
    r = dict(example_id=c["id"], scene=c["scene"], assign_date=c["assign"].isoformat(),
             viewed=("true" if c.get("viewed") else "false"), stage=c["stage"],
             holidays=("计入" if c.get("holiday_counted", True) else "不计入（顺延）"),
             followup_timeline=fmt_followups(c), protect_days=e["protect_days"],
             protect_end=e["protect_end"], last_valid=e["last_valid"])
    r["expected_base_date"] = e["base_date"]
    r["expected_public_date"] = e["public_date"]
    r["expected_valid_count"] = e["valid_count"]
    r["expected_reason"] = e["reason"]
    return {k: r[k] for k in COLS}
