# -*- coding: utf-8 -*-
"""变异自测：把关键实现改坏，每处都必须让测试变红。

本单重点保四件事：
  - tie-break 必须按 candidate_pid 升序（改反了 tau 会掉）
  - 单项权重上限 0.5 与合计为 1 都必须真拦
  - 权重不合法时 CLI 必须以非零码退出，且不能写出 parquet
  - 打分必须是唯一实现（重放器不能自己算一套）
"""
from __future__ import annotations

import hashlib
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

S = "cal/scoring.py"
R = "cal/replay.py"
W = "cal/weights.py"
C = "cal/cli.py"

MUTATIONS = [
    # --- AC3 tie-break -----------------------------------------------------
    ("M01_tie_break改成降序", S,
     '    scored.sort(key=lambda x: (-x[1], str(x[0])))',
     '    scored.sort(key=lambda x: (-x[1], [-ord(c) for c in str(x[0])]))'),

    ("M02_tie_break按输入顺序", S,
     '    scored.sort(key=lambda x: (-x[1], str(x[0])))',
     '    scored.sort(key=lambda x: -x[1])'),

    ("M03_排序改成升序", S,
     '    scored.sort(key=lambda x: (-x[1], str(x[0])))',
     '    scored.sort(key=lambda x: (x[1], str(x[0])))'),

    # --- AC2 权重校验 ------------------------------------------------------
    ("M04_单项上限放宽到1", W,
     'MAX_SINGLE_WEIGHT = 0.5',
     'MAX_SINGLE_WEIGHT = 1.0'),

    ("M05_合计不校验", W,
     '    if total_fixed != ONE_FIXED:',
     '    if False:'),

    ("M06_步长不校验", W,
     '    if off_step:',
     '    if False:'),

    ("M07_范围不校验", W,
     '    if out_of_range:',
     '    if False:'),

    # --- AC2 CLI 退出码 ----------------------------------------------------
    ("M08_CLI权重错误仍返回0", C,
     '        return EXIT_BAD_WEIGHTS',
     '        return EXIT_OK'),

    ("M09_CLI权重错误也写文件", C,
     '    except W.WeightError as e:\n        print("[权重不合法] %s: %s" % (e.code, e.message), file=sys.stderr)',
     '    except W.WeightError as e:\n        replay.write_parquet([], args.out)\n        print("[权重不合法] %s: %s" % (e.code, e.message), file=sys.stderr)'),

    # --- AC1 Kendall tau 与一致性 -----------------------------------------
    ("M10_tau符号反了", R,
     '            if a < 0:\n                concordant += 1\n            elif a > 0:\n                discordant += 1',
     '            if a > 0:\n                concordant += 1\n            elif a < 0:\n                discordant += 1'),

    ("M11_一致性恒报True", R,
     '            "identical": (replay_rank == prod),',
     '            "identical": True,'),

    ("M12_tau恒返回1", R,
     '    total = n * (n - 1) // 2\n    return (concordant - discordant) / float(total)',
     '    return 1.0'),

    # --- 打分唯一实现 ------------------------------------------------------
    ("M13_重放器自己算分", R,
     '    ranked = scoring.rank_candidates(\n        {"demand_pid": demand_pid}, matches, weights, top_n=0)',
     '    ranked = sorted(\n        [(m["candidate_pid"], scoring.to_fixed(0.5)) for m in matches],\n        key=lambda x: (-x[1], x[0]))'),

    ("M14_惩罚不扣分", S,
     '    total -= to_fixed(penalty)',
     '    total -= 0'),

    # --- 输出字段 ---------------------------------------------------------
    ("M15_权重合计不写进输出", R,
     '            "weights_sum": round(wsum, 6),',
     '            "weights_sum": 0.0,'),

    ("M16_版本号不写进输出", R,
     '            "match_module_version": scoring.MATCH_MODULE_VERSION,',
     '            "match_module_version": "unknown",'),

    ("M17_above_threshold恒True", R,
     '            "above_threshold": bool(s_fixed >= scoring.to_fixed(threshold)),',
     '            "above_threshold": True,'),

    ("M18_全部候选都算above_threshold", R,
     '            "above_threshold": bool(s_fixed >= scoring.to_fixed(threshold)),',
     '            "above_threshold": bool(s_fixed >= scoring.to_fixed(threshold)) or True,'),

    # --- 数据集/一致性 ----------------------------------------------------
    ("M19_rank从0开始", R,
     '    for i, (cpid, s_fixed) in enumerate(ranked, start=1):',
     '    for i, (cpid, s_fixed) in enumerate(ranked, start=0):'),

    ("M20_只重放第一张卡", R,
     '    for card in dataset.get("cards") or []:\n        rows.extend(replay_card(card, weights, threshold, card.get("matches") or []))',
     '    for card in (dataset.get("cards") or [])[:1]:\n        rows.extend(replay_card(card, weights, threshold, card.get("matches") or []))'),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("cal", "configs", "data", "tests", "tools",
                 "pytest.ini", "requirements.txt"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))


def run_tests(root):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([PY, "-m", "pytest", "-v", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts="],
                       cwd=root, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace", timeout=600,
                       creationflags=_NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rels = sorted({m[1] for m in MUTATIONS})
    before = {r: sha(os.path.join(HERE, r)) for r in rels}
    caught = missed = invalid = weak = 0
    for name, rel, old, new in MUTATIONS:
        src = open(os.path.join(HERE, rel), encoding="utf-8").read()
        if old not in src:
            invalid += 1
            print("[INVALID] %s  锚点没命中：%s" % (name, rel))
            continue
        with tempfile.TemporaryDirectory(prefix="rm_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            nb = body.replace(old, new, 1)
            if nb == body:
                invalid += 1
                print("[INVALID] %s  替换后未变" % name)
                continue
            open(tgt, "w", encoding="utf-8", newline="\n").write(nb)
            if tgt.endswith(".py"):
                try:
                    py_compile.compile(tgt, doraise=True)
                except py_compile.PyCompileError:
                    invalid += 1
                    print("[INVALID] %s  变异体语法错误，不算抓到" % name)
                    continue
            rc, out = run_tests(tmp)
            hits = [l for l in out.splitlines()
                    if l.startswith("FAILED") or l.startswith("ERROR tests/")]
            if rc != 0 and hits:
                caught += 1
                print("[CAUGHT] %s  -> 测试正确地变红了：%s" % (name, hits[0][:72]))
            elif rc != 0:
                weak += 1
                print("[WEAK] %s  rc=%d 无用例级失败，不算抓到" % (name, rc))
            else:
                missed += 1
                print("[MISSED] %s  改坏后测试仍全绿" % name)
    after = {r: sha(os.path.join(HERE, r)) for r in rels}
    unchanged = (before == after)
    print("\n" + "=" * 64)
    print("变异测试说明：上面每一条 CAUGHT 都是「故意改坏后测试变红」，")
    print("这是它应该有的样子。要看的是 MISSED —— 改坏了还全绿才是漏抓。")
    print("=" * 64)
    print("MUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d / WEAK %d"
          % (caught, missed, invalid, weak))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    return 0 if (missed == 0 and invalid == 0 and weak == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
