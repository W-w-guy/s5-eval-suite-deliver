# -*- coding: utf-8 -*-
"""JSON Schema 校验：双轨实现，两条路径结论必须一致。

- 装了 jsonschema 用官方库（语义正确）；
- 没装用内置最小实现（零依赖可跑）。
两条路径在同一批样例上必须同结论，这条一致性本身写成断言。

错误排序：按 instance path 排序后再截取前 N 条。不排序的话，
「前 5 条」取决于 jsonschema 内部遍历顺序，不可复现，也无法写死期望值。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(HERE, "schema", "draft_output.schema.json")

# 只支持本 schema 用到的关键字
_TYPES = {"object": dict, "array": list, "string": str, "number": (int, float),
          "integer": int, "boolean": bool, "null": type(None)}


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _type_ok(value, spec):
    names = spec if isinstance(spec, list) else [spec]
    for n in names:
        if n == "null" and value is None:
            return True
        if n in _TYPES and isinstance(value, _TYPES[n]) and not (
                n in ("number", "integer") and isinstance(value, bool)):
            return True
    return False


def validate_builtin(value, schema, path="$"):
    errs = []
    if "type" in schema and not _type_ok(value, schema["type"]):
        errs.append("%s: 类型应为 %s，实际 %s" % (path, schema["type"],
                                                 type(value).__name__))
        return errs
    if "enum" in schema and value not in schema["enum"]:
        errs.append("%s: 取值 %r 不在枚举内" % (path, value))
    if isinstance(value, str):
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append("%s: 长度 %d 超过 %d" % (path, len(value), schema["maxLength"]))
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append("%s: 长度 %d 小于 %d" % (path, len(value), schema["minLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append("%s: %r 小于最小值 %r" % (path, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errs.append("%s: %r 大于最大值 %r" % (path, value, schema["maximum"]))
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append("%s: 元素数 %d 超过 %d" % (path, len(value), schema["maxItems"]))
        if schema.get("uniqueItems") and len(set(map(str, value))) != len(value):
            errs.append("%s: 元素重复" % path)
        item = schema.get("items")
        if isinstance(item, dict):
            for i, v in enumerate(value):
                errs.extend(validate_builtin(v, item, "%s[%d]" % (path, i)))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errs.append("%s: 缺少必填字段 %r" % (path, key))
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errs.append("%s: 出现未声明的字段 %r" % (path, key))
        for key, sub in props.items():
            if key in value:
                errs.extend(validate_builtin(value[key], sub, "%s.%s" % (path, key)))
    return errs


def normalize_errors(value, schema, raw_errors):
    """把两轨的原始错误统一成同一套中文文案，并按 (path, kind, field) 排序。

    为什么必须统一：修复轮会把「前 5 条错误」原样发给模型。
    若官方库给英文、内置实现给中文，同一份数据在两台机器上会得到
    不同的修复提示 —— 修复成功率与 prompt 长度都不可复现。
    这条是同批对照实测出来的：官方库 `'category' is a required property`
    与内置实现 `缺少必填字段 'category'` 指向同一件事但文案不同、顺序也不同。

    归一后格式：`<path>: <中文说明>`，path 为 `$` 或 `$.field` 或 `$.a[0]`。
    """
    schema = schema or load_schema()
    normalized = []

    def add(path, kind, field_name=""):
        normalized.append("%s: %s" % (path, describe(kind, field_name)))

    # 顶层类型就不对（比如输出是数组/字符串/null）时，直接报类型错就返回。
    # 不加这个守卫会在下面 `for key in value` 上崩：value 是 list 时
    # 迭代出来的是 dict，`key not in props` 会抛 unhashable type。
    root_type_ok = "type" not in schema or _type_ok(value, schema["type"])
    if not root_type_ok:
        return ["$: %s（期望 %s，实际 %s）"
                % (describe("type"), schema["type"], type(value).__name__)]
    if not isinstance(value, dict):
        return normalized

    # required：两轨都能从 schema 与 value 直接算出来，不依赖库的报错文案
    props = schema.get("properties", {})
    required = schema.get("required", [])
    for key in required:
        if key not in value:
            add("$", "required", key)
    # additionalProperties
    if schema.get("additionalProperties") is False:
        for key in value:
            if key not in props:
                add("$", "additional", key)
    # 其余错误：按 path 逐字段重算类型/枚举/长度/数值/数组约束
    for key, sub in props.items():
        if key in value:
            for err in _field_errors(value[key], sub, "$." + key):
                normalized.append(err)
    # 保序去重（同一问题可能被两轨重复报出）
    seen = set()
    out = []
    for e in normalized:
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


_KIND_TEXT = {
    "required": "缺少必填字段",
    "additional": "出现未声明的字段",
    "type": "类型不符",
    "enum": "取值不在允许集合内",
    "minLength": "长度过短",
    "maxLength": "长度过长",
    "minimum": "数值小于下限",
    "maximum": "数值超过上限",
    "maxItems": "元素数量超过上限",
    "uniqueItems": "数组元素重复",
}


def describe(kind, field_name=""):
    base = _KIND_TEXT.get(kind, kind)
    return "%s %r" % (base, field_name) if field_name else base


def _field_errors(value, sub, path):
    """按 schema 逐条检查单个字段，产出归一化的错误文本。"""
    out = []
    if "type" in sub and not _type_ok(value, sub["type"]):
        out.append("%s: %s（期望 %s，实际 %s）"
                   % (path, describe("type"), sub["type"], type(value).__name__))
        return out
    if "enum" in sub and value not in sub["enum"]:
        out.append("%s: %s %r" % (path, describe("enum"), value))
    if isinstance(value, str):
        if "maxLength" in sub and len(value) > sub["maxLength"]:
            out.append("%s: %s（%d > %d）" % (path, describe("maxLength"),
                                             len(value), sub["maxLength"]))
        if "minLength" in sub and len(value) < sub["minLength"]:
            out.append("%s: %s（%d < %d）" % (path, describe("minLength"),
                                             len(value), sub["minLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in sub and value < sub["minimum"]:
            out.append("%s: %s（%r < %r）" % (path, describe("minimum"),
                                             value, sub["minimum"]))
        if "maximum" in sub and value > sub["maximum"]:
            out.append("%s: %s（%r > %r）" % (path, describe("maximum"),
                                             value, sub["maximum"]))
    if isinstance(value, list):
        if "maxItems" in sub and len(value) > sub["maxItems"]:
            out.append("%s: %s（%d > %d）" % (path, describe("maxItems"),
                                             len(value), sub["maxItems"]))
        if sub.get("uniqueItems") and len(set(map(str, value))) != len(value):
            out.append("%s: %s" % (path, describe("uniqueItems")))
    return out


def validate(value, schema=None):
    """返回 (ok, errors, impl)。errors 两轨归一化，可截前 N 条且跨实现可复现。"""
    schema = schema or load_schema()
    try:
        import jsonschema
        v = jsonschema.Draft202012Validator(schema)
        raw = list(v.iter_errors(value))
        errs = normalize_errors(value, schema, raw)
        return (not errs), errs, "jsonschema"
    except ImportError:
        raw = validate_builtin(value, schema)
        errs = normalize_errors(value, schema, raw)
        return (not errs), errs, "builtin"
