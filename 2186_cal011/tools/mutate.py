# -*- coding: utf-8 -*-
"""变异测试：把关键规则逐个改坏，每处都必须让测试变红。

为什么必须有它：只断言「测试全绿」的话，断言写歪了、数据里没有该分支，
测试照样全绿而缺陷照样在。改坏了还不红，说明那条规则根本没被测到。

三种结局分开记：
  CAUGHT   改坏后测试确实失败了（说明该规则被测住了）
  MISSED   改坏后测试仍然全绿（该规则没被测到 —— 断言或数据有问题）
  INVALID  锚点没命中 / 改坏后是语法错误（变异本身失效，不算抓到）

安全：所有改动都在临时副本里做，交付树只读；跑完比对源文件 sha256 未变。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MS = "matchscore/__init__.py"
CLI = "cal/cli.py"
GEN = "tools/gen_fixtures.py"

# (名称, 相对路径, 原文, 改坏后)
MUTATIONS = [
    ("M01_排序改成升序", MS,
     "    return (-score_bp, candidate_pid)",
     "    return (score_bp, candidate_pid)"),

    ("M02_同分按降序", MS,
     "    return (-score_bp, candidate_pid)",
     "    return (-score_bp, [-ord(c) for c in candidate_pid])"),

    ("M03_同分不按pid_按输入顺序", MS,
     "    scored.sort(key=lambda t: sort_key(t[0], t[1]))",
     "    scored.sort(key=lambda t: sort_key(t[0], t[1])) if False else scored.sort(key=lambda t: -t[1])"),

    ("M04_合计不校验", MS,
     "    if total != 100:",
     "    if False:"),

    ("M05_单项上限放宽到100", MS,
     "WEIGHT_MAX_PCT = 50         # 单项不超过 0.5",
     "WEIGHT_MAX_PCT = 100        # 单项不超过 0.5"),

    ("M06_步长不校验", MS,
     "        if v % WEIGHT_STEP_PCT != 0:",
     "        if False:"),

    ("M07_允许bool当权重", MS,
     "        if isinstance(v, bool) or not isinstance(v, int):",
     "        if not isinstance(v, int):"),

    ("M08_允许小数权重", MS,
     "        if isinstance(v, bool) or not isinstance(v, int):",
     "        if isinstance(v, bool):"),

    ("M09_rank从0开始", MS,
     "    for i, (cid, sbp) in enumerate(scored, 1):",
     "    for i, (cid, sbp) in enumerate(scored, 0):"),

    ("M10_阈值比较改成大于", MS,
     '                    "above_min_display": sbp >= md})',
     '                    "above_min_display": sbp > md})'),

    ("M11_打分漏掉history项", MS,
     "    for k in FEATURES:",
     "    for k in FEATURES[:-1]:"),

    ("M12_打分不校验特征范围", MS,
     "        if fv < 0 or fv > 100:",
     "        if False:"),

    # ★ 必须抄整行（含行尾注释）：check_no_residue 按【行块】比较，
    #   只写 `VERSION = "2.3.1"` 会因为源树那行后面带注释而对不上，
    #   闸门就会误报「锚点失效」——板上有同款教训。
    ("M13_版本号写错", MS,
     'VERSION = "2.3.1"          # 生产匹配模块版本号，会写进输出每一行',
     'VERSION = "2.3.0"          # 生产匹配模块版本号，会写进输出每一行'),

    ("M14_默认权重改一项", MS,
     '    "industry": 30,',
     '    "industry": 25,'),

    ("M15_不写match_version", CLI,
     '                "match_version": matchscore.VERSION,',
     '                "match_version": "",'),

    ("M16_配置非法时仍产出文件", CLI,
     "    except ConfigError as e:\n        sys.stderr.write(\"[CONFIG_ERROR] %s\\n\" % e)\n        return 2",
     "    except ConfigError as e:\n        sys.stderr.write(\"[CONFIG_ERROR] %s\\n\" % e)\n        return 0"),

    ("M17_输出漏demand_pid", CLI,
     '                "demand_pid": demand_pid,',
     '                "demand_pid": "",'),

    ("M18_按pid分组改成按候选", CLI,
     '    for demand_pid, pairs in group_by_demand(rows):',
     '    for demand_pid, pairs in group_by_demand(rows)[:1]:'),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("matchscore", "cal", "tests", "data", "tools", "pytest.ini"):
        s = os.path.join(HERE, item)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.exists(s):
            shutil.copy2(s, os.path.join(dst, item))


def _run_pytest(workdir):
    args = [sys.executable, "-m", "pytest", "-q", "--no-header",
            "-p", "no:cacheprovider", "-o", "addopts=", "tests"]
    r = subprocess.run(args, cwd=workdir, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    out = (r.stdout or "") + (r.stderr or "")
    failed = [l for l in out.splitlines() if l.startswith("FAILED")]
    return r.returncode, failed


def main():
    files = sorted({m[1] for m in MUTATIONS})
    before = {f: sha(os.path.join(HERE, f)) for f in files}

    caught = missed = invalid = 0
    for name, rel, old, new in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="mut_")
        _copy(tmp)
        fp = os.path.join(tmp, rel)
        src = open(fp, encoding="utf-8").read()
        if old not in src:
            invalid += 1
            print("[INVALID] %s  锚点没命中：%s" % (name, rel))
            continue
        patched = src.replace(old, new, 1)
        open(fp, "w", encoding="utf-8", newline="\n").write(patched)
        # 改坏后若是语法错误，那是变异本身失效，不算抓到
        try:
            compile(patched, fp, "exec")
        except SyntaxError as e:
            invalid += 1
            print("[INVALID] %s  改坏后语法错误：%s" % (name, e))
            continue
        rc, failed = _run_pytest(tmp)
        if failed:
            caught += 1
            print("[CAUGHT] %s  %s" % (name, failed[0][:110]))
        elif rc != 0:
            # 非零退出但没有用例级 FAILED（如收集错误）——不算抓到，如实报
            invalid += 1
            print("[INVALID] %s  非零退出但没有用例级失败（rc=%d）" % (name, rc))
        else:
            missed += 1
            print("[MISSED] %s  改坏了但测试仍全绿" % name)

    after = {f: sha(os.path.join(HERE, f)) for f in files}
    unchanged = before == after
    print("\nMUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d" % (caught, missed, invalid))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    if not unchanged:
        diff = [f for f in files if before[f] != after[f]]
        print("  被改动的文件：%s" % diff)
    return 0 if (missed == 0 and invalid == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
