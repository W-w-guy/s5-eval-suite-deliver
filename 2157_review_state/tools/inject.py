# -*- coding: utf-8 -*-
"""缺陷注入：按 AC 分组往交付件里埋 8 处缺陷，每处都必须让指定测试变红。

与 tools/mutate.py 的分工（两者不可互相替代）：
  mutate  改【状态机规则本身】（删边、放过自审、CAS 失效…），证明每条规则被咬住；
  inject  改【覆盖报告/文档/错误码语义】与「表面满足、实质失效」处 ——
          这类缺陷 mutate 改不到，而它恰恰是最难自己发现的一类：
          报告还在、表格还齐、测试也绿，但买家按报告核对时对不上。

三条防假绿机制：
  1) 注入前后都断言「文件内容真的变了」，锚点没命中记【锚点未命中】；
  2) 全程在临时副本里做，跑完比对交付树 sha256 前后一致；
  3) 副本必须带 docs/ 与 data/（缺了会让「原件本身」先红，看着像代码坏了）。
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
COPY_ITEMS = ["app", "tests", "tools", "docs", "data", "pytest.ini", "requirements.txt"]
SKIP_DIRS = ("__pycache__", ".pytest_cache")

CASES = [
    ("I01", "AC1", "覆盖报告 CSV 少一行（216 单元变 215，汇总仍写 216）",
     "docs/transition_coverage.csv",
     "L2,expired,expire,no,INVALID_TRANSITION,INVALID_TRANSITION,-,PASS\n", "",
     "tests/test_ac1_coverage_report.py::test_csv_covers_full_matrix"),

    ("I02", "AC1", "CSV 把一个非法单元标成合法（报告与转换表矛盾）",
     "docs/transition_coverage.csv",
     "L2,expired,expire,no,", "L2,expired,expire,yes,",
     "tests/test_ac1_coverage_report.py::test_csv_legal_count_matches_state_table"),

    ("I03", "AC2", "自审拒绝仍生效但错误码换成 INVALID_TRANSITION（买家分不清原因）",
     "app/service.py",
     '"起草人不得审批自己的草稿",',
     '"起草人不得审批自己的草稿", code=INVALID_TRANSITION,',
     "tests/test_ac2_self_approval.py::test_drafter_approving_own_draft_is_forbidden"),

    ("I04", "AC3", "L0 仍拒绝 confirm 但错误码换成 NOT_DRAFTER",
     "app/service.py",
     "            if to_state is None:\n",
     "            if to_state is None and not (level == 'L0'):\n",
     "tests/test_ac3_l0.py"),

    ("I05", "AC4", "并发仍只成功一次但冲突码换成 INVALID_TRANSITION",
     "app/service.py",
     '"并发冲突：lock_version=%s 已被他人推进" % lv,',
     '"并发冲突：lock_version=%s 已被他人推进" % lv, code=INVALID_TRANSITION,',
     "tests/test_ac4_concurrency.py"),

    ("I06", "AC5", "过期状态对但动作记录的 comment 留空",
     "app/service.py",
     'comment="pending 超过 %d 天" % days,',
     'comment="",',
     "tests/test_ac5_expire.py"),

    ("I07", "AC5", "过期动作的 lock_before 写错（审计链对不上）",
     "app/service.py",
     "lock_before=row.lock_version, lock_after=new_lv))",
     "lock_before=new_lv, lock_after=new_lv))",
     "tests/test_ac5_expire.py"),

    ("I08", "范围", "覆盖报告 Markdown 的合法转换数改成 16（文档与实测矛盾）",
     "docs/transition_coverage.md",
     "| 合法转换 | 15 |", "| 合法转换 | 16 |",
     "tests/test_ac1_coverage_report.py::test_markdown_summary_matches_csv"),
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
        failed = [l for l in out.splitlines() if l.startswith("FAILED") or " FAILED " in l
                  or "ERROR" in l[:40]]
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
