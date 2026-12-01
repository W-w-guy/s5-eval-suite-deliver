# -*- coding: utf-8 -*-
"""测试共用夹具。

刻意不装 pytest-asyncio：买家环境不一定有这个插件。
异步调用统一用 asyncio.run() 包裹，只依赖标准库 + pytest。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gateway import quirks as Q            # noqa: E402
from gateway.adapter import OpenAICompatibleAdapter   # noqa: E402
from gateway.types import GwMessage, GwRequest        # noqa: E402

FIXTURES = os.path.join(ROOT, "fixtures")
VENDORS = ("alpha", "beta", "gamma")
CASES = ("normal", "no_usage", "truncated", "tool_calls", "filtered", "upstream_error")


def run(coro):
    """在同步测试里跑协程。"""
    return asyncio.run(coro)


@pytest.fixture(scope="session")
def quirks_map():
    return Q.load()


def load_fixture(vendor, case):
    with open(os.path.join(FIXTURES, "%s_%s.json" % (vendor, case)), encoding="utf-8") as f:
        return json.load(f)


def make_adapter(quirks_map, vendor, body, status=200):
    """用 MockTransport 喂 fixture，真的走 adapter 代码路径。"""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)
    return OpenAICompatibleAdapter(quirks_map[vendor],
                                   transport=httpx.MockTransport(handler))


@pytest.fixture()
def simple_request():
    return GwRequest(messages=[GwMessage("system", "你是资源发布助手"),
                               GwMessage("user", "在找冷链配送的合作方")],
                     model="demo-model")
