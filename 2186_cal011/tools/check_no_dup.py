# -*- coding: utf-8 -*-
"""检查 cal/ 里没有复制匹配打分公式（工单要求「引用同一实现，不复制代码」）。

判据用 AST，不用 grep：
  · 禁止在 cal/ 内出现「乘权重」形态的二元乘法（a * b 且一侧是 feature/weight 变量）
  · 禁止出现 100 作除数（百分制归一化的特征）
  · 禁止出现权重累乘（AugAssign *=）
只允许 cal/ 调用 matchscore 的公开函数。

★ 自证：先用一份违规样例证明检查器能抓到，再看实际结论。
  只报「0 命中」的检查器可能是正则写错恒不命中，那是假绿。
"""
from __future__ import annotations

import ast
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(HERE, "cal")

SUSPICIOUS_NAMES = {"weight", "weights", "feature", "features", "score",
                    "score_bp", "w", "f", "fv"}
FEATURE_KEYS = {"industry", "region", "scale", "intent", "history"}
FORBIDDEN_NUMBERS = {100, 10000}       # 百分制 / 基点换算


def _weightish(node):
    if isinstance(node, ast.Name):
        low = node.id.lower()
        return any(s in low for s in SUSPICIOUS_NAMES)
    if isinstance(node, ast.Attribute):
        return any(s in node.attr.lower() for s in SUSPICIOUS_NAMES)
    if isinstance(node, ast.Subscript):
        k = node.slice
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            return k.value in FEATURE_KEYS
        return False
    return False


def check_file(path):
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mult) and (
                    _weightish(node.left) or _weightish(node.right)):
                problems.append((node.lineno, "疑似权重乘法"))
            if isinstance(node.op, ast.Div):
                for side in (node.left, node.right):
                    if isinstance(side, ast.Constant) and side.value in FORBIDDEN_NUMBERS:
                        problems.append((node.lineno, "疑似百分制/基点换算除法"))
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Mult):
            if _weightish(node.target):
                problems.append((node.lineno, "疑似权重累乘"))
    return problems


def main():
    files = sorted(os.path.join(TARGET, f) for f in os.listdir(TARGET)
                   if f.endswith(".py"))
    if not files:
        print("[FAIL] cal/ 下没有 .py 文件")
        return 1
    allp = []
    for f in files:
        allp.extend((os.path.relpath(f, HERE), ln, why) for ln, why in check_file(f))

    probe = os.path.join(HERE, "tools", "_dup_probe_tmp.py")
    open(probe, "w", encoding="utf-8", newline="\n").write(
        "def bad(w, f):\n    t = w['industry'] * f\n    return t / 100\n")
    try:
        got = check_file(probe)
    finally:
        os.remove(probe)
    print("PROBE 违规样例被识别 %d 处（应 >=2）" % len(got))
    if len(got) < 2:
        print("[FAIL] 检查器自身失效：连违规样例都抓不到，『0 命中』没有意义")
        return 2
    print("NO-DUP 扫描 %d 个文件，命中 %d 处" % (len(files), len(allp)))
    for rel, ln, why in allp:
        print("  [HIT] %s:%d  %s" % (rel, ln, why))
    if allp:
        print("[FAIL] cal/ 里出现了打分公式（应改为调用 matchscore）")
        return 1
    print("[PASS] cal/ 未复制匹配打分公式")
    return 0


if __name__ == "__main__":
    sys.exit(main())
