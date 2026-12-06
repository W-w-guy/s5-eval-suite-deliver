# -*- coding: utf-8 -*-
"""缺陷注入：按 AC 分组，往交付件里刻意埋 8 处缺陷，每处都必须让指定测试变红。

与 tools/mutate.py 的分工（两者不可互相替代）：
  mutate  改【源码】，证明代码里的每条规则都被断言咬住；
  inject  改【文档 / 数据 / 报告】和几处「表面满足、实质失效」的地方 ——
          这类缺陷 mutate 改不到，而它恰恰是 #2580 AC3 假绿的形态：
          抽屉还在、8 行还在、截图也好看，只是切过去看的还是活跃层。

三条防假绿机制：
  1) 注入前后都断言「文件内容真的变了」，锚点没命中记【锚点未命中】，
     既不算抓到也不算没抓到；
  2) 全程在 tempfile 临时副本里做，跑完比对交付树 sha256 前后一致；
  3) 副本里必须带 docs/ 与 data/ —— 排除掉它们会让「原件本身」先红，
     看起来像代码坏了。

注意：本脚本**故意不重跑 tools/gen_*.py**。注入了 docs/data 生成物之后再重新
生成，等于把缺陷覆盖掉，测试当然全绿 —— 那不是断言弱，是注入被自己擦掉了。
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
COPY_ITEMS = ["gateway", "tests", "tools", "data", "docs", "prompts", "schema",
              "pytest.ini", "requirements.txt", "README.md"]
SKIP_DIRS = ("__pycache__", ".pytest_cache")

CASES = [
    ("I01", "AC4", "报告把成功率改漂亮：20/30 -> 30/30（与复算不符）",
     "docs/repair_report.md",
     "| **一次修复成功** | **20 / 30 = 66.7%** |",
     "| **一次修复成功** | **30 / 30 = 100.0%** |",
     "tests/test_ac4_eval_report.py::test_report_rate_matches_recomputed"),

    ("I02", "AC4", "失败样例清单里删掉一条（清单看着齐，实际漏一条）",
     "docs/repair_report.md",
     "| D05 | D | 输出是数组不是对象 | $ |\n", "",
     "tests/test_ac4_eval_report.py::test_failed_samples_listed_in_report"),

    ("I03", "AC4", "把「全部与手写期望一致」这句话删掉（抹平稽核点）",
     "docs/repair_report.md",
     "30 条全部与手写期望一致（期望口径：A/B/C 桶应可一次修好，D 桶不应）。", "",
     "tests/test_ac4_eval_report.py::test_expectation_mismatch_is_surfaced_not_hidden"),

    ("I04", "AC4", "CSV 少一行（29 条当成 30 条交付）",
     "docs/repair_results.csv",
     "A01,A,缺 confidence,true,true,1,2,2,240,\n", "",
     "tests/test_ac4_eval_report.py::test_csv_has_30_rows"),

    ("I05", "AC4", "把 D 桶某条标成「可一次修好」（成功率虚高的来源）",
     "data/bad_samples_30.jsonl",
     '"id": "D01", "bucket": "D", "fixable_in_one_repair": false',
     '"id": "D01", "bucket": "D", "fixable_in_one_repair": true',
     "tests/test_ac4_eval_report.py::test_d_bucket_is_expected_unfixable"),

    ("I06", "AC2", "仍是 422 但错误列表返回空（表面合规、买家拿不到原因）",
     "gateway/repair.py",
     'detail={"errors": step_errors[-1], "attempts": attempts,',
     'detail={"errors": [], "attempts": attempts,',
     "tests/test_ac2_422_fallback.py::test_two_failed_repairs_raise_422_schema_invalid"),

    ("I07", "AC1", "修好了但 repaired_at_step 记 None（结果对、过程不可核）",
     "gateway/repair.py",
     "errors=step_errors, repaired_at_step=1,",
     "errors=step_errors, repaired_at_step=None,",
     "tests/test_ac1_first_fix.py"),

    ("I08", "AC3", "失败路径把用量清零（成功路径算对，失败路径漏记）",
     "gateway/repair.py",
     '        raise GwError(\n            "SCHEMA_VALIDATION_FAILED",\n            "两次修复后仍不符合 Schema",',
     '        usage.prompt_tokens = 0\n        raise GwError(\n            "SCHEMA_VALIDATION_FAILED",\n            "两次修复后仍不符合 Schema",',
     "tests/test_ac3_usage.py::test_usage_accumulates_over_three_calls"),
]


def _rm(path):
    if not os.path.exists(path):
        return
    for dp, dns, fns in os.walk(path, topdown=False):
        for f in fns:
            try:
                os.remove(os.path.join(dp, f))
            except OSError:
                pass
        for d in dns:
            try:
                os.rmdir(os.path.join(dp, d))
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


def _copy(src, dst):
    if os.path.isdir(src):
        for dp, dns, fns in os.walk(src):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            rel = os.path.relpath(dp, src)
            tgt = dst if rel == "." else os.path.join(dst, rel)
            os.makedirs(tgt, exist_ok=True)
            for f in fns:
                with open(os.path.join(dp, f), "rb") as fi:
                    open(os.path.join(tgt, f), "wb").write(fi.read())
    else:
        open(dst, "wb").write(open(src, "rb").read())


def tree_hash(root):
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS and d != ".git")
        for f in sorted(fns):
            if f.endswith(".pyc"):
                continue
            p = os.path.join(dp, f)
            h.update(os.path.relpath(p, root).replace(os.sep, "/").encode())
            h.update(open(p, "rb").read())
    return h.hexdigest()


def copy_tree():
    dst = os.path.join(tempfile.mkdtemp(prefix="inj_"), "c")
    os.makedirs(dst)
    for it in COPY_ITEMS:
        src = os.path.join(HERE, it)
        if os.path.exists(src):
            _copy(src, os.path.join(dst, it))
    return dst


def run_pytest(root, node):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, "-m", "pytest", "-v", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts=", node],
                       cwd=root, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    before = tree_hash(HERE)
    caught = missed = invalid = 0
    print("=" * 78)
    print("缺陷注入 共 %d 处（按 AC 分组）" % len(CASES))
    print("说明：下面每条 [CAUGHT] 都是「故意埋了缺陷，测试正确地变红了」，")
    print("      这是它应该有的样子。要看的是 [MISSED] —— 埋了还不红才是漏抓。")
    print("=" * 78)
    for cid, ac, desc, rel, old, new, node in CASES:
        root = copy_tree()
        fp = os.path.join(root, rel.replace("/", os.sep))
        txt = open(fp, encoding="utf-8").read() if os.path.exists(fp) else ""
        if old not in txt:
            invalid += 1
            print("[锚点未命中] %s [%s] %s  <- 注入本身没生效，不算通过" % (cid, ac, desc))
            _rm(os.path.dirname(root))
            continue
        open(fp, "w", encoding="utf-8", newline="\n").write(txt.replace(old, new, 1))
        if open(fp, encoding="utf-8").read() == txt:
            invalid += 1
            print("[锚点未命中] %s [%s] %s  <- 写入后内容未变" % (cid, ac, desc))
            _rm(os.path.dirname(root))
            continue
        rc, out = run_pytest(root, node)
        failed = [l for l in out.splitlines() if l.startswith("FAILED") or " FAILED " in l]
        if rc != 0 and failed:
            caught += 1
            print("[CAUGHT] %s [%s] %s" % (cid, ac, desc))
            print("         -> 测试正确地变红了：%s" % failed[0][:110])
        else:
            missed += 1
            print("[MISSED] %s [%s] %s  <- 埋了缺陷但测试仍绿（rc=%d）" % (cid, ac, desc, rc))
        _rm(os.path.dirname(root))

    ok = (missed == 0 and invalid == 0)
    print("\n" + "=" * 78)
    print("注入测试说明：上面每条 CAUGHT 都是「故意改坏后测试变红」，这是它应该有的样子。")
    print("=" * 78)
    print("INJECT SUMMARY  INJECT %s（抓到 %d/%d，未抓 %d，失效 %d）"
          % ("PASS" if ok else "FAIL", caught, len(CASES), missed, invalid))
    after = tree_hash(HERE)
    print("交付树未改动 %s" % ("PASS" if before == after else
                         "FAIL - 注入污染了交付树！%s vs %s" % (before[:12], after[:12])))
    return 0 if (ok and before == after) else 1


if __name__ == "__main__":
    sys.exit(main())
