# -*- coding: utf-8 -*-
"""修改幅度计算：把两份 JSON 按路径展开为字符串叶子，逐字段算编辑距离。

口径（与 README 第 2 节一致）：
  · 只比较「字符串叶子」；数字/布尔也按其文本形式作为叶子参与
  · 字段集合以**并集**为准：AI 有而最终稿没有 = 整段被删，反之 = 新增
  · 逐字段 Levenshtein 距离求和（不做跨字段匹配，字段是独立单元）
  · edit_ratio_bp = 总距离 / AI 原稿总字符数 × 10000，四舍五入到整数，上限 10000
    AI 原稿总字符数为 0 时：若最终稿也为空则 0；否则 10000（无中生有 = 完全替换）
  · 分档：0=原样采纳；≤1000bp(10%)=小改；≤3000bp(30%)=中改；>3000bp 大改
"""
from __future__ import annotations

import json

BP_MAX = 10000
SMALL_MAX_BP = 1000       # 10%
MEDIUM_MAX_BP = 3000      # 30%

TIERS = ("identical", "minor", "medium", "major")
TIER_LABELS = {"identical": "原样采纳", "minor": "小改",
               "medium": "中改", "major": "大改"}


class EditError(ValueError):
    """输入非法（不是合法 JSON、不是对象/数组等）。"""


def flatten(obj, prefix=""):
    """把 JSON 展开成 {路径: 字符串值}。

    数组下标用 [i] 形式，对象键用点号；标量（str/int/float/bool/None）都转成文本叶子。
    空对象/空数组不产生叶子（它们不携带内容）。
    """
    out = {}

    def walk(node, path):
        if isinstance(node, dict):
            for k in node:                      # 保持原顺序，便于路径可复现
                walk(node[k], ("%s.%s" % (path, k)) if path else str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, "%s[%d]" % (path, i))
        else:
            out[path] = _leaf_text(node)

    walk(obj, prefix)
    return out


def _leaf_text(v):
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        # 数字按 JSON 文本形式参与比较：整数不带小数点，浮点用 repr 的可逆形式
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return repr(v) if isinstance(v, float) else str(v)
    raise EditError("叶子类型不支持：%r" % (type(v),))


def levenshtein(a: str, b: str) -> int:
    """标准 Levenshtein 距离（插入/删除/替换各计 1）。"""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):                      # 让短的那个做行，省内存
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1,          # 删除
                           cur[j - 1] + 1,       # 插入
                           prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _parse(obj):
    if isinstance(obj, (str, bytes)):
        try:
            return json.loads(obj)
        except (json.JSONDecodeError, TypeError) as e:
            raise EditError("不是合法 JSON：%s" % e)
    if isinstance(obj, (dict, list)):
        return obj
    raise EditError("只接受 JSON 对象/数组或其文本形式，收到 %r" % (type(obj),))


def half_up_div(num: int, den: int) -> int:
    """非负整数的四舍五入除法（不用浮点，避免 0.5 边界漂移）。"""
    if den <= 0:
        raise EditError("分母必须为正")
    return (2 * num + den) // (2 * den)


def edit_ratio_bp(ai_content, final_content) -> int:
    """返回 0..10000 的整数基点。"""
    a = flatten(_parse(ai_content))
    bfl = flatten(_parse(final_content))

    ai_total_chars = sum(len(v) for v in a.values())
    paths = list(a) + [p for p in bfl if p not in a]

    total = 0
    for p in paths:
        total += levenshtein(a.get(p, ""), bfl.get(p, ""))

    if total == 0:
        return 0
    if ai_total_chars == 0:
        return BP_MAX                          # AI 原稿空、最终稿有内容 = 完全替换
    bp = half_up_div(total * BP_MAX, ai_total_chars)
    return bp if bp < BP_MAX else BP_MAX


def tier_of(bp: int) -> str:
    """按基点分档。"""
    if bp <= 0:
        return "identical"
    if bp <= SMALL_MAX_BP:
        return "minor"
    if bp <= MEDIUM_MAX_BP:
        return "medium"
    return "major"


def measure(ai_content, final_content) -> dict:
    """一次算全：基点、分档、逐字段明细（便于人工核对）。"""
    a = flatten(_parse(ai_content))
    bfl = flatten(_parse(final_content))
    ai_total = sum(len(v) for v in a.values())
    paths = list(a) + [p for p in bfl if p not in a]
    details = []
    total = 0
    for p in paths:
        av = a.get(p, "")
        bv = bfl.get(p, "")
        d = levenshtein(av, bv)
        total += d
        if d:
            details.append({"path": p, "ai": av, "final": bv, "distance": d})
    bp = edit_ratio_bp(ai_content, final_content)
    return {"edit_ratio_bp": bp, "tier": tier_of(bp),
            "ai_chars": ai_total, "total_distance": total,
            "changed_paths": details}
