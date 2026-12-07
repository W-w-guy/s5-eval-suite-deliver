# -*- coding: utf-8 -*-
"""交付物注入测试：往**交付物本身**注入缺陷，每类都必须让 verify 变红。

与 tools/mutate.py 的分工（两者不可互相替代）：
  - mutate 改的是规则/引擎（算价逻辑坏了会被抓到吗）；
  - inject 改的是交付物（文件缺了/内容空了/数值被改坏了会被抓到吗）。
工单【交付物】那一行（用例文件 / 期望 JSON / PDF 样例 / 运行报告 / README）必须逐项有断言，
只跑 mutate 会漏掉「测试全绿但交付物缺失」这一类（#2597 实测踩到）。

三条防假绿机制（缺一条整份注入就不可信）：
  1) 注入前先断言「文件内容真的变了」，锚点没命中报 INVALID（既不算抓到也不算没抓到）；
  2) 跑完比对交付树 sha256 前后一致（注入只在临时副本里做，防残留进包）；
  3) 副本里保留 report/（V47 会看它，副本里没有会让每个注入都「抓到」= 假绿）。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _tree_hash(root):
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in ("__pycache__", ".pytest_cache", ".git"))
        for f in sorted(fns):
            fp = os.path.join(dp, f)
            h.update(os.path.relpath(fp, root).replace(os.sep, "/").encode("utf-8"))
            h.update(open(fp, "rb").read())
    return h.hexdigest()


def _copy(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", ".pytest_cache", ".git"))


def _env():
    e = dict(os.environ, PYTHONIOENCODING="utf-8", AGENT_SKIP_SHOTS="1",
             CLAWHUNT_SKIP_BROWSER="1")
    e.pop("CLAWHUNT_REQUIRE_BROWSER", None)   # 与 SKIP_BROWSER 同时为真会互相毒化
    return e


def _run(root):
    # ★ 这里**故意不跑 tools/gen.py**（与 tools/mutate.py 相反）：
    #   注入的目标就是 gen 的产物（期望 JSON / PDF / docs）。先跑 gen 会把它重新造好，
    #   于是「删掉一份 JSON」「改坏 total_cents」这两类永远 MISSED —— 实测 #2809 就是这样
    #   （I06/I07/I08 三个 MISSED）。mutate 要先 gen 是因为它改的是引擎、断言读的是产物；
    #   inject 改的就是产物，所以不能再生成。
    r = subprocess.run([sys.executable, os.path.join("tools", "verify.py")], cwd=root,
                       env=_env(), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    fails = [l for l in (r.stdout or "").splitlines() if l.startswith("[FAIL]")]
    tail = fails[0][:110] if fails else ((r.stdout or "").strip().splitlines() or [""])[-1][:110]
    return r.returncode, tail


# (名称, 相对路径, 注入函数) —— 每类只坏一处，且必须落在工单【交付物】点名的文件上
def _del(rel):
    def f(root):
        p = os.path.join(root, rel.replace("/", os.sep))
        before = os.path.exists(p)
        os.remove(p)
        return before
    return f


def _truncate(rel, n=10):
    def f(root):
        p = os.path.join(root, rel.replace("/", os.sep))
        old = open(p, "rb").read()
        open(p, "wb").write(old[:n])
        return len(old) > n
    return f


def _edit_json(rel, key):
    def f(root):
        import json
        p = os.path.join(root, rel.replace("/", os.sep))
        d = json.load(open(p, encoding="utf-8"))
        old = d.get(key)
        d[key] = (old or 0) + 1
        json.dump(d, open(p, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        return d[key] != old
    return f


_PDF_PATCH = r"""
import sys
sys.path.insert(0, "pkg")
import engine as E, quote_service as QS, pdfwriter as PW
q = E.QUOTES[0]
req = {"tier": q["tier"], "space_type": q["space_type"], "room_no": q["room_no"],
       "term_months": q["term_months"], "pay_method": q["pay_method"],
       "discount": str(E.QUOTE_DISCOUNT)}
rec, _ = QS.create(req, seq=1)
lines = QS.build_pdf_lines(None, req, E.calc(q), rec["quote_no"])
lines = [ln.replace("15 天内有效", "30 天内有效") for ln in lines]
assert any("30 天内有效" in ln for ln in lines), "页脚替换没命中"
data = PW.build_pdf(lines, title="\u62a5\u4ef7\u5355 %s" % rec["quote_no"])
open("data/quotes/q1_%s.pdf" % rec["quote_no"], "wb").write(data)
print(len(data))
"""


def _pdf_footer_other_days(rel):
    """把落盘那份 PDF 样例的页脚天数改成另一种取值（本次退回的缺陷形态）。

    为什么走子进程：PDF 是压缩流，不能按字节替换；只能在副本里用 pkg 自己的
    pdfwriter 重建一份覆盖落盘文件。子进程隔离可避免主进程已 import 的模块串味。
    """
    def f(root):
        p = os.path.join(root, rel.replace("/", os.sep))
        before = open(p, "rb").read() if os.path.exists(p) else b""
        r = subprocess.run([sys.executable, "-c", _PDF_PATCH], cwd=root, env=_env(),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=NO_WINDOW)
        after = open(p, "rb").read() if os.path.exists(p) else b""
        return bool(before) and before != after
    return f


CASES = [
    ("I01 删掉 README.md（工单点名的运行说明）", "README.md", _del("README.md")),
    ("I02 README 被截成 10 字节（空壳交付）", "README.md", _truncate("README.md")),
    ("I03 删掉 ACCEPTANCE.md（逐条 AC 四元组）", "ACCEPTANCE.md", _del("ACCEPTANCE.md")),
    ("I04 删掉 DATA_PROVENANCE.md（数据来源）", "DATA_PROVENANCE.md", _del("DATA_PROVENANCE.md")),
    ("I05 删掉用例文件 tests/test_examples.py", "tests/test_examples.py",
     _del("tests/test_examples.py")),
    ("I06 删掉一份期望金额 JSON", "data/expected/q3.json", _del("data/expected/q3.json")),
    ("I07 改坏期望 JSON 的 total_cents（+1 分）", "data/expected/q1.json",
     _edit_json("data/expected/q1.json", "total_cents")),
    ("I08 删掉一份报价单 PDF 样例", "data/quotes/q1_QT-2026-0001.pdf",
     _del("data/quotes/q1_QT-2026-0001.pdf")),
    ("I09 删掉运行报告 report/verify_win.log", "report/verify_win.log",
     _del("report/verify_win.log")),
    ("I10 落盘 PDF 的页脚被改成另一种有效期天数（正文 15 天 / 页脚 30 天）",
     "data/quotes/q1_QT-2026-0001.pdf",
     _pdf_footer_other_days("data/quotes/q1_QT-2026-0001.pdf")),
]


def main():
    before = _tree_hash(ROOT)
    tmp = tempfile.mkdtemp(prefix="inj_")
    caught = missed = invalid = 0
    for name, rel, fn in CASES:
        d = tempfile.mkdtemp(prefix="inj1_", dir=tmp)
        cand = os.path.join(d, "c")
        _copy(ROOT, cand)
        changed = fn(cand)
        if not changed:
            print("[INVALID] %s -> 注入没生效（文件本就不存在或内容未变）" % name)
            invalid += 1
            continue
        rc, tail = _run(cand)
        if rc != 0 and tail.startswith("[FAIL]"):
            print("[CAUGHT ] %s -> verify 正确地变红了：%s" % (name, tail))
            caught += 1
        else:
            print("[MISSED ] %s -> verify 仍全绿（rc=%d），这条交付物没被断言看住" % (name, rc))
            missed += 1
    after = _tree_hash(ROOT)
    print("交付树未被改动：%s" % ("是" if before == after else "否（注入残留！）"))
    if before != after:
        invalid += 1
    print("INJECT SUMMARY  抓到 %d/%d，未抓 %d，失效 %d"
          % (caught, len(CASES), missed, invalid))
    return 0 if (missed == 0 and invalid == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
