# -*- coding: utf-8 -*-
"""参数模板 Excel。"""
import os

import engine as E
from kitlib import xlsx


def write_extras(docs):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "参数表"
    ws.append(["参数名", "默认值", "单位", "可调范围", "说明"])
    for _, name, dv, unit, rng, note in E.PARAMS:
        ws.append([name, dv, unit, rng, note])

    ws2 = wb.create_sheet("状态与流转")
    ws2.append(["状态代号", "状态名", "含义"])
    desc = {"NEW": "线索刚分配，处于保护期内，仅负责人可跟进",
            "HAND": "保护期结束且仍在跟进中，按无有效跟进阈值监控",
            "SOON": "距触发回收不足 2 天，进入回收前提醒窗口",
            "POOL": "已回收进公海，可按每日领取上限领取",
            "SIGN": "客户已签约，终态"}
    for k, n in E.STATES:
        ws2.append([k, n, desc[k]])

    ws3 = wb.create_sheet("流转条件")
    ws3.append(["起点", "终点", "条件"])
    for a, b, cond in E.EDGES:
        ws3.append([a, b, cond])

    ws4 = wb.create_sheet("说明")
    for line in ["节假日默认计入天数；配置为 0 时按工作日顺延（虚构假日：%s）。" % "、".join(E.HOLIDAYS),
                 "跟进记录被删除后默认重新计算，以剩余的最后有效跟进日重新起算。",
                 "有效跟进 = 电话/面谈/带看 且内容不少于 10 字。",
                 "全部参数值、日期、企业与人员信息均为虚构；不含真实客户信息。",
                 "本表由 pkg/extras.py 生成，重跑 python tools/gen.py 可完整复现。"]:
        ws4.append([line])

    p = os.path.join(docs, "pool_params.xlsx")
    wb.save(p)
    xlsx.normalize(p)
    return [p]
