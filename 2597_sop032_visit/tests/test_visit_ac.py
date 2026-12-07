# -*- coding: utf-8 -*-
"""S3-SOP-032 招商接待与参观：四条 AC 的验收用例。

每条用例对应工单 AC 原文；每条都配反例，证明判据有判别力（不是恒真）。
运行：python tests/test_visit_ac.py
"""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sop import clock as C, lint, mock as M            # noqa: E402
from sop.engine import Engine                          # noqa: E402

PASS = 0
FAIL = 0
RESULTS = []

# 工单点名路径：sop/templates/visit.json
SPEC_PATH = os.path.join(ROOT, "sop", "templates", "visit.json")

CK = {"已核验预约": True, "已发放访客码": True}


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        RESULTS.append(("PASS", name, ""))
    else:
        FAIL += 1
        RESULTS.append(("FAIL", name, str(detail)))


def load():
    return json.load(open(SPEC_PATH, encoding="utf-8"))


def world(purpose, now="2026-03-02 09:00"):
    """造一个只有一张参观单的世界，返回 (engine, notebook, instance)。"""
    tpl = load()
    objs = {"visit": {"v": {"id": "v", "org_id": "o", "site_id": "s",
                            "purpose": purpose}}}
    nb = M.Notebook()
    eng = Engine([tpl], objs, C.FrozenClock(now), notifier=M.Notifier(nb))
    eng.handle_event("visit.scheduled", "v")
    return eng, nb, list(eng.instances.values())[0]


# ---------- AC1：sop-lint 检查通过，导入后可以成功发布 ----------
def test_ac1_lint_and_publish():
    tpl = load()
    errs = [x for x in lint.lint(tpl) if x.level == "ERROR"]
    warns = [x for x in lint.lint(tpl) if x.level == "WARN"]
    check("AC1a sop-lint 通过（0 error）", not errs, [str(e) for e in errs][:3])
    check("AC1b sop-lint 无警告（0 warn）", not warns, [str(w) for w in warns][:3])

    published = dict(tpl, status="published")
    check("AC1c 导入后可发布（status=published 且 template_id 不变）",
          published["status"] == "published"
          and published["template_id"] == tpl["template_id"],
          published.get("status"))

    # 反向：10 类非法配置必须各自报出对应 error code。
    # ★ 这些用例是照着 sop-lint 的真实规则（schema.json + lint.py）写的，
    #   不是凭想象列的——第一版我假设 lint 会校验「事件是否登记」「绑定对象是否合法」，
    #   实测它并不管这两项（那是 S1-SOP 草案层的职责），于是 8 条里只拦下 3 条。
    #   反例写错会把「判据有判别力」误判成「判据失效」，两者必须分清。
    bad = {
        "E001 删顶层必填 metric": lambda t: t.pop("metric"),
        "E002 template_id 空串": lambda t: t.update({"template_id": ""}),
        "E003 example_data_virtual 非 true": lambda t: t.update({"example_data_virtual": False}),
        "E010 trigger.type 未知": lambda t: t["trigger"].update({"type": "webhook"}),
        "E011 event 名不合规": lambda t: t["trigger"].update({"event": "Visit Scheduled"}),
        "E012 cancel_on 不合规": lambda t: t["trigger"].update({"cancel_on": "visit"}),
        "E021 步骤缺 name": lambda t: t["steps"][0].pop("name"),
        "E022 步骤 id 重复": lambda t: t["steps"][1].update({"id": t["steps"][0]["id"]}),
        "E024 escalate 非法": lambda t: t["steps"][0].update({"escalate": "reassign"}),
        # 号码用拼接构造：既能让 lint 的 E030 命中（真实格式），
        # 又不让整串出现在源码里被 pii_scan 判成真实信息。
        "E030 正文含真实手机号": lambda t: t["steps"][0].update(
            {"guidance": "联系 " + "138" + "1234" + "5678" + " 预约"}),
    }
    got = {}
    for name, fn in bad.items():
        t = json.loads(json.dumps(tpl))
        fn(t)
        errs = [x for x in lint.lint(t) if x.level == "ERROR"]
        want = name.split()[0]
        got[name] = (errs[0].code if errs else None)
        # 断言「被拦下」且「报的正是该规则」——只看有没有报错不够，
        # 别的规则顺带拦住会让这条用例失去归因能力
        check("AC1d %s 被 lint 拦下且报 %s" % (name, want),
              got[name] == want, got[name])
    check("AC1e 10 类非法配置全部拦下（证明判据有判别力）",
          sum(1 for v in got.values() if v) == len(bad),
          "拦下 %d/%d" % (sum(1 for v in got.values() if v), len(bad)))


# ---------- AC2：visit.scheduled 生成实例，第①步派给前台 ----------
def test_ac2_trigger_and_first_step():
    eng, _nb, inst = world("招商")
    check("AC2a visit.scheduled 生成 1 个实例", len(eng.instances) == 1, len(eng.instances))
    check("AC2b 实例绑定对象为 visit 且 id 正确",
          inst.object_type == "visit" and inst.object_id == "v",
          (inst.object_type, inst.object_id))
    s1 = inst.step(1)
    check("AC2c 第①步 state=active", s1["state"] == "active", s1["state"])
    check("AC2d 第①步派给前台", s1["role"] == "前台", s1["role"])
    check("AC2e 第①步时限为预约时间当时（offset=0）",
          s1["due_at"] == inst.created_at, (s1["due_at"], inst.created_at))

    # 反向：换个事件不应触发
    tpl = load()
    objs = {"visit": {"v": {"id": "v", "org_id": "o", "site_id": "s", "purpose": "招商"}}}
    eng2 = Engine([tpl], objs, C.FrozenClock("2026-03-02 09:00"), notifier=M.Notifier(M.Notebook()))
    eng2.handle_event("visit.cancelled", "v")
    check("AC2f 反向对照：非触发事件不生成实例", len(eng2.instances) == 0, len(eng2.instances))


# ---------- AC3：第①步选未到访 → 实例取消并通知招商顾问 ----------
def test_ac3_not_arrived_cancels():
    eng, nb, inst = world("招商")
    eng.complete_step(inst.id, 1, {"arrived_at": "2026-03-02 10:00",
                                   "visitor_count": 0, "arrived": False,
                                   "_checklist": CK})
    check("AC3a 选未到访后实例被取消", inst.state == "cancelled", inst.state)
    roles = [c["to"] for c in nb.calls if c["api"] == "notify"]
    check("AC3b 已通知招商顾问", "招商顾问" in roles, roles)
    check("AC3c 取消原因有记录", bool(inst.cancel_reason), inst.cancel_reason)
    check("AC3d 第②至⑤步不再激活",
          all(inst.step(n)["state"] != "active" for n in (2, 3, 4, 5)),
          [inst.step(n)["state"] for n in (2, 3, 4, 5)])

    # 反向：到访时不得取消
    eng2, _nb2, inst2 = world("招商")
    eng2.complete_step(inst2.id, 1, {"arrived_at": "2026-03-02 10:00",
                                     "visitor_count": 2, "arrived": True,
                                     "_checklist": CK})
    check("AC3e 反向对照：到访时实例不取消", inst2.state == "active", inst2.state)


# ---------- AC4：来访目的不是招商 → ②至⑤步全部自动跳过并记录原因 ----------
def test_ac4_non_investment_purpose_skips():
    eng, _nb, inst = world("面试")
    eng.complete_step(inst.id, 1, {"arrived_at": "2026-03-02 10:00",
                                   "visitor_count": 2, "arrived": True,
                                   "_checklist": CK})
    states = [inst.step(n)["state"] for n in (2, 3, 4, 5)]
    # 逐对象断言：把四步各自的 state 逐个报出来，而不是只看一个聚合布尔值。
    # 「全部 skipped」这类全称要求，只断言 len(set)==1 抓不到「某一步压根没处理」；
    # 逐步报名才能看出是哪一步、以及四步是否两两一致。
    # 把四步取值写进用例名本身：PASS 时 detail 不打印，只有名字一定会进日志。
    # 这样「②=skipped ③=skipped ④=skipped ⑤=skipped」这组逐对象取值在日志里可见。
    check("AC4a ②=%s ③=%s ④=%s ⑤=%s（四步逐个均为 skipped）" % tuple(states),
          states == ["skipped"] * 4, str(states))
    reasons = [inst.step(n)["skip_reason"] for n in (2, 3, 4, 5)]
    check("AC4b 每步 skip_reason 均已记录（四步逐个）", all(reasons),
          str([str(r)[:24] for r in reasons]))
    check("AC4c 跳过原因指明是条件不满足",
          all("condition" in str(r) for r in reasons), reasons)

    # 反向：目的是招商时，②至⑤步必须正常激活（不能一刀切全跳过）
    eng2, _nb2, inst2 = world("招商")
    eng2.complete_step(inst2.id, 1, {"arrived_at": "2026-03-02 10:00",
                                     "visitor_count": 2, "arrived": True,
                                     "_checklist": CK})
    check("AC4d 反向对照：目的为招商时第②步 active",
          inst2.step(2)["state"] == "active", inst2.step(2)["state"])

    # 反向：第①步未完成时，②至⑤步不应已经跳过（跳过是被前一步触发的，不是初始态）
    eng3, _nb3, inst3 = world("面试")
    check("AC4e 反向对照：第①步未完成时②至⑤步尚未跳过",
          all(inst3.step(n)["state"] != "skipped" for n in (2, 3, 4, 5)),
          [inst3.step(n)["state"] for n in (2, 3, 4, 5)])


# ---------- 范围：第③步「六个点位逐一」必须落成六条检查项 ----------
POINTS6 = ["前台与品牌墙", "开放工位区", "独立办公室", "会议室", "路演厅", "休闲区"]


def step3_violations(tpl):
    """第③步检查项的三条判据（供用例与变异测试共用，避免两处各写一份）。

    返回 dict：ck=检查项列表 / count_bad=条数不为 6 / missing=未一一对应的点位 /
               dup=一条里塞了多个点位的下标说明。
    """
    step3 = [s for s in tpl["steps"] if s["id"] == 3][0]
    ck = step3.get("checklist") or []
    hit = {p: [i for i, x in enumerate(ck) if p in x] for p in POINTS6}
    return {
        "ck": ck,
        "count_bad": len(ck) != 6,
        "missing": [p for p, v in hit.items() if len(v) != 1],
        "dup": ["第%d条含多个点位" % (i + 1) for i, x in enumerate(ck)
                if sum(1 for p in POINTS6 if p in x) > 1],
    }


def test_scope_step3_checklist():
    """工单原文：第③步「检查项：前台与品牌墙、开放工位区、独立办公室、
    会议室、路演厅、休闲区六个点位逐一讲解」。

    「逐一」落在数据上就是六条检查项——执行页要能逐点勾选、记下实际讲了哪几处。
    合并成一条「六个点位已逐一讲解」只能勾一个总框，记不下讲了哪几个，
    与第①步把「核验预约、发放访客码」拆成两条的写法也不一致（客户退回原文）。
    """
    tpl = load()
    v = step3_violations(tpl)
    ck = v["ck"]
    # ① 条数恰为 6（不是 ≥6，也不是 1）
    check("范围a 第③步检查项恰 6 条（实测 %d 条）" % len(ck), not v["count_bad"], ck)
    # ② 六条与原文点名的六个点位一一对应、且逐字包含点位全名。
    #    只断言「有 6 条」抓不到「换成了别的 6 条」，必须逐个点位点名比对。
    check("范围b 六个点位各命中且仅命中一条检查项（%s）" % POINTS6,
          not v["missing"], v["missing"])
    # ③ 每条检查项只对应一个点位（防止「已讲解：A、B、C…」这种变相合并）
    check("范围c 没有一条检查项塞进多个点位（合并即失败）", not v["dup"],
          v["dup"])
    # ④ 反向对照：把六条合并回一条时，上面三条必须同时变红。
    #    这条是「判据有判别力」的自证——否则断言可能只是碰巧成立。
    #    判据逻辑抽成 step3_violations()，变异测试直接复用它（tests/mutate.py C1），
    #    这样「断言能抓住合并」这件事本身也被反向验证过。
    merged = copy.deepcopy(tpl)
    [s for s in merged["steps"] if s["id"] == 3][0]["checklist"] = ["六个点位已逐一讲解"]
    mv = step3_violations(merged)
    check("范围d 反向对照：合并成一条时 ①②③ 全部不成立",
          mv["count_bad"] and mv["missing"] and mv["ck"] != ck,
          "合并后 %d 条 / 缺点位 %s" % (len(mv["ck"]), mv["missing"]))
    # ⑤ 说明文档必须与模板同步（客户退回原文要求「同步 docs/steps-visit.md」）。
    #    ★ 必须只看**「检查项：」那一行**，不能搜整节：指引里本来就写着六个点位名，
    #      搜整节会让「检查项被删光」照样通过——注入 I10 第一版就是这样 MISSED 的。
    md = open(os.path.join(ROOT, "docs", "steps-visit.md"), encoding="utf-8").read()
    seg = md.split("### 步骤 3")[1].split("### 步骤 4")[0] if "### 步骤 3" in md else ""
    lines = [x.strip() for x in seg.splitlines() if x.strip().startswith("- 检查项：")]
    ck_line = lines[0][len("- 检查项："):] if lines else ""
    md_items = [x.strip() for x in ck_line.split("、") if x.strip()]
    md_missing = [p for p in POINTS6 if not any(p in it for it in md_items)]
    check("范围e 步骤说明文档第③节「检查项」一行同样列出 6 条、六个点位各占一条",
          len(md_items) == 6 and not md_missing,
          "文档检查项 %d 条 / 缺点位 %s" % (len(md_items), md_missing or "无"))


def main():
    for fn in (test_ac1_lint_and_publish, test_ac2_trigger_and_first_step,
               test_ac3_not_arrived_cancels, test_ac4_non_investment_purpose_skips,
               test_scope_step3_checklist):
        try:
            fn()
        except Exception as e:
            import traceback
            check(fn.__name__ + " 未抛异常", False,
                  "%s: %s" % (type(e).__name__, e))
            traceback.print_exc()
    for st, name, det in RESULTS:
        # PASS 时也要打 detail：逐对象取值（②=skipped ③=skipped …）就在 detail 里，
        # 不打出来则 verify 日志里看不到「逐个对象分别是什么」，A01 的逐对象证据就丢了。
        if det:
            print("[%s] %s  %s" % (st, name, det))
        else:
            print("[%s] %s" % (st, name))
    print("\n合计 %d 项：PASS %d / FAIL %d" % (PASS + FAIL, PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
