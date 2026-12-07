# -*- coding: utf-8 -*-
"""变异测试：证明 sop-lint 与引擎对 visit 模板不是「怎么改都通过」。

A 部分：对模板注入结构性缺陷，lint 必须报出对应 ERROR code。
B 部分：改坏模板里的关键配置，引擎行为必须随之失效（测试要抓到）。

每条变异都必须被检出；未被检出的即盲区，必须修断言或补数据，不能当噪声放过。
运行：python tests/mutate.py
"""
from __future__ import annotations

import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sop import clock as C, lint, mock as M     # noqa: E402
from sop.engine import Engine                   # noqa: E402

SPEC = os.path.join(ROOT, "sop", "templates", "visit.json")
BASE = json.load(open(SPEC, encoding="utf-8"))

PASS = 0
FAIL = 0
MISSES = []


def ok(desc):
    global PASS
    PASS += 1
    print("  检出  %s" % desc)


def miss(desc):
    global FAIL
    FAIL += 1
    MISSES.append(desc)
    print("  漏检  %s  <<< 盲区" % desc)


class _Del:
    def __repr__(self):
        return "<DEL>"


DEL = _Del()


def setpath(obj, path, val):
    parts = path.split(".")
    cur = obj
    for p in parts[:-1]:
        cur = cur[int(p)] if p.isdigit() else cur[p]
    last = parts[-1]
    if last.isdigit():
        cur[int(last)] = val
    elif val is DEL:
        cur.pop(last, None)
    else:
        cur[last] = val
    return obj


def expect_error(desc, fn, want_code):
    """注入缺陷后断言 lint 报出**指定的** error code。

    只断言「有报错」不够：别的规则顺带拦住会让这条变异失去归因能力。
    """
    t = copy.deepcopy(BASE)
    fn(t)
    errs = [x for x in lint.lint(t) if x.level == "ERROR"]
    codes = [x.code for x in errs]
    if want_code in codes:
        ok("%s -> %s" % (desc, want_code))
    else:
        miss("%s（期望 %s，实得 %s）" % (desc, want_code, codes or "无"))


def build(tpl, purpose="招商"):
    objs = {"visit": {"v": {"id": "v", "org_id": "o", "site_id": "s",
                            "purpose": purpose}}}
    nb = M.Notebook()
    eng = Engine([tpl], objs, C.FrozenClock("2026-03-02 09:00"),
                 notifier=M.Notifier(nb))
    return eng, nb


CK = {"已核验预约": True, "已发放访客码": True}


def engine_mutations():
    print("\nB. 引擎行为变异（改坏配置后行为必须随之失效）")

    # B1：删掉第①步的 cancel_if → 选未到访后实例不应再被取消
    t = copy.deepcopy(BASE)
    t["steps"][0].pop("cancel_if", None)
    eng, _nb = build(t)
    eng.handle_event("visit.scheduled", "v")
    inst = list(eng.instances.values())[0]
    eng.complete_step(inst.id, 1, {"arrived_at": "x", "visitor_count": 0,
                                   "arrived": False, "_checklist": CK})
    if inst.state != "cancelled":
        ok("B1 删掉 cancel_if 后实例不再取消（说明 AC3 的取消确实来自该配置）")
    else:
        miss("B1 删掉 cancel_if 后实例仍被取消 → 取消不是由该配置驱动")

    # B2：把第②步的 condition 改成恒真 → 目的非招商时②至⑤不应再跳过
    t = copy.deepcopy(BASE)
    for s in t["steps"]:
        if s.get("conditional"):
            s["condition"] = "True"
    eng, _nb = build(t, purpose="面试")
    eng.handle_event("visit.scheduled", "v")
    inst = list(eng.instances.values())[0]
    eng.complete_step(inst.id, 1, {"arrived_at": "x", "visitor_count": 2,
                                   "arrived": True, "_checklist": CK})
    states = [inst.step(n)["state"] for n in (2, 3, 4, 5)]
    if states != ["skipped"] * 4:
        ok("B2 condition 改恒真后②至⑤不再跳过（说明 AC4 的跳过确实来自条件）")
    else:
        miss("B2 condition 改恒真后仍跳过 → 跳过不是由条件驱动")

    # B3：把第①步 role 改成招商顾问 → 「第①步派给前台」必须失效
    t = copy.deepcopy(BASE)
    t["steps"][0]["role"] = "招商顾问"
    eng, _nb = build(t)
    eng.handle_event("visit.scheduled", "v")
    inst = list(eng.instances.values())[0]
    if inst.step(1)["role"] != "前台":
        ok("B3 第①步 role 改掉后不再是前台（说明 AC2 判的是配置里的角色）")
    else:
        miss("B3 第①步 role 改掉后仍是前台 → 角色没从配置读")

    # B4：触发事件改掉 → 原事件不应再生成实例
    t = copy.deepcopy(BASE)
    t["trigger"]["event"] = "visit.rescheduled"
    eng, _nb = build(t)
    eng.handle_event("visit.scheduled", "v")
    if len(eng.instances) == 0:
        ok("B4 触发事件改掉后原事件不再生成实例（说明 AC2 的触发确实来自配置）")
    else:
        miss("B4 触发事件改掉后仍生成实例 → 触发不看配置")

    # B5：取消时通知对象去掉招商顾问 → AC3 的通知断言必须失效
    t = copy.deepcopy(BASE)
    t["steps"][0]["cancel_if"]["notify"] = ["前台"]
    eng, nb = build(t)
    eng.handle_event("visit.scheduled", "v")
    inst = list(eng.instances.values())[0]
    eng.complete_step(inst.id, 1, {"arrived_at": "x", "visitor_count": 0,
                                   "arrived": False, "_checklist": CK})
    roles = [c["to"] for c in nb.calls if c["api"] == "notify"]
    if "招商顾问" not in roles:
        ok("B5 通知对象改掉后不再通知招商顾问（说明 AC3 的通知确实来自配置）")
    else:
        miss("B5 通知对象改掉后仍通知招商顾问 → 通知方没从配置读")


def scope_mutations():
    """C. 范围类变异：客户退回意见点名的「六点位逐一」被合并时，判据必须抓住。

    为什么放这里而不是只写在用例里：用例只证明「当前配置合规」，
    不证明「配置改成合并时会被抓」。判据逻辑直接复用 tests/test_visit_ac.py
    的 step3_violations()，两处共用一个实现，避免各写一份后漂移。
    """
    import importlib.util as _iu
    _sp = _iu.spec_from_file_location(
        "t_visit", os.path.join(ROOT, "tests", "test_visit_ac.py"))
    _m = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(_m)
    print("\nC. 范围类变异（第③步六点位逐一）")

    t = copy.deepcopy(BASE)
    [x for x in t["steps"] if x["id"] == 3][0]["checklist"] = ["六个点位已逐一讲解"]
    v = _m.step3_violations(t)
    if v["count_bad"] and v["missing"]:
        ok("C1 合并成一条检查项后 条数/点位 两条判据同时报错（说明「逐一」真的落在数据上）")
    else:
        miss("C1 合并成一条后判据仍通过 → 「六点位逐一」没有被真正校验")

    t = copy.deepcopy(BASE)
    [x for x in t["steps"] if x["id"] == 3][0]["checklist"] = [
        "已讲解：前台与品牌墙", "已讲解：开放工位区", "已讲解：独立办公室",
        "已讲解：会议室", "已讲解：路演厅", "已讲解：前台接待台"]
    v = _m.step3_violations(t)
    if v["missing"]:
        ok("C2 把第六个点位换成别的地点后 点位判据报错（说明逐字比对点位名，不是只数条数）")
    else:
        miss("C2 换掉点位名后仍然通过 → 判据只数条数、不比对点位")


def main():
    print("=" * 66)
    print("A. 静态校验变异（visit 模板 × 结构性缺陷，期望 lint 报对应 ERROR）")
    expect_error("删掉 trigger", lambda t: setpath(t, "trigger", DEL), "E001")
    expect_error("trigger.type 改成非法值",
                 lambda t: setpath(t, "trigger.type", "cron"), "E010")
    expect_error("example_data_virtual 置 false",
                 lambda t: setpath(t, "example_data_virtual", False), "E003")
    expect_error("steps 清空", lambda t: setpath(t, "steps", []), "E020")
    expect_error("metric 换成空串", lambda t: setpath(t, "metric", ""), "E002")
    expect_error("步骤 id 重复",
                 lambda t: setpath(t, "steps.1.id", t["steps"][0]["id"]), "E022")
    expect_error("删掉第 1 步 role", lambda t: setpath(t, "steps.0.role", DEL), "E021")
    expect_error("第 1 步升级方式改成 email",
                 lambda t: setpath(t, "steps.0.escalate", "email"), "E024")
    expect_error("第 1 步时限单位改成 hour",
                 lambda t: setpath(t, "steps.0.due.unit", "hour"), "E025")
    expect_error("第 1 步时限锚点改成 made_up",
                 lambda t: setpath(t, "steps.0.due.anchor", "made_up"), "E027")
    expect_error("第 1 步 offset 改成字符串",
                 lambda t: setpath(t, "steps.0.due.offset", "soon"), "E026")
    expect_error("非条件步骤硬塞 condition",
                 lambda t: setpath(t, "steps.0.condition", "object.x == 1"), "E029")
    expect_error("事件名不合规", lambda t: setpath(t, "trigger.event", "Visit Scheduled"), "E011")
    expect_error("cancel_on 写成中文", lambda t: setpath(t, "trigger.cancel_on", "取消"), "E012")
    expect_error("第 2 步（条件步骤）删掉 condition",
                 lambda t: setpath(t, "steps.1.condition", DEL), "E028")
    # ★ PII 两条：号码/邮箱必须用「真实格式」才触发 E030，
    #   但整串不能出现在源码里（否则 pii_scan 会把本文件判成含真实信息）。
    #   所以用拼接构造，同时不依赖 lint 的虚构放行规则（尾号 0000 会被放行）。
    expect_error("正文写入真实格式手机号",
                 lambda t: setpath(t, "steps.0.guidance",
                                   "联系 " + "138" + "1234" + "5678" + " 预约"), "E030")
    expect_error("正文写入真实格式邮箱",
                 lambda t: setpath(t, "steps.0.guidance",
                                   "邮箱 zhang" + "san@" + "realcorp.cn"), "E030")

    engine_mutations()
    scope_mutations()

    print("\n" + "=" * 66)
    print("变异测试汇总：检出 %d / 漏检 %d" % (PASS, FAIL))
    if MISSES:
        print("漏检清单（必须修，不能当噪声）：")
        for m in MISSES:
            print("  - %s" % m)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
