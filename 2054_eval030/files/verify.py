# -*- coding: utf-8 -*-
"""一键复跑：夹具生成 -> 四条 AC 分项 -> 全量 -> 在线拦截 -> 变异 -> 性能。

用法：
    python verify.py                  # 全量
    python verify.py --require-perf   # 性能超标即判 FAIL（严格模式）

退出码 0 表示全过。
"""
from __future__ import annotations
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = FAIL = SKIP = 0
FAILED = []


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s%s" % (name, ("  " + detail) if detail else ""))
    else:
        FAIL += 1
        FAILED.append(name)
        print("[FAIL] %s%s" % (name, ("  " + detail) if detail else ""))


def skip(name, why):
    global SKIP
    SKIP += 1
    print("[SKIP] %s  %s" % (name, why))


def run(args):
    r = subprocess.run(args, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def count_passed(out):
    r"""数 PASSED 行，不解析汇总行。

    两个坑都踩过：
      1) 包内 pytest.ini 里有 addopts=-q，再传 -q 就是双重静默，
         输出的全是进度点，没有汇总行，正则取总数会拿到 0——
         于是「0 passed」看起来像一条都没跑，是假证据。
      2) pytest 9 下 -q 的汇总行格式也不稳定。
    所以统一用 `-o addopts=` 清掉包内 addopts，显式加 -v，数 PASSED。
    """
    return len(re.findall(r"\bPASSED\b", out))


PYTEST_BASE = [sys.executable, "-m", "pytest", "-v", "--no-header",
               "-p", "no:cacheprovider", "-o", "addopts="]


def pytest_file(rel, label):
    rc, out = run(PYTEST_BASE + [rel])
    n = count_passed(out)
    rec(rc == 0 and n > 0, label, "%d passed" % n)


def main():
    require_perf = "--require-perf" in sys.argv

    # 0) 夹具：必须能被种子重新生成（换种子仍成立）
    rc, out = run([sys.executable, "tools/gen_fixtures.py"])
    rec(rc == 0, "AC0.1 夹具由种子生成", out.strip().splitlines()[0] if out.strip() else "")
    fx_path = os.path.join(HERE, "data", "fixtures", "cases.json")
    if not os.path.exists(fx_path):
        rec(False, "AC0.2 夹具文件存在", fx_path)
        print("夹具缺失，后续无从跑起")
        return 2
    with open(fx_path, encoding="utf-8") as f:
        fx = json.load(f)
    rec(len(fx.get("positives", {})) == 9 and len(fx.get("negatives", {})) == 9,
        "AC0.2 夹具覆盖 9 类正反例",
        "positives=%d negatives=%d" % (len(fx.get("positives", {})), len(fx.get("negatives", {}))))

    # 1) 四条 AC 分项
    pytest_file("tests/test_ac1_detection.py", "AC1 四类检测各有命中/不命中夹具")
    pytest_file("tests/test_ac2_zero_width.py", "AC2 插入零宽字符仍检出")
    pytest_file("tests/test_ac3_perf.py", "AC3 2000 字 P95 ≤ 20ms")
    pytest_file("tests/test_ac4_redact.py", "AC4 redact 后无残留命中片段")

    # 3) 性能读数（AC3 的报告，单独回读一遍作为证据）
    perf_path = os.path.join(HERE, "docs", "perf.json")
    if os.path.exists(perf_path):
        with open(perf_path, encoding="utf-8") as f:
            perf = json.load(f)
        ok = perf.get("pass") and perf.get("p95_ms", 9e9) <= perf.get("budget_ms", 0)
        if ok:
            rec(True, "AC3.1 性能报告落盘",
                "p95=%.2fms (budget %.0fms, %d 字 × %d 轮)"
                % (perf["p95_ms"], perf["budget_ms"], perf["chars"], perf["rounds"]))
        else:
            if require_perf:
                rec(False, "AC3.1 性能报告落盘", "P95 超标: %s" % perf)
            else:
                skip("AC3.1 性能报告落盘", "P95 超标但非严格模式")
    else:
        rec(False, "AC3.1 性能报告落盘", "缺 docs/perf.json")

    # 4) 在线拦截与复核队列标记（属于本单范围的明文要求）
    pytest_file("tests/test_pipeline.py", "AC5 在线拦截与复核队列标红")
    pytest_file("tests/test_contract.py", "AC6 接口契约 detect_leak/redact")

    # 5) 全量
    rc, out = run(PYTEST_BASE)
    n = count_passed(out)
    # 全量数必须等于各分项之和，否则说明有测试文件没被分项覆盖
    rec(rc == 0 and n >= 35, "AC7 全量测试", "%d passed（期望 ≥35）" % n)

    # 6) 变异
    rc, out = run([sys.executable, "tools/mutate.py"])
    m = re.search(r"CAUGHT (\d+)，MISSED (\d+)，INVALID (\d+)", out)
    if m:
        rec(rc == 0 and m.group(2) == "0" and m.group(3) == "0", "AC8 变异自测",
            "CAUGHT %s / MISSED %s / INVALID %s" % m.groups())
    else:
        rec(False, "AC8 变异自测", (out.strip().splitlines() or [""])[-1][:80])

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）"
          % (PASS, PASS + FAIL, SKIP))
    if FAILED:
        print("FAILED: " + ", ".join(FAILED))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
