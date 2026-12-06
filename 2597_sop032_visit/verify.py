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
            m2 = re.match(r"^\[PASS\] AC\d\w? (.+?)\s*$", ln)
            if m2:
                nm = m2.group(1).strip()
                nm = re.sub(r"\s{2,}.*$", "", nm)
                names.append(nm)
        shown = "；".join(names[:5])
        if len(names) > 5:
            shown += "；…等 %d 项" % len(names)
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
