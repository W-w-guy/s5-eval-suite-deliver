# -*- coding: utf-8 -*-
"""变异自测：把关键实现改坏，每处都必须让测试变红。

三条纪律（都是踩过的坑）：
  1. 只在临时副本上改，交付树只读；跑完断言源文件 sha256 未变。
  2. 变异体写入后先 py_compile —— 语法错误导致的 rc=4 是「收集失败」，
     不是「断言抓住」，两者混在一起会让 CAUGHT 数虚高。
  3. 必须出现用例级 FAILED 行才算 CAUGHT；只有非零退出码记 WEAK。
  4. 锚点写完整行（含行尾注释），子串锚点会造成误报/漏报。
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

T = "pkg/textguard.py"
B = "pkg/baseline.py"
S = "pkg/schema_check.py"
P = "pkg/prefill.py"
PR = "prompts/prefill_v2.md"
E = "pkg/eval_helpers.py"

MUTATIONS = [
    ("M01_联系方式检测恒不命中", T,
     'def find_contacts(text: str):\n    """返回命中的 (kind, 原文片段) 列表。"""\n    hits = []',
     'def find_contacts(text: str):\n    """返回命中的 (kind, 原文片段) 列表。"""\n    hits = []\n    return hits'),

    ("M02_手机号正则少一位", T,
     r'("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),',
     r'("mobile", re.compile(r"(?<!\d)1[3-9]\d{8}(?!\d)")),'),

    ("M03_金额检测恒空", T,
     '    out = []\n    for m in _AMOUNT.finditer(text or ""):',
     '    out = []\n    return out\n    for m in _AMOUNT.finditer(text or ""):'),

    ("M04_编造金额一律放过", T,
     '        if round(_norm_amount(raw), 6) not in src:\n            bad.append(raw)',
     '        if False:\n            bad.append(raw)'),

    ("M05_分类恒为单一类", B,
     "def classify_category(sentence: str):\n    for code, rx in _CATEGORY:",
     "def classify_category(sentence: str):\n    return 'professional_service'\n    for code, rx in _CATEGORY:"),

    ("M06_type恒判供给", B,
     "def classify_type(sentence: str) -> str:\n    a = _first_index(_SUPPLY, sentence)",
     "def classify_type(sentence: str) -> str:\n    return 'supply'\n    a = _first_index(_SUPPLY, sentence)"),

    ("M07_无视无效输入", B,
     "def detect_invalid(sentence: str):\n    for rx, why in _INVALID:",
     "def detect_invalid(sentence: str):\n    return None\n    for rx, why in _INVALID:"),

    ("M08_描述下限放宽到0", S,
     'def load_schema():\n    with open(SCHEMA_PATH, encoding="utf-8") as f:\n        return json.load(f)',
     'def load_schema():\n    with open(SCHEMA_PATH, encoding="utf-8") as f:\n        s = json.load(f)\n    s["properties"]["description"]["minLength"] = 0\n    for b in s.get("allOf", []):\n        for br in ("then", "else"):\n            d = b.get(br, {}).get("properties", {}).get("description")\n            if isinstance(d, dict) and "minLength" in d:\n                d["minLength"] = 0\n    return s'),

    ("M09_降级结果不标记", P,
     '        "degraded": True,',
     '        "degraded": False,'),

    # 变异必须真的删掉标签：只改「白名单（共 30 个）」这几个字，标签仍留在同一行，
    # 断言照样通过 —— 这种「改了个说法但行为不变」的变异等于没变异。
    ("M10_提示词删掉标签白名单", PR,
     "   白名单（共 30 个）：餐饮、零售、制造业、物流、医疗健康、教育、建筑、农业、能源、文旅、",
     "   白名单（此处略）："),

    ("M11_内置校验恒真", S,
     'def validate_builtin(value, schema, path="$"):\n    """返回错误列表（空 = 合法）。只覆盖本 schema 用到的关键字。"""\n    errs = []',
     'def validate_builtin(value, schema, path="$"):\n    """返回错误列表（空 = 合法）。只覆盖本 schema 用到的关键字。"""\n    errs = []\n    return errs'),

    ("M12_后置检查不查编造金额", P,
     "    fab = textguard.fabricated_amounts(blob, source_text)",
     "    fab = []"),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("pkg", "prompts", "schema", "data", "tests", "docs",
                 "tools", "pytest.ini", "requirements.txt", "verify.py"):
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
                       encoding="utf-8", errors="replace", timeout=600)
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
        with tempfile.TemporaryDirectory(prefix="pf_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            open(tgt, "w", encoding="utf-8", newline="\n").write(body.replace(old, new, 1))
            if tgt.endswith(".py"):
                try:
                    py_compile.compile(tgt, doraise=True)
                except py_compile.PyCompileError as e:
                    invalid += 1
                    print("[INVALID] %s  变异体语法错误，不算抓到" % name)
                    continue
            rc, out = run_tests(tmp)
            hits = [l for l in out.splitlines()
                    if l.startswith("FAILED") or l.startswith("ERROR tests/")]
            if rc != 0 and hits:
                caught += 1
                print("[CAUGHT] %s  %s" % (name, hits[0][:88]))
            elif rc != 0:
                weak += 1
                print("[WEAK] %s  rc=%d 无用例级失败，不算抓到" % (name, rc))
            else:
                missed += 1
                print("[MISSED] %s  改坏后测试仍全绿" % name)
    after = {r: sha(os.path.join(HERE, r)) for r in rels}
    unchanged = (before == after)
    print("\nMUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d / WEAK %d"
          % (caught, missed, invalid, weak))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    return 0 if (missed == 0 and invalid == 0 and weak == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
