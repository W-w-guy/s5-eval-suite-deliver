# -*- coding: utf-8 -*-
"""变异自测：把关键规则逐个改坏，每处都必须让测试变红。

只在临时副本上做，交付树只读；跑完断言源文件 sha256 未变。
运行时排除 tests/test_ac4_perf.py：它测的是 60 秒预算而不是规则，
每轮重跑 10 万行会让自测从 1 分钟变成 10 分钟，且它不增加对规则的覆盖。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
H = "healthscore/__init__.py"
C = "cal/cli.py"

MUTATIONS = [
    ("M01_半进位改成银行家舍入", H,
     "    return (2 * n + d) // (2 * d)",
     "    return int(round(n / d))"),
    ("M02_半进位改成向下取整", H,
     "    return (2 * n + d) // (2 * d)",
     "    return n // d"),
    ("M03_归一化不截顶", H,
     "    v = Fraction(raw * 100, cap)\n    return v if v < 100 else Fraction(100)",
     "    v = Fraction(raw * 100, cap)\n    return v"),
    ("M04_zero口径缺失项按满分计入", H,
     "            contrib[k] = Fraction(w[k], 100) * norms[k]\n    else:",
     "            contrib[k] = Fraction(w[k], 100) * (Fraction(100) if snapshot.get(k) is None else norms[k])\n    else:"),
    ("M05_renormalize用总权重100", H,
     "                if k in present:\n                    contrib[k] = Fraction(w[k], avail_w) * norms[k]",
     "                if k in present:\n                    contrib[k] = Fraction(w[k], 100) * norms[k]"),
    ("M06_缺天数不报错（当0用）", H,
     '    if days is None:\n        raise HealthError("快照缺少 days_since_active")',
     '    if days is None:\n        days = 0'),
    ("M07_silent判定用大于号", H,
     '    if days_since_active >= t["silent_days"] and score <= t["silent_max"]:',
     '    if days_since_active > t["silent_days"] and score <= t["silent_max"]:'),
    ("M08_active判定用大于号", H,
     '    if score >= t["active_min"]:',
     '    if score > t["active_min"]:'),
    ("M09_active优先于silent", H,
     '    if days_since_active >= t["silent_days"] and score <= t["silent_max"]:\n        return "silent"\n    if score >= t["active_min"]:\n        return "active"',
     '    if score >= t["active_min"]:\n        return "active"\n    if days_since_active >= t["silent_days"] and score <= t["silent_max"]:\n        return "silent"'),
    ("M10_不校验权重之和", H,
     "    total = sum(out.values())\n    if total != 100:",
     "    total = sum(out.values())\n    if False:"),
    ("M11_允许bool当权重", H,
     "        if isinstance(v, bool) or not isinstance(v, int):",
     "        if not isinstance(v, int):"),
    ("M12_允许负权重", H,
     "        if v < 0:\n            raise HealthError(\"weights.%s 不能为负（当前 %d）\" % (k, v))",
     "        if False:\n            raise HealthError(\"weights.%s 不能为负（当前 %d）\" % (k, v))"),
    ("M13_配置非法仍返回0", C,
     '        print("配置错误：%s" % e, file=sys.stderr)\n        return 2',
     '        print("配置错误：%s" % e, file=sys.stderr)\n        return 0'),
    ("M14_输出不写engine_version", H,
     '        "engine_version": VERSION,',
     '        "engine_version": "",'),
    ("M15_event的cap改成50", H,
     '    "event": 40,         # 近 30 天有效事件条数',
     '    "event": 50,         # 近 30 天有效事件条数'),
    ("M16_CSV空串不还原成缺失", C,
     '            if v == "" or v.lower() in ("none", "null"):\n                out[k] = None',
     '            if v.lower() in ("none", "null"):\n                out[k] = None'),
    ("M17_策略未知不拦", H,
     "    if missing_policy not in MISSING_POLICIES:",
     "    if False:"),
    ("M18_全缺失时renormalize除零", H,
     "        if avail_w == 0:",
     "        if False:"),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("healthscore", "cal", "tools", "tests", "configs", "pytest.ini"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))
    d = os.path.join(dst, "data")
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(os.path.join(HERE, "data")):
        if f.startswith("snapshots_perf"):
            continue                       # 21MB 性能夹具不复制
        if os.path.isfile(os.path.join(HERE, "data", f)):
            shutil.copy2(os.path.join(HERE, "data", f), os.path.join(d, f))


def run_tests(root):
    p = subprocess.run([PY, "-m", "pytest", "-q", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts=",
                        "--ignore=tests/test_ac4_perf.py"],
                       cwd=root, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rels = sorted({m[1] for m in MUTATIONS})
    before = {r: sha(os.path.join(HERE, r)) for r in rels}
    caught = missed = invalid = 0
    for name, rel, old, new in MUTATIONS:
        src = open(os.path.join(HERE, rel), encoding="utf-8").read()
        if old not in src:
            invalid += 1
            print("[INVALID] %s  锚点没命中：%s" % (name, rel))
            continue
        with tempfile.TemporaryDirectory(prefix="cal_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            if old not in body:
                invalid += 1
                print("[INVALID] %s  副本里锚点没命中（复制遗漏）" % name)
                continue
            open(tgt, "w", encoding="utf-8", newline="\n").write(body.replace(old, new, 1))
            rc, out = run_tests(tmp)
            if rc != 0:
                caught += 1
                hits = [l for l in out.splitlines()
                        if l.startswith("FAILED") or " failed" in l]
                print("[CAUGHT] %s  %s" % (name, hits[0][:88] if hits else ""))
            else:
                missed += 1
                print("[MISSED] %s  改坏后测试仍全绿" % name)
    after = {r: sha(os.path.join(HERE, r)) for r in rels}
    unchanged = (before == after)
    print("\nMUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d" % (caught, missed, invalid))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    return 0 if (missed == 0 and invalid == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
