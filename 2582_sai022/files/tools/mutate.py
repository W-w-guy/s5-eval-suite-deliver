# -*- coding: utf-8 -*-
"""变异测试：把关键逻辑逐一改坏，断言 verify 必须变红。

三个结局要分清（混在一起会让「N/N 全抓到」变成假象）：
  CAUGHT  变红且输出里有 FAIL 行（有用例级失败）
  MISSED  仍然全绿 —— 断言没咬住，是真缺陷
  INVALID 锚点没命中 / 改完编译不过 / 崩溃无 FAIL —— 变异本身失效，不算抓到

全部变异在临时副本里做，交付树只读：直接在交付树上改再还原，
一旦中途被打断（超时、崩溃）就会把坏代码留在包里。
"""
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

MUTS = [
    ("M1", "app/modules/sai/eval/runner.py",
     'THRESH = {"schema_pass": 0.98, "no_source_fill": 0.02, "tier_consistency": 0.75, "relation_acc": 0.8',
     'THRESH = {"schema_pass": 0.0, "no_source_fill": 9.9, "tier_consistency": 0.0, "relation_acc": 0.0',
     "门槛全部失效（任何结果都算达标）"),
    ("M2", "app/modules/sai/eval/runner.py",
     '"schema_pass_rate": round((n - len(schema_fail)) / n, 4),',
     '"schema_pass_rate": 1.0,',
     "Schema 通过率恒为 1.0"),
    ("M3", "app/modules/sai/eval/runner.py",
     '        json.dump(m, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)',
     '        pass',
     "不写 JSON 报告"),
    ("M4", "app/modules/sai/eval/runner.py",
     '        m["no_source_fill_rate"] = round(no_src / filled, 4) if filled else 0.0',
     '        m["no_source_fill_rate"] = 0.0',
     "无来源填写率恒为 0"),
    ("M5", "app/modules/sai/eval/predictor.py",
     'SRC_RANK = {"官网": 0, "第三方库": 1, "新闻稿": 2}',
     'SRC_RANK = {"官网": 2, "第三方库": 1, "新闻稿": 0}',
     "来源权威度顺序反转（冲突样例应判错）"),
    ("M6", "tools/pii_scan.py",
     '"手机号": re.compile(r"(?<!\\d)1[3-9]\\d{9}(?!\\d)")',
     '"手机号": re.compile(r"(?!x)x")',
     "手机号正则失效（AC4 自测应失败）"),
    ("M7", "app/modules/sai/eval/runner.py",
     'def load(task):',
     'def load(task):\n    return []\n\n\ndef _orig_load(task):',
     "load 返回空（AC1/AC2 应失败）"),
]


def _rmtree(path):
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass
        for d in dirs:
            try:
                os.rmdir(os.path.join(root, d))
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


def run_verify(root):
    return subprocess.run([sys.executable, "verify_2582.py"], cwd=root, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          creationflags=NO_WINDOW, timeout=600)


def main():
    tmp = tempfile.mkdtemp(prefix="mut2582_")
    work = os.path.join(tmp, "pkg")
    shutil.copytree(HERE, work, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", ".pytest_cache", "*.zip"))
    print("副本：%s" % work)

    base = run_verify(work)
    if base.returncode != 0:
        print("[ABORT] 原件就不绿，变异无意义")
        print((base.stdout or "")[-1200:])
        return 2
    print("[ OK ] 原件基线全绿")
    for l in (base.stdout or "").splitlines():
        if l.startswith("TOTAL"):
            print("       " + l.strip())

    caught = missed = invalid = 0
    for mid, rel, old, new, desc in MUTS:
        path = os.path.join(work, rel)
        src = open(path, encoding="utf-8").read()
        if old not in src:
            print("[INVALID] %-3s %s —— 锚点没命中（%s）" % (mid, desc, rel))
            invalid += 1
            continue
        backup = src
        open(path, "w", encoding="utf-8", newline="\n").write(src.replace(old, new, 1))
        try:
            py_compile.compile(path, doraise=True)
        except py_compile.PyCompileError as e:
            print("[INVALID] %-3s %s —— 改完编译不过：%s" % (mid, desc, str(e)[:70]))
            open(path, "w", encoding="utf-8", newline="\n").write(backup)
            invalid += 1
            continue
        r = run_verify(work)
        out = (r.stdout or "") + (r.stderr or "")
        fails = [l for l in out.splitlines() if l.startswith("[FAIL]")]
        if r.returncode != 0 and fails:
            print("[CAUGHT ] %-3s %s —— 测试正确地变红了（%d 条）例：%s"
                  % (mid, desc, len(fails), fails[0][:64]))
            caught += 1
        elif r.returncode != 0 and not fails:
            print("[INVALID] %-3s %s —— 非零退出但无 FAIL 行（崩溃），不算抓到" % (mid, desc))
            invalid += 1
        else:
            print("[MISSED ] %-3s %s —— 改坏了测试仍全绿，断言没咬住" % (mid, desc))
            missed += 1
        open(path, "w", encoding="utf-8", newline="\n").write(backup)

    total = caught + missed + invalid
    print("\nMUTATION %s（%d/%d 被抓到，MISSED %d，INVALID %d）"
          % ("PASS" if (missed == 0 and invalid == 0) else "FAIL",
             caught, total, missed, invalid))
    print("说明：每条 [CAUGHT] 都是「故意改坏 -> 测试变红」，这是它该有的样子；要盯 MISSED 与 INVALID。")
    _rmtree(tmp)
    return 0 if (missed == 0 and invalid == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
