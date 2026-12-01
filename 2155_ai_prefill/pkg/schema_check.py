# -*- coding: utf-8 -*-
"""JSON Schema 校验：双轨实现，两条路径结论必须一致。

- 装了 jsonschema 就用官方库；
- 没装就用内置的最小实现（只支持本 schema 用到的关键字）。

为什么要双轨：工单要求「用 JSON Schema 校验输出」，但买家环境不一定装库。
内置实现保证零依赖可跑；官方库保证语义正确。两者在同一批样例上必须同结论，
这条一致性本身写成断言（tests/test_ac1_assets.py）。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(HERE, "schema", "prefill_output.schema.json")


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


# --- 内置最小校验器 ---------------------------------------------------------
_TYPES = {
    "object": dict, "array": list, "string": str, "number": (int, float),
    "integer": int, "boolean": bool, "null": type(None),
}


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
    """返回错误列表（空 = 合法）。只覆盖本 schema 用到的关键字。"""
    errs = []
    if "type" in schema and not _type_ok(value, schema["type"]):
        errs.append("%s: 类型应为 %s，实际 %s" % (path, schema["type"], type(value).__name__))
        return errs
    if "enum" in schema and value not in schema["enum"]:
        errs.append("%s: 取值 %r 不在枚举 %r 内" % (path, value, schema["enum"]))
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
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, v in enumerate(value):
                errs.extend(validate_builtin(v, item_schema, "%s[%d]" % (path, i)))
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
    # allOf/if-then-else 只支持本 schema 这一种用法
    for sub in schema.get("allOf", []):
        cond = sub.get("if", {})
        hit = True
        for key, spec in (cond.get("properties") or {}).items():
            if key in value and "const" in spec and value[key] != spec["const"]:
                hit = False
        branch = sub.get("then") if hit else sub.get("else")
        if branch:
            errs.extend(validate_builtin(value, branch, path))
    return errs


def validate(value, schema=None):
    """双轨校验，返回 (ok, errors, impl)。"""
    schema = schema or load_schema()
    try:
        import jsonschema
        v = jsonschema.Draft202012Validator(schema)
        errs = ["%s: %s" % ("/".join(str(p) for p in e.path) or "$", e.message)
                for e in v.iter_errors(value)]
        return (not errs), errs, "jsonschema"
    except ImportError:
        errs = validate_builtin(value, schema)
        return (not errs), errs, "builtin"
