# -*- coding: utf-8 -*-
"""测试共用夹具。

假模型：按脚本返回预设文本，并记录每次调用（模型名 + messages）。
这样 AC1/AC2/AC3 里「调用次数」「用量累加」都是**真实观测**，
不是靠被测实现自报。

刻意不装 pytest-asyncio：本单管线是同步的，不需要异步插件。
"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gateway import repair as R          # noqa: E402
from gateway.types import Usage          # noqa: E402

SAMPLES = os.path.join(ROOT, "data", "bad_samples_30.jsonl")


def load_samples():
    with open(SAMPLES, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


class ScriptedProvider:
    """按脚本返回文本的假模型。

    script: {model_name: [第1次返回, 第2次返回, ...]}
    同一模型被多次调用时按顺序取；取完后重复最后一个。
    """

    def __init__(self, script, usage_per_call=(100, 20)):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []                    # [(model, messages)]
        self.usage_per_call = usage_per_call

    def __call__(self, model, messages):
        idx = sum(1 for m, _ in self.calls if m == model)
        seq = self.script.get(model) or ["{}"]
        text = seq[idx] if idx < len(seq) else seq[-1]
        self.calls.append((model, [dict(m) for m in messages]))
        p, c = self.usage_per_call
        return text, Usage(prompt_tokens=p, completion_tokens=c,
                           total_tokens=p + c, estimated=False), model

    def models_called(self):
        return [m for m, _ in self.calls]


BASE_MSGS = [{"role": "system", "content": "你是资源发布助手，只输出 JSON。"},
             {"role": "user", "content": "我们有一批面向连锁餐饮门店的数字化收银渠道，想找做供应链的合作方"}]


@pytest.fixture()
def base_messages():
    return [dict(m) for m in BASE_MSGS]


@pytest.fixture(scope="session")
def samples():
    return load_samples()


@pytest.fixture(scope="session")
def schema():
    from gateway import schema_check
    return schema_check.load_schema()
