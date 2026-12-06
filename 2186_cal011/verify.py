# -*- coding: utf-8 -*-
"""一键自检：pytest 全量 + AC 分项 + 变异 + 去重检查 + PII + 打包幂等。

输出每行带 [ACn] 或 [范围] 锚点，正文可直接逐字引用（预检按行首锚定解析）。
非 AC 类判据统一标 [范围]，不另立 AC4/AC5 —— 工单只有 3 条 AC。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0


def rec(ok, name, detail="", ac=None):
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
    """把「通过了哪些用例」带进日志，供正文逐字引用。

    pytest 把非 ASCII 转义成反斜杠 u 加四位十六进制，这里还原成中文。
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


def pytest_files(files, extra=()):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + list(extra) + list(files)
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    # 1) 评估集与手算基准存在
    ev = os.path.join(HERE, "data", "eval_set.jsonl")
    if not os.path.exists(ev):
        rc, out = run([PY, "tools/gen_fixtures.py", "--force"], timeout=600)
        rec(rc == 0, "生成 4000 对评估集", out.strip().splitlines()[-1][:70] if out.strip() else "")
    n_pairs = 0
    if os.path.exists(ev):
        with open(ev, encoding="utf-8") as f:
            n_pairs = sum(1 for l in f if l.strip())
    rec(n_pairs == 4000, "4000 对评估集", "pairs=%d" % n_pairs)

    # 2) 检测器自测在前：先证明工具有效，再看结论
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST\s+(\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测", "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+)\s+hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/客户名称",
        "scanned=%s hits=%s" % (m.group(1), m.group(2)) if m else "解析失败")

    rc, out = run([PY, "tools/check_no_dup.py"])
    m1 = re.search(r"PROBE 违规样例被识别 (\d+) 处", out)
    m2 = re.search(r"命中 (\d+) 处", out)
    rec(rc == 0 and bool(m1) and int(m1.group(1)) >= 2 and bool(m2) and m2.group(1) == "0",
        "cal/ 未复制匹配打分公式（AST 扫描 + 检查器自证）",
        "违规样例识别 %s 处 / 实际命中 %s 处"
        % (m1.group(1) if m1 else "?", m2.group(1) if m2 else "?"))

    # 3) 变异自测
    rc, out = run([PY, "tools/mutate.py"], timeout=1800)
    m = re.search(r"CAUGHT (\d+) / MISSED (\d+) / INVALID (\d+)", out)
    rec(bool(m) and m.group(2) == "0" and m.group(3) == "0", "变异自测",
        "CAUGHT %s / MISSED %s / INVALID %s" % m.groups() if m else "解析失败")

    # 4) 全量与分项
    all_rc, all_out, all_n = pytest_files([])
    rec(all_rc == 0 and all_n > 0, "全量测试", "%d passed" % all_n)
    sk = len(re.findall(r"\bskipped\b", all_out))
    rec(sk == 0, "无跳过用例", "SKIPPED=%d" % sk)

    parts = {}
    for name, f, ac in [
        ("100 张卡 Kendall tau 均为 1", "tests/test_ac1_consistency.py", "AC1"),
        ("权重合计/单项上限的报错退出", "tests/test_ac2_weight_guard.py", "AC2"),
        ("同分按 candidate_pid 升序", "tests/test_ac3_tiebreak.py", "AC3"),
        ("4000 对性能与输出正确性", "tests/test_ac4_perf.py", "范围"),
    ]:
        # ★ 性能那条必须加 -s：否则测试里的 print 被 pytest 捕获，
        #   外层正则抓不到 elapsed，耗时断言就变成空转（板上同款教训）。
        need_perf = ("perf" in f)
        rc2, out2, n2 = pytest_files([f], extra=(["-s"] if need_perf else ()))
        parts[ac] = n2
        detail = "%d passed%s" % (n2, case_names(out2))
        if need_perf:
            mp = re.search(r"\[perf\] pairs=(\d+) elapsed=([\d.]+)s budget=([\d.]+)s ratio=([\d.]+)%",
                           out2)
            if mp:
                detail += "  (pairs=%s elapsed=%ss budget=%ss ratio=%s%%)" % mp.groups()
            else:
                detail += "  [WARN] 未取到 [perf] 行"
        rec(rc2 == 0 and n2 > 0, name, detail, ac=ac)

    s = sum(parts.values())
    rec(s == all_n, "分项之和 == 全量", "%s = %d / 全量 %d"
        % (" + ".join(str(v) for v in parts.values()), s, all_n))

    # 5) 口径常量与版本
    sys.path.insert(0, HERE)
    import matchscore
    rec(matchscore.VERSION == "2.3.1", "匹配模块版本号", "VERSION=%s" % matchscore.VERSION)
    rec(sum(matchscore.DEFAULT_WEIGHTS.values()) == 100, "生产默认权重合计为 100",
        "/".join(str(matchscore.DEFAULT_WEIGHTS[k]) for k in matchscore.FEATURES))

    # 6) 打包幂等
    rc, out1 = run([PY, "tools/make_zip.py"], timeout=900)
    m1 = re.search(r"zip sha256 = ([0-9a-f]{64})", out1)
    rc2, out2 = run([PY, "tools/make_zip.py"], timeout=900)
    m2 = re.search(r"zip sha256 = ([0-9a-f]{64})", out2)
    first = m1.group(1) if m1 else None
    second = m2.group(1) if m2 else None
    rec(bool(first) and first == second, "打包幂等（连打两次同 sha256）",
        "两次一致" if first == second else "%s vs %s" % (first, second))

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
          % (PASS, PASS + FAIL, SKIP))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
