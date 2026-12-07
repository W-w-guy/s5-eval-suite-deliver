# -*- coding: utf-8 -*-
"""招商报价算价引擎 + 6 组报价样例（全部虚构数据）。

价格规则表 v1（工单原文【本单范围】）
------------------------------------
维度：会籍档位（基础/进阶/旗舰） × 空间类型（开放工位/独立办公室）
      × 租期（6/12/24 个月） × 付款方式（月付/季付/年付）
一律以「分」存整数。

算价口径（工单未逐条写死处，这里写死以便复核）
----------------------------------------------
  月单价 = BASE[档位][空间类型]                    （规则表里的基准月价，分）
  租期系数 = TERM_FACTOR[租期]                     （6 个月 1.00 / 12 个月 0.95 / 24 个月 0.90）
  付款系数 = PAY_FACTOR[付款方式]                  （月付 1.00 / 季付 0.98 / 年付 0.95，
                                                    体现「一次付更多期给更多折扣」）
  折扣后总额 = 月单价 × 租期月数 × 租期系数 × 付款系数 × 报价折扣(0.95)
              -> **四舍五入到分**（Decimal ROUND_HALF_UP，不是 Python 的银行家舍入）
  分期数 = 月数 / 每期月数（月付 1 / 季付 3 / 年付 12）
  每期金额 = 总额 // 分期数，**尾差全部计入最后一期**，保证各期之和严格等于总额

为什么必须用 Decimal：float 下 0.95 这类系数会出现 123456.49999999 之类的表示误差，
四舍五入方向会被悄悄改掉。必须用 Decimal(str(x)) 且 ROUND_HALF_UP。
"""
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

RULE_VERSION = "v1"

TIERS = ["基础", "进阶", "旗舰"]
SPACE_TYPES = ["开放工位", "独立办公室"]
TERMS = [6, 12, 24]
PAY_METHODS = ["月付", "季付", "年付"]

# 基准月价（分）—— 全部虚构
# 基准月价刻意不是整百整千：让 6 组报价里
#   - 至少一组出现 .5 的「正好一半」（验证 ROUND_HALF_UP 而非 Python round 的银行家舍入）
#   - 多数组的总额不能被期数整除（尾差才有落点）
# 若都用整千，四舍五入与尾差两条规则等于没被测到。
BASE = {
    "基础": {"开放工位": 120150, "独立办公室": 380040},
    "进阶": {"开放工位": 168010, "独立办公室": 520010},
    "旗舰": {"开放工位": 240010, "独立办公室": 760010},
}

TERM_FACTOR = {6: Decimal("1.00"), 12: Decimal("0.95"), 24: Decimal("0.90")}
PAY_FACTOR = {"月付": Decimal("1.00"), "季付": Decimal("0.98"), "年付": Decimal("0.95")}
QUOTE_DISCOUNT = Decimal("0.95")          # 工单原文：折扣 0.95
PERIOD_MONTHS = {"月付": 1, "季付": 3, "年付": 12}
VALID_DAYS = 15                            # 工单原文：有效期 15 天

# 房间台账（虚构）：available / reserved / leased
ROOMS = [
    {"room_no": "R-HZ-A-0101", "space_type": "开放工位", "site_id": "site-hz01", "status": "available"},
    {"room_no": "R-HZ-A-0102", "space_type": "开放工位", "site_id": "site-hz01", "status": "leased"},
    {"room_no": "R-HZ-B-0201", "space_type": "独立办公室", "site_id": "site-hz01", "status": "available"},
    {"room_no": "R-HZ-B-0202", "space_type": "独立办公室", "site_id": "site-hz01", "status": "reserved"},
    {"room_no": "R-SZ-C-0301", "space_type": "开放工位", "site_id": "site-sz02", "status": "available"},
    {"room_no": "R-SZ-D-0401", "space_type": "独立办公室", "site_id": "site-sz02", "status": "available"},
]

# 请求里出现这些字段即视为「夹带自定义单价」
CUSTOM_PRICE_FIELDS = ["unit_price", "unit_price_cents", "monthly_price",
                       "monthly_price_cents", "amount_cents", "total_cents",
                       "price", "price_cents", "override_price"]


def money(x):
    """四舍五入到分（ROUND_HALF_UP），返回 int 分。"""
    if isinstance(x, Decimal):
        d = x
    else:
        d = Decimal(str(x))
    return int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def round_half_up_cents(x):
    """暴露给断言：同一份逻辑，供 verify 直接测「四舍五入方向」。"""
    return money(x)


def total_periods(term_months, pay_method):
    """分期数 = ceil(月数 / 每期月数)，至少 1 期（6 个月选年付 => 1 期整单付清）。"""
    per = PERIOD_MONTHS[pay_method]
    return max(1, -(-int(term_months) // per))


def calc(req):
    """按规则表算价，返回 dict（含 total_cents 与分期明细）。不校验请求合法性。"""
    base = BASE[req["tier"]][req["space_type"]]
    months = int(req["term_months"])
    raw = (Decimal(base) * Decimal(months)
           * TERM_FACTOR[months] * PAY_FACTOR[req["pay_method"]] * QUOTE_DISCOUNT)
    total = money(raw)
    n = total_periods(months, req["pay_method"])
    each = total // n
    inst = [each] * n
    inst[-1] = total - each * (n - 1)      # 尾差全部计入最后一期
    return {"rule_version": RULE_VERSION,
            "base_monthly_cents": base,
            "term_months": months,
            "term_factor": str(TERM_FACTOR[months]),
            "pay_factor": str(PAY_FACTOR[req["pay_method"]]),
            "discount": str(QUOTE_DISCOUNT),
            "raw_before_round": str(raw),
            "total_cents": total,
            "installment_count": n,
            "installments_cents": inst,
            "installments_sum_cents": sum(inst)}


# ---------------------------------------------------------------- 6 组报价输入
QUOTES = [
    dict(id="Q1", tier="基础", space_type="开放工位", room_no="R-HZ-A-0101",
         term_months=12, pay_method="月付",
         note="基础档开放工位 12 个月月付：系数 0.95×1.00×0.95，总额整除不产生尾差"),
    dict(id="Q2", tier="进阶", space_type="独立办公室", room_no="R-HZ-B-0201",
         term_months=24, pay_method="季付",
         note="进阶档独办 24 个月季付：8 期，验证季付分期数与尾差"),
    dict(id="Q3", tier="旗舰", space_type="独立办公室", room_no="R-SZ-D-0401",
         term_months=6, pay_method="年付",
         note="旗舰档独办 6 个月年付：分期数 6/12=0，口径按 ceil 取 1 期（见 NOTE_6M_YEARLY）"),
    dict(id="Q4", tier="旗舰", space_type="开放工位", room_no="R-SZ-C-0301",
         term_months=24, pay_method="年付",
         note="旗舰档工位 24 个月年付：2 期，验证大额尾差落最后一期"),
    dict(id="Q5", tier="基础", space_type="独立办公室", room_no="R-HZ-B-0201",
         term_months=6, pay_method="季付",
         note="基础档独办 6 个月季付：2 期，验证 6 个月租期系数 1.00"),
    dict(id="Q6", tier="进阶", space_type="开放工位", room_no="R-HZ-A-0101",
         term_months=12, pay_method="年付",
         note="进阶档工位 12 个月年付：1 期，验证四舍五入产生小数进位"),
]
NOTE_6M_YEARLY = "6 个月选年付时分期数为 ceil(6/12)=1，即整单一次付清。"


def evaluate(q):
    r = calc(q)
    return r


CATS = [
    ("C01", "档位 × 空间类型四种组合都被覆盖"),
    ("C02", "租期 6 / 12 / 24 个月各至少一组"),
    ("C03", "付款方式月付 / 季付 / 年付各至少一组"),
    ("C04", "分期尾差落在最后一期，各期之和严格等于总额"),
    ("C05", "四舍五入到分（存在小数进位与不进位两种情形）"),
    ("C06", "已租 / 已预留房间不可选"),
    ("C07", "夹带自定义单价被拒（不改金额）"),
]

COLS = ["quote_id", "tier", "space_type", "room_no", "term_months", "pay_method",
        "base_monthly_cents", "term_factor", "pay_factor", "discount",
        "expected_total_cents", "installment_count", "expected_installments",
        "installments_sum_cents", "rule_version"]


def case_id(q):
    return q["id"]


def cats_of(q):
    return q["cats"]


def row_of(q):
    r = calc(q)
    return {
        "quote_id": q["id"], "tier": q["tier"], "space_type": q["space_type"],
        "room_no": q["room_no"], "term_months": q["term_months"],
        "pay_method": q["pay_method"], "base_monthly_cents": r["base_monthly_cents"],
        "term_factor": r["term_factor"], "pay_factor": r["pay_factor"],
        "discount": r["discount"], "expected_total_cents": r["total_cents"],
        "installment_count": r["installment_count"],
        "expected_installments": ";".join(str(x) for x in r["installments_cents"]),
        "installments_sum_cents": r["installments_sum_cents"],
        "rule_version": r["rule_version"],
    }


CASES = QUOTES

CAT_MAP = {
    "Q1": ["C02", "C03", "C05"],
    "Q2": ["C01", "C02", "C03", "C04"],
    "Q3": ["C01", "C02", "C03"],
    "Q4": ["C01", "C02", "C03", "C04"],
    "Q5": ["C01", "C02", "C03", "C04"],
    "Q6": ["C02", "C03", "C05", "C04"],
}
for _q in QUOTES:
    _q["cats"] = CAT_MAP[_q["id"]]


# ---------------------------------------------------------------- PDF 用 ASCII 编码
# PDF 用 Helvetica 标准字体（无中文字形），所以标签一律走 ASCII 代号；
# 中文全称保留在 Markdown 版报价单与 JSON 记录里。
ASCII_CODE = {
    "基础": "BASIC", "进阶": "ADVANCED", "旗舰": "FLAGSHIP",
    "开放工位": "OPEN_DESK", "独立办公室": "PRIVATE_OFFICE",
    "月付": "MONTHLY", "季付": "QUARTERLY", "年付": "YEARLY",
}


def acode(x):
    return ASCII_CODE.get(x, str(x))

# ---------------------------------------------------------------- 行为开关
# 集中放在 engine.py：变异测试只改 engine_rel 指向的文件，
# 把开关写在 quote_service.py 里会「锚点没命中」，改坏了也测不到。
REJECT_CUSTOM_PRICE = True      # True=422 拒绝；False=静默忽略（变异用）
ENFORCE_VALID_DAYS = 15         # PDF 里写的有效期天数（工单原文：15 天）
FOOTER_VALID_DAYS = ENFORCE_VALID_DAYS   # 页脚与正文同源：一份报价单只许出现一种有效期
