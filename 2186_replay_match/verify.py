# -*- coding: utf-8 -*-
"""一键复跑：AC 分项 + 变异 + PII + 打包幂等。

不需要网络与任何外部服务：评估集随包，pyarrow 只用于写 parquet。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0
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

    rc, out = run([PY, "tools/gen_dataset.py"])
    rec(rc == 0 and "100 张卡" in out, "评估集可重新生成（100 卡 / 4000 对）",
        out.strip().splitlines()[-2] if out else "")

    # AC1 端到端：CLI + 一致性
    rc, out = run([PY, "-m", "cal", "replay-match",
                   "--weights", "configs/match_weights.sample.yaml",
                   "--eval", "data", "--out", "docs/replay_out.parquet",
                   "--check", "--report", "docs/consistency.json"])
    m = re.search(r"min Kendall tau = ([\d.]+)", out)
    rec(rc == 0 and bool(m) and abs(float(m.group(1)) - 1.0) < 1e-9,
        "AC1 生产权重重放 Kendall tau = 1",
        "min_tau=%s" % (m.group(1) if m else "解析失败"))
    m2 = re.search(r"重放完成：(\d+) 张需求卡，(\d+) 对候选", out)
    rec(bool(m2) and m2.group(1) == "100" and m2.group(2) == "4000",
        "输出规模（100 卡 / 4000 对）",
        "%s 卡 / %s 对" % m2.groups() if m2 else "解析失败")

    # AC2 端到端：坏权重必须非零退出
    bad = os.path.join(HERE, "_probe_bad_weights.yaml")
    with open(bad, "w", encoding="utf-8", newline="\n") as f:
        f.write("weights:\n  complement: 0.60\n  industry: 0.10\n  semantic: 0.10\n"
                "  market: 0.10\n  activity: 0.05\n  history: 0.05\n"
                "filters:\n  min_display_score: 0.30\n")
    out_bad = os.path.join(HERE, "_probe_bad.parquet")
    rc, out = run([PY, "-m", "cal", "replay-match", "--weights", bad,
                   "--eval", "data", "--out", out_bad])
    rec(rc != 0 and not os.path.exists(out_bad),
        "AC2 单项超 0.5 时非零退出且不写文件",
        "退出码 %d，输出文件%s存在" % (rc, "未" if not os.path.exists(out_bad) else "仍"))
    for p in (bad, out_bad):
        if os.path.exists(p):
            os.remove(p)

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
        ("100 卡 tau 均为 1", "tests/test_ac1_consistency.py", "AC1"),
        ("权重校验与报错退出", "tests/test_ac2_weight_validation.py", "AC2"),
        ("tie-break 与性能", "tests/test_ac3_tiebreak_perf.py", "AC3"),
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
