# -*- coding: utf-8 -*-
"""逐例 Markdown 渲染（本单唯一需要人工措辞的文件）。"""
import engine as E


def md_head():
    return ["# 招商报价算价示例集（6 组，全部虚构）", "",
            "价格规则表 v1：会籍档位（基础/进阶/旗舰）× 空间类型（开放工位/独立办公室）× "
            "租期（6/12/24 个月）× 付款方式（月付/季付/年付），金额一律以「分」存整数。", "",
            "算价口径：月单价 × 租期月数 × 租期系数 × 付款系数 × 报价折扣 0.95，"
            "**四舍五入到分**（ROUND_HALF_UP）；分期尾差**全部计入最后一期**。", "",
            "> 房间号、企业名与全部金额均为虚构；不含真实个人信息与企业信息，也不含客户名称。", ""]


def md_section(q):
    r = E.calc(q)
    L = ["## %s %s" % (q["id"], q["note"]), "",
         "| 项 | 值 |", "| --- | --- |",
         "| 覆盖类 | %s |" % " ".join(q["cats"]),
         "| 档位 / 空间类型 | %s / %s |" % (q["tier"], q["space_type"]),
         "| 房间 | `%s` |" % q["room_no"],
         "| 租期 / 付款方式 | %d 个月 / %s |" % (q["term_months"], q["pay_method"]),
         "| 基准月价（分） | %d |" % r["base_monthly_cents"],
         "| 租期系数 × 付款系数 × 折扣 | %s × %s × %s |"
         % (r["term_factor"], r["pay_factor"], r["discount"]),
         "| 取整前原始值 | %s |" % r["raw_before_round"],
         "| **总额（分）** | **%d** |" % r["total_cents"],
         "| 分期数 | %d |" % r["installment_count"], "",
         "分期明细（尾差落在最后一期）：", "",
         "| 期次 | 金额（分） |", "| --- | --- |"]
    for i, a in enumerate(r["installments_cents"], 1):
        L.append("| #%02d | %d |" % (i, a))
    L += ["| 合计 | %d |" % r["installments_sum_cents"], "",
          "各期之和 %d，与总额 %d %s。" % (
              r["installments_sum_cents"], r["total_cents"],
              "严格相等" if r["installments_sum_cents"] == r["total_cents"] else "**不相等**"), ""]
    return L
