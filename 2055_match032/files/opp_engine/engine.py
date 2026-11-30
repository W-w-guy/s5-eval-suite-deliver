# -*- coding: utf-8 -*-
"""配置驱动的阶段状态机。所有判定只看 Config，不看阶段名字。"""
from __future__ import annotations

from datetime import datetime, timezone

from .spec import Config, Transition


class EngineError(Exception):
    def __init__(self, code, http, detail=None):
        super().__init__(code)
        self.code = code
        self.http = int(http)
        self.detail = detail or {}


def _dt(s):
    if isinstance(s, datetime):
        return s if s.tzinfo else s.replace(tzinfo=timezone.utc)
    t = str(s).replace("Z", "+00:00")
    d = datetime.fromisoformat(t)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


DEFAULT_PREDICATES = {
    "both_willing": lambda ctx: all((ctx.get("willingness") or {}).get(k) for k in ("buyer", "seller")),
    "has_meeting_record": lambda ctx: len(ctx.get("meetings") or []) >= 1,
    "closing_record": lambda ctx: bool(ctx.get("closing_record")),
}

_EXPLAIN = {
    "both_willing": "双方意愿未全部确认",
    "has_meeting_record": "至少需要 1 条约见记录",
    "closing_record": "需先经结项接口写入结项记录",
}


class Engine:
    """一个 Engine 实例绑定一份 Config，可被任意业务配置复用。"""

    def __init__(self, cfg: Config, predicates=None):
        self.cfg = cfg
        self.predicates = dict(DEFAULT_PREDICATES if predicates is None else predicates)

    def targets(self, stage):
        """当前阶段可去的目标（含任意阶段可用的出口）。"""
        if stage in self.cfg.terminal:
            return {}
        out = {}
        for t in self.cfg.transitions.get(stage, ()):
            out[t.to] = t
        for s in self.cfg.any_stage_exits:
            if s == stage:
                continue          # 不允许自环（on_hold 不能再结项成 on_hold）
            out.setdefault(s, Transition(to=s, requires_reason=True))
        return out

    def allowed_targets(self, stage):
        return tuple(sorted(self.targets(stage)))

    def is_legal(self, frm, to):
        return to in self.targets(frm)

    def advance(self, stage, to_stage, ctx=None):
        """返回新阶段；非法则抛 EngineError。

        终态不需要单独判：targets() 对终态返回空表，非法跳转在这里统一成 409。
        （曾写过一个 `if stage in terminal` 分支，实测是死代码——删掉后行为不变。）
        """
        ctx = dict(ctx or {})
        trans = self.targets(stage).get(to_stage)
        if trans is None:
            raise EngineError("ILLEGAL_TRANSITION", 409,
                              {"from": stage, "to": to_stage,
                               "allowed": self.allowed_targets(stage)})
        if trans.requires_reason and not str(ctx.get("reason") or "").strip():
            raise EngineError("REASON_REQUIRED", 422, {"to": to_stage, "field": "reason"})
        unmet = [n for n in trans.requires if not self._check(n, ctx)]
        if unmet:
            raise EngineError("PRECONDITION_FAILED", 422,
                              {"to": to_stage, "unmet": unmet,
                               "explain": self.explain(unmet, ctx)})
        return to_stage

    def _check(self, name, ctx):
        fn = self.predicates.get(name)
        if fn is None:
            raise EngineError("PRECONDITION_UNKNOWN", 500, {"precondition": name})
        return bool(fn(ctx))

    def explain(self, unmet, ctx):
        out = []
        for n in unmet:
            if n == "both_willing":
                w = ctx.get("willingness") or {}
                miss = [k for k in ("buyer", "seller") if not w.get(k)]
                out.append("%s：缺少 %s 的确认" % (_EXPLAIN[n], "、".join(miss) or "双方"))
            elif n == "has_meeting_record":
                out.append("%s，当前 %d 条" % (_EXPLAIN[n], len(ctx.get("meetings") or [])))
            else:
                out.append(_EXPLAIN.get(n) or ("前置条件未满足：%s" % n))
        return out

    def revert_target(self, history, actor_role, reason):
        """只能由主管退一步，且必须填原因。"""
        if actor_role != "supervisor":
            raise EngineError("FORBIDDEN_REVERT", 403, {"actor_role": actor_role})
        if not str(reason or "").strip():
            raise EngineError("REASON_REQUIRED", 422, {"field": "reason"})
        hist = list(history or [])
        if len(hist) < 2:
            raise EngineError("NO_PREVIOUS_STAGE", 409, {"history_len": len(hist)})
        steps = min(self.cfg.revert_max_steps, len(hist) - 1)
        return hist[-1 - steps]["stage"]

    def reopen(self, stage, held_at, now=None):
        now = _dt(now or datetime.now(timezone.utc))
        if stage != self.cfg.hold_stage:
            raise EngineError("ILLEGAL_TRANSITION", 409,
                              {"from": stage, "expected": self.cfg.hold_stage})
        if not held_at:
            raise EngineError("REOPEN_WINDOW_EXPIRED", 409, {"why": "missing_held_at"})
        # 按自然日算：第 90 天当日仍可重开，第 91 天起拒绝。
        # 不用小数天——那会让「恰好 90 天」因几微秒的执行间隔被判过期。
        days = (now.date() - _dt(held_at).date()).days
        if days > self.cfg.reopen_days:
            raise EngineError("REOPEN_WINDOW_EXPIRED", 409,
                              {"held_days": days, "limit": self.cfg.reopen_days})
        return self.cfg.reopen_to
