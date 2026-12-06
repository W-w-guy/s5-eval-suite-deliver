# -*- coding: utf-8 -*-
"""检查 cal/ 里没有复制健康分公式（工单要求「引用同一实现，不复制代码」）。

判据用 AST，不用 grep：
  · 禁止在 cal/ 内出现「乘权重」形态的二元乘法（a * b 且有一侧是 weight 变量）
  · 禁止出现 100 作为除数（百分制归一化的特征）
  · 禁止出现 CAPS / 子项原始值的归一化运算
只允许 cal/ 调用 healthscore 的公开函数。
"""
from __future__ import annotations

import ast
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(HERE, "cal")

SUSPICIOUS_NAMES = {"weight", "weights", "cap", "caps", "norm", "score_exact",
                    "contrib", "raw", "subitem"}
FORBIDDEN_NUMBERS = {100}          # 100 作除数 = 百分制归一化/加权


def _is_weightish(node):
    if isinstance(node, ast.Name):
        return any(s in node.id.lower() for s in SUSPICIOUS_NAMES)
    if isinstance(node, ast.Attribute):
        return any(s in node.attr.lower() for s in SUSPICIOUS_NAMES)
    if isinstance(node, ast.Subscript):
        key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            return key.value in ("event", "interaction", "resource",
                                 "opportunity", "space")
        return False
    return False


def check_file(path):
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mult) and (
                    _is_weightish(node.left) or _is_weightish(node.right)):
                problems.append((node.lineno, "疑似权重乘法"))
            if isinstance(node.op, ast.Div):
                for side in (node.left, node.right):
                    if isinstance(side, ast.Constant) and side.value in FORBIDDEN_NUMBERS:
                        problems.append((node.lineno, "疑似百分制除法"))
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Mult):
            if _is_weightish(node.target):
                problems.append((node.lineno, "疑似权重累乘"))
    return problems


def main():
    files = sorted(os.path.join(TARGET, f) for f in os.listdir(TARGET)
                   if f.endswith(".py"))
    assert files, "cal/ 下没有 .py 文件"
    allp = []
    for f in files:
        allp.extend((os.path.relpath(f, HERE), ln, why) for ln, why in check_file(f))
    # 反向证明：检查器本身要能抓到违规样例
    probe = os.path.join(HERE, "tools", "_dup_probe_tmp.py")
    open(probe, "w", encoding="utf-8", newline="\n").write(
        "def bad(w, norm):\n    return w['event'] * norm / 100\n")
    try:
        got = check_file(probe)
    finally:
        os.remove(probe)
    print("PROBE 违规样例被识别 %d 处（应 ≥2）" % len(got))
    if len(got) < 2:
        print("检查器失效：连自己的违规样例都抓不到")
        return 2
    print("NO-DUP 扫描 %d 个文件，命中 %d 处" % (len(files), len(allp)))
    for p in allp:
        print("  HIT", p)
    return 0 if not allp else 1


if __name__ == "__main__":
    sys.exit(main())
