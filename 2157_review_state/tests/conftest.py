# -*- coding: utf-8 -*-
"""公共夹具。

判据上的两条自觉约束：
  · 所有时间都注入固定 now，不用 datetime.now()，产物与断言才可复现。
  · 用于「不该发生」的断言必须配反向对照（同输入只改一个条件就要通过），
    否则断言可能只是因为前置条件没满足而恒真。
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from app.iam_stub import IamStub  # noqa: E402
from app.service import ReviewStateMachine, build_schema, make_engine  # noqa: E402

# 固定基准时刻：2026-03-02 00:00:00 UTC（周一）
NOW = datetime(2026, 3, 2, 0, 0, 0)

ORG = "org-1"
SITE = "site-a"
SITE_B = "site-b"


@pytest.fixture()
def engine(tmp_path):
    url = "sqlite+pysqlite:///" + str(tmp_path / "rv.db").replace("\\", "/")
    eng = make_engine(url, connect_args={"timeout": 30, "check_same_thread": False})
    build_schema(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def iam():
    stub = IamStub()
    # 员工（只能 confirm 等 L1 动作）
    stub.add("emp-1", ["employee"], [SITE])
    # 起草人本人是「主管」且与草稿同 site —— 用于 AC2：
    # 刻意让他同时具备主管角色，否则拦住他的是「不是主管」，自审规则永远测不到
    stub.add("sup-drafter", ["supervisor"], [SITE])
    # 另一位合规主管（不是起草人、不是提交人）
    stub.add("sup-2", ["supervisor"], [SITE])
    # 第三个合规主管，用于并发
    stub.add("sup-3", ["supervisor"], [SITE])
    # 主管但在别的 site（用于 site 不匹配分支）
    stub.add("sup-other-site", ["supervisor"], [SITE_B])
    return stub


@pytest.fixture()
def machine(engine, iam):
    return ReviewStateMachine(engine, iam)


def make_l1(machine, **kw):
    p = dict(org_id=ORG, site_id=SITE, feature_key="ai_summary", level="L1",
             content="摘要内容", actor_id="emp-1", drafter_id="emp-1", now=NOW)
    p.update(kw)
    return machine.create(**p)


def make_l2(machine, **kw):
    p = dict(org_id=ORG, site_id=SITE, feature_key="ai_contract_check", level="L2",
             content="合同核对内容", actor_id="emp-1", drafter_id="emp-1", now=NOW)
    p.update(kw)
    return machine.create(**p)


def make_l0(machine, **kw):
    p = dict(org_id=ORG, site_id=SITE, feature_key="ai_lead_suggest", level="L0",
             content="线索建议", actor_id="emp-1", drafter_id="emp-1", now=NOW)
    p.update(kw)
    return machine.create(**p)
