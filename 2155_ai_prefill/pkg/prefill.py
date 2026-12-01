# -*- coding: utf-8 -*-
"""预填管线：提示词 → 模型 → JSON Schema 校验 → 重试一次 → 降级。

这条链上每一步都要能被单独验证，所以拆成 provider / validator / pipeline 三层：
  - provider 只负责「给我一段文本」，可以是真实模型、录制回放或规则基线；
  - validator 只负责「这段文本合不合法」；
  - pipeline 负责编排与降级，不关心文本从哪来。

关键约束（工单原文）：
  - 不合法时重试 1 次；
  - 仍失败返回降级结果，且降级结果只有 title（= 输入前 30 字）；
  - 绝不把不合格 JSON 当作成功返回。
"""
from __future__ import annotations

import json

from . import schema_check, textguard


class FallbackResult(dict):
    """降级结果：标记出来，避免调用方误以为这是模型的正常输出。"""


def degraded(sentence: str) -> FallbackResult:
    s = (sentence or "").strip()
    return FallbackResult({
        "type": None,
        "reject_reason": "模型输出未通过校验，已降级",
        "category": None,
        "title": s[:30] if s else "（空输入）",
        "description": "",
        "industry_tags": [],
        "expire_days": 30,
        "confidence": 0.0,
        "missing_fields": [],
        "degraded": True,
    })


def post_check(obj, source_text: str, dictionary):
    """schema 之外的业务护栏：联系方式、编造金额、标签越界。

    返回错误列表。这些不属于 JSON Schema 能表达的约束（涉及跨字段与外部字典），
    但工单明确要求，所以必须单独判，并且判完同样走「重试 → 降级」。
    """
    errs = []
    blob = " ".join(str(obj.get(k) or "") for k in
                    ("title", "description", "reject_reason"))
    hits = textguard.find_contacts(blob)
    if hits:
        errs.append("输出含联系方式：%s" % ", ".join("%s(%s)" % (k, v) for k, v in hits[:3]))
    fab = textguard.fabricated_amounts(blob, source_text)
    if fab:
        errs.append("输出含编造金额：%s" % ", ".join(fab[:3]))
    allowed = set(dictionary["industry_tags"])
    bad_tags = [t for t in (obj.get("industry_tags") or []) if t not in allowed]
    if bad_tags:
        errs.append("industry_tags 出现字典外的值：%s" % ", ".join(bad_tags))
    return errs


def run(sentence: str, given_tags, provider, dictionary, repair_provider=None,
        max_attempts: int = 2):
    """执行一次预填。

    返回 dict：
      result     最终结果（可能是降级结果，带 degraded=True）
      attempts   调用次数（1 或 2）
      errors     每次失败的校验错误
      repaired   是否靠重试修好
    """
    schema = schema_check.load_schema()
    attempts = 0
    errors = []
    text = provider(sentence, given_tags)
    attempts += 1

    def check(text_value):
        try:
            obj = json.loads(text_value)
        except Exception as e:
            return None, ["输出不是合法 JSON：%s" % str(e)[:80]]
        ok, errs, _impl = schema_check.validate(obj, schema)
        errs = list(errs)
        if ok:
            errs = post_check(obj, sentence, dictionary)
        return (obj if not errs else None), errs

    obj, errs = check(text)
    errors.append(errs)

    if obj is None and repair_provider is not None and attempts < max_attempts:
        text2 = repair_provider(sentence, given_tags, text, errs)
        attempts += 1
        obj, errs = check(text2)
        errors.append(errs)

    if obj is None:
        return {"result": degraded(sentence), "attempts": attempts,
                "errors": errors, "repaired": False}
    return {"result": obj, "attempts": attempts, "errors": errors,
            "repaired": attempts > 1}
