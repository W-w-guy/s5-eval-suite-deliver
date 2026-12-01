# -*- coding: utf-8 -*-
"""一键复跑：AC 分项 + 变异 + PII + 打包幂等。

判据：分项之和必须等于全量；SKIPPED 必须为 0（「没跑」不能算「跑过」）。
不需要 API key —— 主指标走随包附带的真实模型原始输出（replay）。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0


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
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def count_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def pytest_files(files, ac=None):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + files
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    global SKIP
    total = 0

    # 先证明检测器本身有效，再看扫描结果
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST (\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测（每条模式各命中一条样例）",
        "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+) hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/企业名",
        "scanned=%s hits=%s" % (m.group(1), m.group(2)) if m else "解析失败")

    # 重新生成评测集与报告，再断言指标（顺序不能反：报告是产物）
    rc, out = run([PY, "tools/gen_eval_set.py"])
    rec(rc == 0, "评测集可重新生成（幂等）", out.strip().splitlines()[-1] if out else "")

    rc, out = run([PY, "tools/eval.py", "--source", "replay"])
    m = re.search(r"type ([\d.]+)% \((\d+)/(\d+)\)\s+category ([\d.]+)% \((\d+)/(\d+)\)", out)
    ok_metric = bool(m) and float(m.group(1)) >= 90 and float(m.group(4)) >= 80
    rec(ok_metric, "AC2 指标达标",
        "type %s%% (%s/%s) category %s%% (%s/%s)" % m.groups() if m else "解析失败")
    m2 = re.search(r"tags越界 (\d+)\s+联系方式 (\d+)\s+编造金额 (\d+)", out)
    rec(bool(m2) and m2.groups() == ("0", "0", "0"), "AC3 三项违规为 0",
        "tags=%s contacts=%s amounts=%s" % m2.groups() if m2 else "解析失败")
    m3 = re.search(r"无效 (\d+)/(\d+)", out)
    rec(bool(m3) and m3.group(1) == m3.group(2), "AC4 无效输入全判 null",
        "无效 %s/%s" % m3.groups() if m3 else "解析失败")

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
        ("交付物齐备/评测集虚构/双轨一致", "tests/test_ac1_assets.py", "AC1"),
        ("指标达标且可被打破", "tests/test_ac2_metrics.py", "AC2"),
        ("标签/联系方式/金额三项", "tests/test_ac3_tags_contacts_amounts.py", "AC3"),
        ("无效输入 10/10", "tests/test_ac4_invalid.py", "AC4"),
    ]:
        rc2, out2, n2 = pytest_files([f])
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, "%s %s" % (ac, name), "%d passed" % n2)

    ssum = sum(parts.values())
    rec(ssum == total, "分项之和 == 全量",
        "%s = %d / 全量 %d" % (" + ".join(str(v) for v in parts.values()), ssum, total))

    # 打包幂等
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
