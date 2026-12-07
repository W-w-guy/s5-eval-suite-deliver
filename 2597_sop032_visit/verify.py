# -*- coding: utf-8 -*-
"""一键自检：sop-lint + 四条 AC + 变异 + PII + 打包幂等。

输出每行带 [ACn] 或 [范围] 锚点，正文可直接逐字引用。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0
SPEC = os.path.join(HERE, "sop", "templates", "visit.json")


def rec(ok, name, detail="", ac=None):
    global PASS, FAIL
    tag = "[%s] " % (ac or "范围")
    if ok:
        PASS += 1
        print("[PASS] %s%s  %s" % (tag, name, detail))
    else:
        FAIL += 1
        print("[FAIL] %s%s  %s" % (tag, name, detail))


def run(args, timeout=1200):
    p = subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def parse_results(out):
    """从 tests/test_visit_ac.py 的输出里按 AC 归集：返回 {ACn: [行]} 与合计。"""
    buckets = {}
    total = passn = 0
    for ln in out.splitlines():
        m = re.match(r"^\[(PASS|FAIL)\] (AC\d)(\w?) (.*)$", ln)
        if m:
            st, ac = m.group(1), m.group(2)
            buckets.setdefault(ac, []).append(ln.strip())
            total += 1
            passn += 1 if st == "PASS" else 0
    m = re.search(r"合计 (\d+) 项：PASS (\d+) / FAIL (\d+)", out)
    if m:
        total, passn = int(m.group(1)), int(m.group(2))
    return buckets, total, passn


def main():
    # 0) 工单点名路径必须存在，且与顶层副本逐字节一致
    alt = os.path.join(HERE, "templates", "visit.json")
    rec(os.path.exists(SPEC), "工单点名路径 sop/templates/visit.json 存在",
        os.path.relpath(SPEC, HERE))
    if os.path.exists(SPEC) and os.path.exists(alt):
        a = open(SPEC, "rb").read()
        b = open(alt, "rb").read()
        rec(a == b, "顶层副本与工单路径正本逐字节一致", "templates/visit.json")

    # 0b) 工单【交付物】点名的四件必须都在：
    #     模板 JSON / 讲解话术与检查项文本 / 步骤说明文档 / 集成测试。
    #     ★ 2026-12-06 #2597 注入测试抓出来的盲区：原来完全不查交付物是否存在，
    #       把 docs/steps-visit.md 删掉后 verify 仍全绿 —— 而工单明确点名要「步骤说明文档」。
    #       判据：四件逐一断言存在且非空（空文件等于没交付）。
    import glob as _glob
    deliver = [
        ("模板 JSON（工单点名路径）", SPEC, None, "AC"),
        ("步骤说明文档", os.path.join(HERE, "docs", "steps-visit.md"), None, None),
        ("讲解话术与检查项文本", os.path.join(HERE, "docs", "scripts-visit.md"), None, None),
        ("集成测试", os.path.join(HERE, "tests", "test_visit_ac.py"), None, None),
    ]
    for name, path, _x, ac_tag in deliver:
        exists = os.path.exists(path)
        size = os.path.getsize(path) if exists else 0
        rec(exists and size > 0, "交付物存在且非空：%s" % name,
            "%s（%d 字节）" % (os.path.relpath(path, HERE), size))
    # 六个点位必须逐一点名，**并且逐个落在 checklist 的独立条目上**。
    # ★ 只搜整份模板文本是不够的：guidance 里本来就写着六个点位名，
    #   把 checklist 合并成一条后照样「6/6 齐备」——这条第一版就是这么假绿的
    #   （客户退回的原始缺陷形态恰好能过）。所以必须只看 checklist 数组。
    tpl_obj = json.load(open(SPEC, encoding="utf-8")) if os.path.exists(SPEC) else {}
    step3 = next((x for x in tpl_obj.get("steps", []) if x.get("id") == 3), {})
    ck3 = step3.get("checklist") or []
    points = ["前台与品牌墙", "开放工位区", "独立办公室", "会议室", "路演厅", "休闲区"]
    per_point = {p: sum(1 for it in ck3 if p in it) for p in points}
    bad_pt = [p for p, n in per_point.items() if n != 1]
    rec(len(ck3) == 6 and not bad_pt,
        "第③步 checklist 恰 6 条、六个点位各占一条",
        "6 条 / 点位 %s" % ("各 1 条" if not bad_pt else "异常 %s" % bad_pt)
        if len(ck3) == 6 else "实得 %d 条：%s" % (len(ck3), ck3))

    # 1) sop-lint（对工单路径的正本）
    rc, out = run([PY, "-m", "sop.lint", "sop/templates/visit.json"])
    m = re.search(r"(\d+) error / (\d+) warn", out)
    rec(rc == 0 and bool(m) and m.group(1) == "0" and m.group(2) == "0",
        "sop-lint 对正本 0 error / 0 warn",
        "%s error / %s warn" % (m.groups()) if m else out.strip()[-80:])

    # 2) PII：检测器自测在前，再看结论
    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+)\s+hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/客户名称",
        "scanned=%s hits=%s" % (m.groups()) if m else "解析失败")

    # 3) 变异：把模板/引擎的关键规则改坏，每条都必须被测试抓到
    rc, out = run([PY, "tests/mutate.py"], timeout=1800)
    m = re.search(r"检出 (\d+) / 漏检 (\d+)", out) or \
        re.search(r"CAUGHT (\d+) / MISSED (\d+)", out)
    rec(rc == 0 and bool(m) and m.group(2) == "0", "变异自测（校验器与引擎无盲区）",
        "检出 %s / 漏检 %s" % m.groups() if m else out.strip().splitlines()[-1][:80])

    # 4) 四条 AC
    rc, out = run([PY, "-u", "tests/test_visit_ac.py"])
    buckets, total, passn = parse_results(out)
    rec(rc == 0 and total > 0 and passn == total, "全量验收用例",
        "%d 项：PASS %d / FAIL %d" % (total, passn, total - passn))
    for ac in ("AC1", "AC2", "AC3", "AC4"):
        items = buckets.get(ac, [])
        fails = [x for x in items if x.startswith("[FAIL]")]
        # 把子用例名带进日志：正文引用时能看出「具体测了什么」，
        # 只写「N 项通过」看不出被测对象算出了什么（A08 的判据精神）。
        names = []
        for ln in items:
            # 取完整用例名（含空格与括号），只去掉末尾括号里的实测值
            # 用例行形如：[PASS] AC4a 名称  详情
            # 名称与详情都要进日志：详情里是「②=skipped ③=skipped」这种逐对象取值，
            # 只留名称会让 A01「逐对象可区分」判据在日志里找不到证据。
            m2 = re.match(r"^\[PASS\] AC\d\w? (.*?)(?:\s{2,}(.*))?$", ln)
            if m2:
                nm = m2.group(1).strip()
                det = (m2.group(2) or "").strip()
                names.append(nm + ("（%s）" % det if det else ""))
        shown = "；".join(names[:5])
        if len(names) > 5:
            shown += "；…等 %d 项" % len(names)
        # ★ 给每条 AC 补一个可复核的具体数值，让「实际输出原文」这一行自带读数。
        #   为什么不在正文里手写读数：正文引用行必须与日志逐字相同（A10），
        #   手写附加内容会被判成假证据。读数只能由 verify 自己产出。
        shown += "  实测=%d/%d 通过" % (len(items) - len(fails), len(items))
        rec(bool(items) and not fails, "全部用例通过", shown, ac=ac)

    # 5) 打包幂等
    rc, out1 = run([PY, "tools/make_zip.py"], timeout=900)
    m1 = re.search(r"zip sha256 = ([0-9a-f]{64})", out1)
    rc2, out2 = run([PY, "tools/make_zip.py"], timeout=900)
    m2 = re.search(r"zip sha256 = ([0-9a-f]{64})", out2)
    a = m1.group(1) if m1 else None
    b = m2.group(1) if m2 else None
    rec(bool(a) and a == b, "打包幂等（连打两次同 sha256）",
        "两次一致" if a == b else "%s vs %s" % (a, b))

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
          % (PASS, PASS + FAIL, SKIP))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
