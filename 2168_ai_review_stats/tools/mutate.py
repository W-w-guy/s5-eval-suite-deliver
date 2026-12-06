# -*- coding: utf-8 -*-
"""变异自测：把关键规则逐个改坏，每处都必须让测试变红。

只在临时副本上做，交付树只读；跑完断言源文件 sha256 未变。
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
E = "editmetrics/__init__.py"
A = "app/stats_daily.py"
P = "app/api.py"

MUTATIONS = [
    # ---- 幅度计算口径 ----
    ("M01_半进位改成银行家舍入", E,
     "    return (2 * num + den) // (2 * den)",
     "    return int(round(num / den))"),
    ("M02_半进位改成向下取整", E,
     "    return (2 * num + den) // (2 * den)",
     "    return num // den"),
    ("M03_不截顶到10000", E,
     "    bp = half_up_div(total * BP_MAX, ai_total_chars)\n    return bp if bp < BP_MAX else BP_MAX",
     "    bp = half_up_div(total * BP_MAX, ai_total_chars)\n    return bp"),
    ("M04_小改阈值改成25%", E,
     "SMALL_MAX_BP = 1000       # 10%",
     "SMALL_MAX_BP = 2500       # 25%"),
    ("M05_中改阈值改成50%", E,
     "MEDIUM_MAX_BP = 3000      # 30%",
     "MEDIUM_MAX_BP = 5000      # 50%"),
    ("M06_分档用小于号（边界右移）", E,
     "    if bp <= SMALL_MAX_BP:",
     "    if bp < SMALL_MAX_BP:"),
    ("M07_数组下标不走[i]路径", E,
     '                walk(v, "%s[%d]" % (path, i))',
     '                walk(v, "%s.%d" % (path, i))'),
    ("M08_分母用最终稿字符数", E,
     "    if ai_total_chars == 0:\n        return BP_MAX                          # AI 原稿空、最终稿有内容 = 完全替换\n    bp = half_up_div(total * BP_MAX, ai_total_chars)",
     "    final_chars = sum(len(v) for v in bfl.values())\n    if final_chars == 0:\n        return BP_MAX                          # AI 原稿空、最终稿有内容 = 完全替换\n    bp = half_up_div(total * BP_MAX, final_chars)"),
    ("M09_只比较AI有的字段（不算新增）", E,
     '    paths = list(a) + [p for p in bfl if p not in a]\n\n    total = 0\n    for p in paths:\n        total += levenshtein(a.get(p, ""), bfl.get(p, ""))',
     '    paths = list(a)\n\n    total = 0\n    for p in paths:\n        total += levenshtein(a.get(p, ""), bfl.get(p, ""))'),
    ("M10_空AI稿返回0而非10000", E,
     "    if ai_total_chars == 0:\n        return BP_MAX                          # AI 原稿空、最终稿有内容 = 完全替换",
     "    if ai_total_chars == 0:\n        return 0"),
    # ---- 日汇总口径 ----
    # 撤回既不计入分母的统计、也不出现在 n_withdrawn 里 —— 这才是真改行为
    ("M11_采纳率分母漏掉撤回", A,
     '        elif st == "withdrawn":\n            g["n_withdrawn"] += 1',
     '        elif st == "withdrawn":\n            g["n_total"] -= 1'),
    ("M12_L0采纳率与整体混算", A,
     '        if r["review_level"] == "L0":\n            g["n_l0_total"] += 1\n            if int(r.get("adopt_marked") or 0):\n                g["n_adopt_marked"] += 1',
     '        g["n_l0_total"] += 1\n        if int(r.get("adopt_marked") or 0):\n            g["n_adopt_marked"] += 1'),
    # 真正的行为改动：让驳回/撤回/过期记录也进四档（原实现只在 effective 分支里计）
    ("M13_非生效记录也计入四档", A,
     '        elif st == "rejected":\n            g["n_rejected"] += 1',
     '        elif st == "rejected":\n            g["n_rejected"] += 1\n'
     '            if r.get("edit_ratio_bp") is not None:\n'
     '                g["t_" + tier_of(int(r["edit_ratio_bp"]))] += 1'),
    ("M14_P90改成P95", A,
     '            "edit_ratio_bp_p90": _pct(ratios, 0.90),',
     '            "edit_ratio_bp_p90": _pct(ratios, 0.95),'),
    ("M15_分位数改成向下取整秩", A,
     "    k = max(1, math.ceil(p * len(values)))\n    return values[min(k, len(values)) - 1]",
     "    k = max(1, int(p * len(values)))\n    return values[min(k, len(values)) - 1]"),
    ("M16_汇总不重建（累加重复）", A,
     "    if rebuild:\n        dq = session.query(db.StatsDaily)",
     "    if False:\n        dq = session.query(db.StatsDaily)"),
    # ---- 接口口径 ----
    ("M17_分组改成review_level", P,
     'GROUP_FIELDS = {"feature": "feature_code", "model": "model",\n                "schema_version": "schema_version"}',
     'GROUP_FIELDS = {"feature": "feature_code", "model": "model",\n                "schema_version": "review_level"}'),
    ("M18_CSV少一列", P,
     '"edit_tier_major", "avg_review_minutes"]',
     '"edit_tier_major"]'),
    ("M19_日期非法不拦", P,
     '            if val and not _date_ok(val):',
     '            if False:'),
    ("M20_分母为0时除零", P,
     "def _bp_or_none(n, d):\n    return 0 if not d else (2 * n * BP_MAX + d) // (2 * d)",
     "def _bp_or_none(n, d):\n    return (2 * n * BP_MAX + d) // (2 * d)"),
    ("M21_group_by未知不拦", P,
     "    if group_by not in GROUP_FIELDS:",
     "    if False:"),
    ("M22_CSV用CRLF", P,
     '                       lineterminator="\\n")',
     '                       lineterminator="\\r\\n")'),
    # ★ 2026-12-06 新增：真实缺陷回归（启动 app 清空数据）
    #   原实现 make_app() 调 reset_schema()，文件库上启动即清空 20 条草稿 + 7 行汇总。
    #   改回 reset_schema 后，test_make_app_does_not_wipe_existing_data 必须变红。
    ("M23_启动清空数据", P,
     "    db.ensure_schema()",
     "    db.reset_schema()"),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("app", "editmetrics", "tests", "data", "migrations", "pytest.ini"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))


def run_tests(root):
    p = subprocess.run([PY, "-m", "pytest", "-q", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts="],
                       cwd=root, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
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
        with tempfile.TemporaryDirectory(prefix="stat_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            open(tgt, "w", encoding="utf-8", newline="\n").write(body.replace(old, new, 1))
            rc, out = run_tests(tmp)
            if rc != 0:
                caught += 1
                hits = [l for l in out.splitlines()
                        if l.startswith("FAILED") or " failed" in l]
                print("[CAUGHT] %s  %s" % (name, hits[0][:86] if hits else ""))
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
