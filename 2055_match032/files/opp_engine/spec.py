# -*- coding: utf-8 -*-
"""配置格式：阶段列表 / 合法跳转 / 前置条件 / 回退与重开规则。

引擎不硬编码任何阶段名——撮合商机与采购流程共用同一套代码，只换配置。
"""
from __future__ import annotations

from dataclasses import dataclass


class SpecError(ValueError):
    """配置不合法：缺键、未知阶段、自环、重复阶段、不可达阶段。"""


@dataclass(frozen=True)
class Transition:
    to: str
    requires: tuple = ()
    requires_reason: bool = False


@dataclass(frozen=True)
class Config:
    name: str
    stages: tuple
    entry: str
    terminal: tuple
    hold_stage: str
    reopen_to: str
    reopen_days: int
    transitions: dict
    any_stage_exits: tuple = ()
    revert_max_steps: int = 1

    def validate(self) -> None:
        if not self.name:
            raise SpecError("name 不能为空")
        if len(set(self.stages)) != len(self.stages):
            raise SpecError("stages 有重复：%s" % (self.stages,))
        if self.entry not in self.stages:
            raise SpecError("entry 不在 stages 内：%s" % self.entry)
        for s in (self.hold_stage, self.reopen_to):
            if s not in self.stages:
                raise SpecError("阶段不存在：%s" % s)
        for s in self.terminal:
            if s not in self.stages:
                raise SpecError("terminal 阶段不存在：%s" % s)
        for s in self.any_stage_exits:
            if s not in self.stages:
                raise SpecError("any_stage_exits 阶段不存在：%s" % s)
        if self.reopen_days < 0:
            raise SpecError("reopen_days 不能为负")
        if self.revert_max_steps < 1:
            raise SpecError("revert_max_steps 至少为 1")
        if self.entry in self.terminal:
            raise SpecError("入口不能是终态：%s" % self.entry)
        for frm, ts in self.transitions.items():
            if frm not in self.stages:
                raise SpecError("跳转起点不存在：%s" % frm)
            seen = set()
            for t in ts:
                if t.to not in self.stages:
                    raise SpecError("跳转终点不存在：%s" % t.to)
                if t.to == frm:
                    raise SpecError("自环不允许：%s" % frm)
                if t.to in seen:
                    raise SpecError("重复跳转：%s->%s" % (frm, t.to))
                seen.add(t.to)
                if t.requires_reason and t.to not in self.any_stage_exits:
                    # 只提示不报错：显式跳转也允许要求原因
                    pass
        seen, stack = {self.entry}, [self.entry]
        while stack:
            cur = stack.pop()
            for t in self.transitions.get(cur, ()):
                if t.to not in seen:
                    seen.add(t.to)
                    stack.append(t.to)
        for e in self.any_stage_exits:
            if e not in seen:
                seen.add(e)
                stack.append(e)
        unreach = [s for s in self.stages if s not in seen]
        if unreach:
            raise SpecError("不可达阶段：%s" % unreach)


def load(obj) -> Config:
    if not isinstance(obj, dict):
        raise SpecError("配置必须是 JSON 对象")
    need = ("name", "stages", "entry", "terminal", "hold_stage",
            "reopen_to", "reopen_days", "transitions")
    miss = [k for k in need if k not in obj]
    if miss:
        raise SpecError("缺少键：%s" % miss)
    trans = {}
    for frm, items in (obj.get("transitions") or {}).items():
        lst = []
        for it in items or []:
            lst.append(Transition(to=it["to"],
                                  requires=tuple(it.get("requires") or ()),
                                  requires_reason=bool(it.get("requires_reason"))))
        trans[frm] = tuple(lst)
    cfg = Config(
        name=str(obj["name"]),
        stages=tuple(obj["stages"]),
        entry=str(obj["entry"]),
        terminal=tuple(obj.get("terminal") or ()),
        hold_stage=str(obj["hold_stage"]),
        reopen_to=str(obj["reopen_to"]),
        reopen_days=int(obj["reopen_days"]),
        transitions=trans,
        any_stage_exits=tuple(obj.get("any_stage_exits") or ()),
        revert_max_steps=int(obj.get("revert_max_steps", 1)),
    )
    cfg.validate()
    return cfg
