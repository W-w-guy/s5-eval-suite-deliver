# -*- coding: utf-8 -*-
"""一键复跑：AC 分项 + 变异 + PII + 打包幂等。

判据：分项之和必须等于全量；SKIPPED 必须为 0（「没跑」不能算「跑过」）。
不需要任何厂商 API key —— 全部走 fixture 与 MockTransport。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0

# 子进程一律不弹控制台窗口（Windows）。父进程若没有控制台，
# 每个 subprocess.run 子进程都会新建一个控制台窗口 —— 必须显式禁掉。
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

    # 先证明检测器本身有效，再看扫描结果
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST (\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测", "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+) hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/企业名",
        "scanned=%s hits=%s" % (m.groups() if m else ("?", "?")))

    # fixture 幂等
    rc, out = run([PY, "tools/gen_fixtures.py"])
    rec(rc == 0 and "WROTE 18" in out, "fixture 可重新生成（18 个）",
        out.strip().splitlines()[-1] if out else "")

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
        ("配置加载与校验", "tests/test_ac0_config.py", "AC0"),
        ("归一后结构一致", "tests/test_ac1_structure.py", "AC1"),
        ("finish_reason 映射", "tests/test_ac2_finish_reason.py", "AC2"),
        ("usage 缺失估算", "tests/test_ac3_usage.py", "AC3"),
        ("不 import 厂商 SDK", "tests/test_ac4_no_sdk.py", "AC4"),
        ("新增厂商只改配置", "tests/test_ac5_plugin_vendor.py", "AC5"),
    ]:
        rc2, out2, n2 = pytest_files([f])
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, "%s %s" % (ac, name), "%d passed" % n2)

    s = sum(parts.values())
    rec(s == total, "分项之和 == 全量",
        "%s = %d / 全量 %d" % (" + ".join(str(v) for v in parts.values()), s, total))

    # 关键读数落地：把最能说明问题的几个数打印出来，便于直接抄进交付说明
    rc, out = run([PY, "-c",
                   "import sys;sys.path.insert(0,'.');"
                   "from gateway.quirks import load;"
                   "m=load();print('VENDORS=' + ','.join(sorted(m)));"
                   "print('MAPPINGS=' + str(sum(len(q.finish_reason_map) for q in m.values())))"])
    m = re.search(r"MAPPINGS=(\d+)", out)
    rec(bool(m) and int(m.group(1)) >= 15, "finish_reason 映射条目数",
        "MAPPINGS=%s" % (m.group(1) if m else "?"))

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
