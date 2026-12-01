# -*- coding: utf-8 -*-
"""修复重试管线：校验 → 同模型修复 → 换备用模型修复 → 422 兜底。

工单原文的要求，逐条对应到代码：
  1. 第一次修复用**同一模型**，把原脱敏后消息 + 不合格输出 + 前 5 条校验错误
     + 固定指令「只输出修正后的 JSON，不要任何解释」→ `build_repair_messages`
  2. 仍不合格且功能**允许降级**时，用**下一个备用模型**重新生成一次
     → `allow_model_fallback` 开关，关掉则不走第 2 步
  3. 两步都失败返回 422 SCHEMA_VALIDATION_FAILED（附错误列表），
     记调用日志 status=schema_invalid → `GwError` + `CallLog`
  4. 额外调用最多 2 次，全部计入用量与配额 → `MAX_EXTRA_CALLS = 2` + `Usage.add`
  5. 绝不把不合格 JSON 当作成功返回 → 只有校验通过才返回 result

调用次数上限的算法（容易被写错的地方）：
    attempts = 1（首次） + 1（同模型修复） + 1（备用模型） = 3
    extra    = attempts - 1 = 2   ← 这才是「额外调用 2 次」的含义
所以 MAX_ATTEMPTS = 3 与 MAX_EXTRA_CALLS = 2 是同一个约束的两种表达，必须一致，
有断言守着（见 tests/test_ac1_first_fix.py::test_attempt_limits_are_consistent）。
"""
from __future__ import annotations

import json

from . import schema_check
from .types import CallLog, GwError, Usage

MAX_EXTRA_CALLS = 2          # 工单：额外调用最多 2 次
MAX_ATTEMPTS = 1 + MAX_EXTRA_CALLS
MAX_ERRORS_IN_PROMPT = 5     # 工单：前 5 条校验错误
FIXED_INSTRUCTION = "只输出修正后的 JSON，不要任何解释。"


def build_repair_messages(original_messages, bad_output: str, errors,
                          max_errors: int = MAX_ERRORS_IN_PROMPT):
    """构造修复轮的 messages。

    顺序固定：原消息（逐字，不改） → 不合格输出 → 前 N 条错误 → 固定指令。
    original_messages 不被修改（返回新列表），调用方可以继续用它做第二次修复。
    """
    msgs = [dict(m) for m in original_messages]
    shown = list(errors)[:max_errors]
    body_lines = ["【你上一次的输出】", bad_output, "", "【校验错误】"]
    body_lines += ["- %s" % e for e in shown]
    body_lines += ["", FIXED_INSTRUCTION]
    msgs.append({"role": "user", "content": "\n".join(body_lines)})
    return msgs


class RepairPipeline:
    """把一次「可能不合格」的结构化输出，变成「一定合格或明确 422」的结果。

    provider 协议（由调用方注入，便于单测与换实现）：
        provider(model, messages) -> (text, Usage, model_actually_used)
    真实实现里它是一次模型调用；测试里是脚本化的假模型。
    """

    def __init__(self, provider, primary_model: str,
                 fallback_model: str | None = None,
                 allow_model_fallback: bool = True,
                 schema: dict | None = None,
                 feature_code: str = "draft_prefill"):
        self.provider = provider
        self.primary_model = primary_model
        self.fallback_model = fallback_model
        self.allow_model_fallback = allow_model_fallback
        self.schema = schema or schema_check.load_schema()
        self.feature_code = feature_code
        # 一致性断言：两个上限必须指向同一件事
        assert MAX_ATTEMPTS == 1 + MAX_EXTRA_CALLS

    # --- 内部：调一次并校验 ------------------------------------------------
    def _call_and_check(self, model, messages, usage_total: Usage):
        text, usage, actual = self.provider(model, messages)
        usage_total.add(usage)
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            return None, text, ["$: 输出不是合法 JSON：%s" % str(e)[:80]], actual
        ok, errs, _impl = schema_check.validate(obj, self.schema)
        return (obj if ok else None), text, errs, actual

    # --- 对外：跑完整条链 --------------------------------------------------
    def run(self, messages, ):
        """返回 dict：ok / result / log。失败时抛 GwError(422)。"""
        usage = Usage()
        step_errors = []
        trace = []
        attempts = 0

        # ---- 第 0 步：首次调用（不在「额外调用」计数内）----
        obj, bad_text, errs, actual = self._call_and_check(
            self.primary_model, messages, usage)
        attempts += 1
        trace.append({"step": 0, "model": actual, "valid": obj is not None,
                      "error_count": len(errs)})
        if obj is not None:
            return {"ok": True, "result": obj,
                    "log": CallLog(feature_code=self.feature_code, status="valid",
                                   model_used=actual, attempts=attempts, usage=usage,
                                   errors=step_errors, repaired_at_step=None,
                                   trace=trace)}
        step_errors.append(errs)

        # ---- 第 1 步：同模型修复（额外调用 1/2）----
        repair_msgs = build_repair_messages(messages, bad_text, errs)
        obj, bad_text, errs, actual = self._call_and_check(
            self.primary_model, repair_msgs, usage)
        attempts += 1
        trace.append({"step": 1, "model": actual, "valid": obj is not None,
                      "error_count": len(errs)})
        if obj is not None:
            return {"ok": True, "result": obj,
                    "log": CallLog(feature_code=self.feature_code, status="valid",
                                   model_used=actual, attempts=attempts, usage=usage,
                                   errors=step_errors, repaired_at_step=1,
                                   trace=trace)}
        step_errors.append(errs)

        # ---- 第 2 步：换备用模型重新生成一次（额外调用 2/2）----
        # 工单原文：「仍不合格且功能允许降级时，用下一个备用模型重新生成一次」
        # 没配备用模型，或功能关掉了降级，就直接进 422——不能悄悄跳过还报成功。
        if self.allow_model_fallback and self.fallback_model:
            # 注意：这里用**原始消息**重新生成，不是修复消息。
            # 「重新生成」与「修补」是两种策略，工单把第 2 步明确写成前者。
            obj, bad_text, errs, actual = self._call_and_check(
                self.fallback_model, messages, usage)
            attempts += 1
            trace.append({"step": 2, "model": actual, "valid": obj is not None,
                          "error_count": len(errs)})
            if obj is not None:
                return {"ok": True, "result": obj,
                        "log": CallLog(feature_code=self.feature_code, status="valid",
                                       model_used=actual, attempts=attempts,
                                       usage=usage, errors=step_errors,
                                       repaired_at_step=2, trace=trace)}
            step_errors.append(errs)
        else:
            trace.append({"step": 2, "skipped": True,
                          "reason": ("未配置备用模型" if not self.fallback_model
                                     else "功能关闭了模型降级")})

        # ---- 兜底：422，绝不把不合格 JSON 当成功 ----
        log = CallLog(feature_code=self.feature_code, status="schema_invalid",
                      model_used=self.primary_model, attempts=attempts,
                      usage=usage, errors=step_errors, repaired_at_step=None,
                      trace=trace)
        raise GwError(
            "SCHEMA_VALIDATION_FAILED",
            "两次修复后仍不符合 Schema",
            http_status=422,
            detail={"errors": step_errors[-1], "attempts": attempts,
                    "usage": usage.__dict__, "log": log.to_dict()},
        )
