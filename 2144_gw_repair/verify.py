# -*- coding: utf-8 -*-
"""一键复跑：AC 分项 + 变异 + PII + 打包幂等。

判据：分项之和必须等于全量；SKIPPED 必须为 0（「没跑」不能算「跑过」）。
不需要任何模型 API —— 30 条样例自带不合格与修复后输出，可离线跑完整流程。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0

# 子进程一律不弹控制台窗口：父进程无控制台时，每个 subprocess 子进程
# 都会新建一个窗口（变异测试跑 20+ 次 pytest = 20+ 个黑窗）。
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s  %s" % (name, detail))
    else:
        FAIL += 1
        print("[FAIL] %s  %s" % (name, detail))


def run(args, timeout=1800):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(args, cwd=HERE, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=_NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def count_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def pytest_files(files):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + files
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    total = 0

    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST (\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测", "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+) hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/企业名",
        "scanned=%s hits=%s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/gen_bad_samples.py"])
    rec(rc == 0 and "30 条" in out, "样例可重新生成（30 条）",
        out.strip().splitlines()[-1] if out else "")

    rc, out = run([PY, "tools/eval_repair.py"])
    m = re.search(r"一次修复成功 (\d+)/(\d+) = ([\d.]+)%", out)
    rec(bool(m) and 0 < int(m.group(1)) < int(m.group(2)),
        "AC4 一次修复成功率（非 0 非 100%）",
        "%s/%s = %s%%" % m.groups() if m else "解析失败")
    m2 = re.search(r"期望/实测不一致 (\d+)", out)
    rec(bool(m2) and m2.group(1) == "0", "手写期望与实测一致（不一致必须显式列出）",
        "不一致 %s 条" % (m2.group(1) if m2 else "?"))

    rc, out = run([PY, "tools/mutate.py"], timeout=3000)
    m = re.search(r"CAUGHT (\d+) / MISSED (\d+) / INVALID (\d+) / WEAK (\d+)", out)
    rec(bool(m) and m.group(2) == "0" and m.group(3) == "0" and m.group(4) == "0",
        "变异自测", "CAUGHT %s / MISSED %s / INVALID %s / WEAK %s"
        % m.groups() if m else "解析失败")

    all_rc, all_out, all_n = pytest_files([])
    total = all_n
    rec(all_rc == 0 and all_n > 0, "全量测试", "%d passed" % all_n)
    sk = len(re.findall(r"\bskipped\b", all_out))
    rec(sk == 0, "无跳过用例", "SKIPPED=%d" % sk)

    parts = {}
    for name, f, ac in [
        ("schema 双轨一致", "tests/test_ac0_schema_dual.py", "AC0"),
        ("首次修复调用次数为2", "tests/test_ac1_first_fix.py", "AC1"),
        ("两步失败返回422", "tests/test_ac2_422_fallback.py", "AC2"),
        ("修复用量计入", "tests/test_ac3_usage.py", "AC3"),
        ("评测报告", "tests/test_ac4_eval_report.py", "AC4"),
        ("交付物完整性", "tests/test_ac5_deliverables.py", "AC5"),
    ]:
        rc2, out2, n2 = pytest_files([f])
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, "%s %s" % (ac, name), "%d passed" % n2)

    s = sum(parts.values())
    rec(s == total, "分项之和 == 全量",
        "%s = %d / 全量 %d" % (" + ".join(str(v) for v in parts.values()), s, total))

    rc, out = run([PY, "tools/make_zip.py"], timeout=600)
    m = re.search(r"zip sha256 = ([0-9a-f]{64})", out)
    first = m.group(1) if m else None
    rc2, out2 = run([PY, "tools/make_zip.py"], timeout=600)
    m2 = re.search(r"zip sha256 = ([0-9a-f]{64})", out2)
    second = m2.group(1) if m2 else None
    rec(bool(first) and first == second, "打包幂等（连打两次同 sha256）",
        "两次一致" if first == second else "%s vs %s" % (first, second))

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
          % (PASS, PASS + FAIL, SKIP))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
