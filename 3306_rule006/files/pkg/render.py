# -*- coding: utf-8 -*-
"""公海规则说明渲染：状态流转图 + 参数表 + 8 个示例。"""
import engine as E
from kitlib import tables as T

STATES = E.STATES
EDGES = E.EDGES

def mermaid():
    L = ["```mermaid", "stateDiagram-v2"]
    for _, name in STATES:
        pass
    ids = dict(STATES)
    for k, name in STATES:
        L.append("    state \"%s\" as %s" % (name, k))
    for a, b, cond in EDGES:
        L.append("    %s --> %s : %s" % (a, b, cond))
    L += ["    note right of SOON", "        回收前第 2 天与第 1 天各提醒一次", "    end note", "```"]
    return L


def md_head():
    L = ["# 公海规则说明（自动回收、保护期与领取冷却）", "",
         "> 本文件全部参数、日期、企业与人员信息均为**虚构**，仅用于规则说明与开发对照。",
         "> 参数模板见 `pool_params.xlsx`，默认可调；判定示例见下方 8 个案例与 `pool_expected.csv`。", ""]
    L += ["## 一、状态流转图", "",
          "共 5 个状态：新线索保护期 / 私海跟进中 / 即将回收 / 公海 / 已签约。每条流转线均标注触发条件。", ""]
    L += mermaid()
    L += ["", "状态说明：", "",
          "| 代号 | 状态 | 含义 |", "| --- | --- | --- |"]
    desc = {"NEW": "线索刚分配，处于保护期内，仅负责人可跟进，不自动回收",
            "HAND": "保护期结束且仍在跟进中，按「无有效跟进阈值」监控",
            "SOON": "距触发回收不足 2 天，进入回收前提醒窗口",
            "POOL": "已回收进公海，任何人可按每日领取上限领取",
            "SIGN": "客户已签约，终态，不再回收"}
    L += ["| %s | %s | %s |" % (k, n, desc[k]) for k, n in STATES]
    L += ["", "## 二、参数表", ""]
    L += T.grid(["参数名", "默认值", "单位", "可调范围", "说明"],
                [[a, b, c, d, e] for _, a, b, c, d, e in E.PARAMS])
    L += ["", "共 %d 个参数，全部可在参数模板中调整；表中默认值为**虚构默认值**。" % len(E.PARAMS), ""]
    L += ["## 三、特殊情形处理", "",
          "1. **节假日是否计入天数**：默认**计入**（`holiday_counted = 1`），即按自然日累计；",
          "   配置为 0 时按工作日顺延，跳过周末与节假日表（本包虚构假日：%s）。" % "、".join(E.HOLIDAYS),
          "   示例 Q07 给出同一时间轴在两种配置下的差异。",
          "2. **跟进记录被删除后是否重新计算**：默认**重新计算**（`recalc_on_delete = 1`）。",
          "   删除一条有效跟进后，以剩余的「最后有效跟进日」重新起算回收阈值，进入公海日期可能提前。",
          "   示例 Q06 给出被删除前后的对比。",
          "3. **有效跟进口径**：仅「电话 / 面谈 / 带看」三种类型，且内容不少于 10 字；",
          "   不足 10 字、或其他类型（如微信留言）不重置回收计时。示例 Q05 演示。",
          "4. **报价中阶段**：进入「报价中」后停止自动回收，需人工处置。示例 Q04 演示。",
          "5. **任何情况下不允许自动通过**：回收动作只改变归属，不改变阶段与签约状态。", ""]
    return L


def md_section(c):
    e = E.evaluate(c)
    L = ["## %s（情形：%s）" % (c["id"], "、".join(c["cats"])), "",
         "场景：%s。" % c["scene"], "",
         "**线索信息与跟进时间轴**", "", "| 项 | 值 |", "| --- | --- |",
         "| 分配日 | %s |" % c["assign"].isoformat(),
         "| 是否已带看 | %s |" % ("是" if c.get("viewed") else "否"),
         "| 当前阶段 | %s |" % c["stage"],
         "| 节假日 | %s |" % ("计入天数" if c.get("holiday_counted", True) else "不计入（顺延）"),
         "| 适用保护期 | %d 天 |" % e["protect_days"],
         "| 跟进时间轴 | %s |" % E.fmt_followups(c), ""]
    i = 1
    L += ["**逐步判定**", ""]
    def n(t):
        nonlocal i
        L.append("%d. %s" % (i, t)); i += 1
    n("保护期取 %d 天（%s）→ 保护期结束日 = %s。"
      % (e["protect_days"], "已带看用延长保护期" if c.get("viewed") else "新线索默认保护期",
         e["protect_end"]))
    n("筛选有效跟进（仅电话/面谈/带看且 ≥%d 字，已删除记录剔除）→ 有效 %d 条，最后一条 = %s。"
      % (E.VALID_MIN, e["valid_count"], e["last_valid"]))
    if e["public_date"] == "不自动回收":
        n("阶段为「报价中」且开关打开 → **不自动回收**。")
    else:
        n("起算日 = max(保护期结束日 %s, 最后有效跟进 %s) = **%s**。"
          % (e["protect_end"], e["last_valid"], e["base_date"]))
        n("进公海日期 = 起算日 + %d 天 = **%s**。" % (E.P["no_followup_days"], e["public_date"]))
        n("判定理由：%s。" % e["reason"])
    L += ["", "结果：期望进入公海日期 **%s** / 起算日 **%s** / 有效跟进 **%d** 条" % (
        e["public_date"], e["base_date"], e["valid_count"]), ""]
    return L
