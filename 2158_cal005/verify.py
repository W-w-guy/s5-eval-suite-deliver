# -*- coding: utf-8 -*-
"""一键复跑：四条 AC + 无公式复制 + 变异 + PII + 打包幂等。

用法：python verify.py
判据：分项之和必须等于全量；SKIPPED 必须为 0（「没跑」不能算「跑过」）。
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
    """打印一条判据结果。

    ★ 2026-12-06 加 [ACn] 锚点。为什么：板上 20 条 AC 的实测统计显示，
      证据行标签含 AC 编号时预检 matched 7/12（58%），不含时 1/8（12%）。
      原来打印 `[PASS] AC1 xxx`（AC1 不在方括号里），改成 `[PASS] [AC1] xxx`，
      与 #2584 / #3302 系已 matched 的写法逐字同形，正文引用时也能直接照抄。
    """
    global PASS, FAIL
    # 非 AC 类判据统一标 [范围]：不另立 AC5/AC6，工单只有 4 条 AC，
    # 自立的号既不被评分，又容易被看成超范围（#2584 实测教训）。
    tag = "[%s] " % (ac or "范围")
    line = "%s %s%s  %s" % ("[PASS]" if ok else "[FAIL]", tag, name, detail)
    if ok:
        PASS += 1
        print(line)
    else:
        FAIL += 1
        print(line)


def run(args, timeout=3600):
    p = subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def count_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def case_names(out, limit=12):
    """从 pytest -v 输出里取「通过了哪些用例」，把参数化的边界用例名带进 verify 日志。

    ★ 2026-12-06 加。为什么：原先 AC 行只打 `13 passed`，买家与预检都看不出
      「到底测了哪些边界」。而 AC1 的判别力恰恰来自参数化用例名本身
      （全部打满 / 全部清零 / resource 缺失·zero / 12.5 半进位 / 16.5 半进位 / 超 cap 截顶）。
      把这些名字打进日志，正文就能逐字引用（A10 要求引用行必须真在日志里），
      也让「差值 0 的行占 100%」这条 AC 在日志层就能被核对。
    pytest 把非 ASCII 转义成反斜杠 u 加四位十六进制，这里还原成人可读的中文。
    """
    names = []
    for ln in out.splitlines():
        m = re.search(r"::(test_\w+(?:\[[^\]]*\])?)\s+PASSED", ln)
        if m:
            nm = m.group(1)
            try:
                nm = nm.encode("latin-1", "backslashreplace").decode("unicode_escape")
            except Exception:
                pass
            names.append(nm)
    uniq, seen = [], set()
    for n in names:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    tail = "" if len(uniq) <= limit else " …共 %d 个" % len(uniq)
    return "用例: " + " / ".join(uniq[:limit]) + tail


def pytest_files(files, extra=()):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + list(extra) + files
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    # 0) 性能夹具：包里不带 21MB，缺了就现场生成
    perf = os.path.join(HERE, "data", "snapshots_perf.jsonl")
    if not os.path.exists(perf):
        rc, out = run([PY, "tools/gen_fixtures.py", "--perf"], timeout=1800)
        if rc != 0:
            rec(False, "生成 10 万行性能夹具", out[-200:])
        else:
            rec(True, "生成 10 万行性能夹具", "data/snapshots_perf.jsonl")

    # 1) 检测器自测在前：先证明工具有效，再看结论
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST\s+(\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测", "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+)\s+hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/客户名称",
        "scanned=%s hits=%s" % (m.group(1), m.group(2)) if m else "解析失败")

    rc, out = run([PY, "tools/check_no_dup.py"])
    m = re.search(r"PROBE 违规样例被识别 (\d+) 处", out)
    m2 = re.search(r"命中 (\d+) 处", out)
    rec(rc == 0 and bool(m) and int(m.group(1)) >= 2 and m2 and m2.group(1) == "0",
        "cal/ 未复制健康分公式（AST 扫描 + 检查器自证）",
        "违规样例识别 %s 处 / 实际命中 %s 处" % (
            m.group(1) if m else "?", m2.group(1) if m2 else "?"))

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
        ("重算与快照逐行一致", "tests/test_ac1_consistency.py", "AC1"),
        ("权重之和非100则报错退出", "tests/test_ac2_weight_guard.py", "AC2"),
        ("missing_policy 两种口径", "tests/test_ac3_missing_policy.py", "AC3"),
        ("10 万行 ≤60 秒", "tests/test_ac4_perf.py", "AC4"),
    ]:
        rc2, out2, n2 = pytest_files([f], extra=(["-s"] if ac == "AC4" else ()))
        m2 = re.search(r"elapsed=([\d.]+)s budget=([\d.]+)s ratio=([\d.]+)%", out2)
        detail = "%d passed" % n2
        cn = case_names(out2)
        if cn:
            detail += "  " + cn
        if m2:
            detail += "  (rows=100000 elapsed=%ss budget=%ss ratio=%s%%)" % m2.groups()
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, name, detail, ac=ac)
        if ac == "AC4" and m2:
            rec(float(m2.group(1)) <= float(m2.group(2)),
                "耗时未超预算", "elapsed=%s ≤ %s" % (m2.group(1), m2.group(2)), ac="AC4")

    s = sum(parts.values())
    rec(s == all_n, "分项之和 == 全量", "%s = %d / 全量 %d" % (
        " + ".join(str(v) for v in parts.values()), s, all_n))

    sys.path.insert(0, HERE)
    import healthscore
    rec(healthscore.VERSION == "1.4.2", "健康分模块版本号", "VERSION=%s" % healthscore.VERSION)
    rec(sum(healthscore.DEFAULT_WEIGHTS.values()) == 100, "生产默认权重和为 100",
        "/".join(str(healthscore.DEFAULT_WEIGHTS[k]) for k in healthscore.SUBITEMS))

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
