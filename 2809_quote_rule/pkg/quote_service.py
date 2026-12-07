# -*- coding: utf-8 -*-
"""报价服务：预览算价 / 生成报价单 PDF / 房间可选性 / 夹带自定义单价拦截。

接口语义对齐工单步骤（Playwright 只是驱动前端，逻辑在这里）：
  preview(req)  -> 金额（页面与 POST /api/sales/quotes/preview 返回同一个数）
  create(req)   -> 报价记录 + PDF 字节（含报价编号、有效期 15 天、总价与分期明细）
  房间状态三态：available 可选 / reserved 已预留不可选 / leased 已租不可选

夹带自定义单价：请求里出现 CUSTOM_PRICE_FIELDS 任一字段即返回 422，**不静默忽略**。
理由：忽略会让「前端被篡改」这件事无声无息地过去；422 才能让联调方立刻发现。
（工单原文允许「被忽略或返回 422」，这里选后者并在 README 里写明。）
"""
import pdfwriter
import engine as E


class QuoteError(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def room_of(room_no):
    for r in E.ROOMS:
        if r["room_no"] == room_no:
            return r
    return None


def validate(req):
    """返回错误列表（空=通过）。错误项 (status, code, detail)。"""
    errs = []
    if not isinstance(req, dict):
        return [(400, "BAD_REQUEST", "请求必须是 JSON 对象")]
    for f in E.CUSTOM_PRICE_FIELDS:
        if E.REJECT_CUSTOM_PRICE and f in req:
            errs.append((422, "CUSTOM_PRICE_NOT_ALLOWED",
                         "请求中出现自定义单价字段 %s：价格只能来自规则表 %s"
                         % (f, E.RULE_VERSION)))
            break
    for f, allowed in (("tier", E.TIERS), ("space_type", E.SPACE_TYPES),
                       ("pay_method", E.PAY_METHODS)):
        if req.get(f) not in allowed:
            errs.append((422, "BAD_FIELD", "%s 取值 %r 不在允许集合 %s 内"
                         % (f, req.get(f), allowed)))
    if req.get("term_months") not in E.TERMS:
        errs.append((422, "BAD_FIELD", "term_months 必须是 %s 之一" % E.TERMS))
    room = room_of(req.get("room_no"))
    if room is None:
        errs.append((404, "ROOM_NOT_FOUND", "房间 %r 不存在" % req.get("room_no")))
    else:
        if room["status"] != "available":
            errs.append((422, "ROOM_NOT_SELECTABLE",
                         "房间 %s 当前状态为 %s，不可选" % (room["room_no"], room["status"])))
        elif room["space_type"] != req.get("space_type"):
            errs.append((422, "SPACE_TYPE_MISMATCH",
                         "房间 %s 是 %s，与请求的 %s 不一致"
                         % (room["room_no"], room["space_type"], req.get("space_type"))))
    if not errs and req.get("discount") is not None:
        if str(req.get("discount")) != str(E.QUOTE_DISCOUNT):
            errs.append((422, "DISCOUNT_NOT_ALLOWED",
                         "本单按规则表固定折扣 %s，请求的 %r 不被接受"
                         % (E.QUOTE_DISCOUNT, req.get("discount"))))
    return errs


def preview(req):
    """预览算价：先校验再算，任何非法请求都不返回金额。"""
    errs = validate(req)
    if errs:
        st, code, detail = errs[0]
        raise QuoteError(st, code, detail)
    r = E.calc(req)
    return {"quote_no": None, "rule_version": r["rule_version"],
            "total_cents": r["total_cents"],
            "installment_count": r["installment_count"],
            "installments_cents": r["installments_cents"]}


def quote_no_for(seq):
    return "QT-2026-%04d" % seq


def build_pdf_lines(qid, req, r, quote_no):
    """报价单 PDF 的文本行（中文，配套内嵌 Noto Sans SC 子集字体）。"""
    L = ["报价单 / QUOTATION  %s" % quote_no,
         "",
         "报价编号：%s" % quote_no,
         "规则表版本：%s" % r["rule_version"],
         "有效期：%d 天" % E.ENFORCE_VALID_DAYS,
         "房间编号：%s" % req["room_no"],
         "会籍档位：%s    空间类型：%s" % (req["tier"], req["space_type"]),
         "租期：%d 个月    付款方式：%s" % (r["term_months"], req["pay_method"]),
         "基准月价：%d 分" % r["base_monthly_cents"],
         "计价系数：租期 %s × 付款 %s × 折扣 %s"
         % (r["term_factor"], r["pay_factor"], r["discount"]),
         "",
         "报价总额：%d 分（%.2f 元）" % (r["total_cents"], r["total_cents"] / 100.0),
         "",
         "分期明细（共 %d 期，尾差计入最后一期）：" % r["installment_count"]]
    for i, amt in enumerate(r["installments_cents"], 1):
        L.append("    第 %02d 期     %d 分" % (i, amt))
    L.append("    合计         %d 分" % r["installments_sum_cents"])
    L.append("")
    # 页脚天数与正文同源（都取 ENFORCE_VALID_DAYS），一份报价单上只出现一种有效期。
    L.append("金额单位：分。本报价单 %d 天内有效，最终以双方签署的合同为准。"
             % E.FOOTER_VALID_DAYS)
    L.append("本单据所载数据为虚构示例，不含任何真实个人信息或企业信息。")
    return L


def create(req, seq=1):
    """生成报价记录与 PDF。返回 (record, pdf_bytes)。"""
    errs = validate(req)
    if errs:
        st, code, detail = errs[0]
        raise QuoteError(st, code, detail)
    r = E.calc(req)
    quote_no = quote_no_for(seq)
    lines = build_pdf_lines(None, req, r, quote_no)
    data = pdfwriter.build_pdf(lines, title="报价单 %s" % quote_no)
    record = {"quote_no": quote_no, "rule_version": r["rule_version"],
              "room_no": req["room_no"], "tier": req["tier"],
              "space_type": req["space_type"], "term_months": r["term_months"],
              "pay_method": req["pay_method"], "valid_days": E.VALID_DAYS,
              "total_cents": r["total_cents"],
              "installment_count": r["installment_count"],
              "installments_cents": r["installments_cents"],
              "installments_sum_cents": r["installments_sum_cents"]}
    return record, data


def selectable_rooms(space_type=None):
    """页面「可选房间」清单：只有 available 的才出现在这里。"""
    out = [r for r in E.ROOMS
           if r["status"] == "available" and (space_type is None or r["space_type"] == space_type)]
    return [r["room_no"] for r in out]
