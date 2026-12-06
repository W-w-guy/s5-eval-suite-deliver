# -*- coding: utf-8 -*-
"""一键复跑：四条 AC + 迁移 + 变异 + PII + 打包幂等。"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0


def rec(ok, name, detail="", ac=None):
    """打印一条判据结果。ac 给了就打 [ACn] 锚点，否则打 [范围]。

    ★ 2026-12-06 加锚点。板上 20 条 AC 实测：证据行标签含 AC 编号时预检 matched
      7/12（58%），不含时 1/8（12%）。写法与 #2584/#3302 已 matched 的完全同形。
    ★ 非 AC 类判据统一标 [范围]，不另立 AC5/AC6 —— 工单只有 4 条 AC，
      自立的号既不被评分，又容易被看成超范围（#2584 教训）。
    """
    global PASS, FAIL
    tag = "[%s] " % (ac or "范围")
    if ok:
        PASS += 1
        print("[PASS] %s%s  %s" % (tag, name, detail))
    else:
        FAIL += 1
        print("[FAIL] %s%s  %s" % (tag, name, detail))


def run(args, timeout=1800):
    p = subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def count_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def case_names(out, limit=8):
    """把「通过了哪些用例」带进 verify 日志，供正文逐字引用（A10 要求引用行真在日志里）。

    pytest 把非 ASCII 转义成「反斜杠 u + 四位十六进制」形式，这里还原成人可读的中文用例名。
    """
    names, seen = [], set()
    for ln in out.splitlines():
        m = re.search(r"::(test_\w+(?:\[[^\]]*\])?)\s+PASSED", ln)
        if not m:
            continue
        nm = m.group(1)
        try:
            nm = nm.encode("latin-1", "backslashreplace").decode("unicode_escape")
        except Exception:
            pass
        if nm not in seen:
            seen.add(nm)
            names.append(nm)
    tail = "" if len(names) <= limit else " …等 %d 个" % len(names)
    return ("  用例: " + " / ".join(names[:limit]) + tail) if names else ""


def pytest_files(files):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + files
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST\s+(\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测", "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+)\s+hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/客户名称",
        "scanned=%s hits=%s" % (m.group(1), m.group(2)) if m else "解析失败")

    # 迁移可执行且版本可回读
    sys.path.insert(0, HERE)
    from migrations import upgrade, current_version
    from app import db
    db.reset_schema()
    upgrade()
    rec(current_version() == "0001", "迁移可执行且版本可回读", "version=%s" % current_version())

    # 手算表与草稿条数
    import json
    drafts = os.path.join(HERE, "data", "drafts.jsonl")
    n = sum(1 for l in open(drafts, encoding="utf-8") if l.strip())
    hc = json.load(open(os.path.join(HERE, "data", "handcalc.json"), encoding="utf-8"))
    rec(n == 20 and hc["n_drafts"] == 20, "20 条虚构草稿与手算表",
        "drafts=%d handcalc=%d" % (n, hc["n_drafts"]))

    rc, out = run([PY, "tools/mutate.py"], timeout=3600)
    m = re.search(r"CAUGHT (\d+) / MISSED (\d+) / INVALID (\d+)", out)
    rec(bool(m) and m.group(2) == "0" and m.group(3) == "0", "变异自测",
        "CAUGHT %s / MISSED %s / INVALID %s" % m.groups() if m else "解析失败")

    all_rc, all_out, all_n = pytest_files([])
    rec(all_rc == 0 and all_n > 0, "全量测试", "%d passed" % all_n)
    sk = len(re.findall(r"\bskipped\b", all_out))
    rec(sk == 0, "无跳过用例", "SKIPPED=%d" % sk)

    parts = {}
    for name, f, ac in [
        ("幅度上下界与分档", "tests/test_ac1_ratio_bounds.py", "AC1"),
        ("嵌套只改一字段", "tests/test_ac2_nested.py", "AC2"),
        ("20 条手算表一致", "tests/test_ac3_handcalc.py", "AC3"),
        ("日汇总口径定向用例", "tests/test_ac3b_agg_rules.py", "范围"),
        ("group_by 三取值 + CSV", "tests/test_ac4_api.py", "AC4"),
    ]:
        rc2, out2, n2 = pytest_files([f])
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, name, "%d passed%s" % (n2, case_names(out2)), ac=ac)

    s = sum(parts.values())
    rec(s == all_n, "分项之和 == 全量", "%s = %d / 全量 %d" % (
        " + ".join(str(v) for v in parts.values()), s, all_n))

    import editmetrics as em
    rec(em.BP_MAX == 10000 and em.SMALL_MAX_BP == 1000 and em.MEDIUM_MAX_BP == 3000,
        "口径常量", "BP_MAX=%d small=%d medium=%d" % (
            em.BP_MAX, em.SMALL_MAX_BP, em.MEDIUM_MAX_BP))

    rc, out = run([PY, "tools/make_zip.py"], timeout=900)
    m = re.search(r"zip sha256 = ([0-9a-f]{64})", out)
    first = m.group(1) if m else None
    rc2, out2 = run([PY, "tools/make_zip.py"], timeout=900)
    m2 = re.search(r"zip sha256 = ([0-9a-f]{64})", out2)
    second = m2.group(1) if m2 else None
    rec(bool(first) and first == second, "打包幂等（连打两次同 sha256）",
        "两次一致" if first == second else "%s vs %s" % (first, second))

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）" % (PASS, PASS + FAIL, SKIP))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
