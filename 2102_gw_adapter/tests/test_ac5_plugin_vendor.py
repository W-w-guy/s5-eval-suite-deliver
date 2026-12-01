# -*- coding: utf-8 -*-
"""配置驱动的最强证明：新增第四家厂商，只改 YAML，代码零改动。

做法：
  1. 把真实配置复制一份，在末尾追加一家结构**又不一样**的厂商 delta；
  2. 用这份配置构造适配器，喂它的 fixture，断言归一结果与前三家同形；
  3. 全程不改 gateway/ 下任何 .py —— 这条测试通过，就说明「新增厂商只需配置」。

为什么值得单独写：只说「配置驱动」是形容词。能拿出来的证据是——
加一家没见过的厂商，代码一行不动，测试照样绿。这比任何描述都硬。

delta 的刻意差异：
  - 正文在 candidates[0].parts[0].payload，不是 message.content
  - 结束原因叫 finished_by，取值 done / cut_off / blocked / used_tool
  - usage 在 meta.counts 下，键名 in / out / sum
  - 错误体是 {"fault": {"reason": ..., "desc": ...}}
"""
from __future__ import annotations

import json
import os
import tempfile

import httpx
import pytest
import yaml

from gateway.adapter import OpenAICompatibleAdapter
from gateway.quirks import QuirksError, load
from gateway.types import GwError, GwMessage, GwRequest

from tests.conftest import ROOT, make_adapter, run

SRC = os.path.join(ROOT, "config", "gw_quirks.yaml")

DELTA_QUIRKS = {
    "display_name": "Delta（第四家，结构又不同，仅用于证明配置驱动）",
    "base_url": "https://delta.fict.example.invalid/v2",
    "capabilities": {"json_schema": False, "json_object": False,
                     "streaming": True, "tool_calls": True},
    "response_path": {
        "content": "candidates.0.parts.0.payload",
        "finish_reason": "candidates.0.finished_by",
        "model": "meta.model_name",
        "tool_calls": "candidates.0.parts.0.calls",
        "stream_content": "candidates.0.parts.0.payload",
        "stream_finish_reason": "candidates.0.finished_by",
    },
    "finish_reason_map": {
        "done": "stop",
        "cut_off": "length",
        "blocked": "content_filter",
        "used_tool": "tool_calls",
    },
    "usage_path": {"prompt": "meta.counts.in",
                   "completion": "meta.counts.out",
                   "total": "meta.counts.sum"},
    "error": {"code_path": "fault.reason", "message_path": "fault.desc",
              "code_map": {"bad_key": "AUTH_FAILED", "slow_down": "RATE_LIMITED",
                           "unsafe": "CONTENT_FILTERED"}},
    "content_filter": {"statuses": [400], "codes": ["unsafe"]},
    "timeout": {"read_s": 30.0},
}

DELTA_BODIES = {
    "normal": {
        "candidates": [{"parts": [{"payload": "这是一条虚构的回复"}],
                        "finished_by": "done"}],
        "meta": {"model_name": "delta-x1",
                 "counts": {"in": 111, "out": 22, "sum": 133}},
    },
    "no_usage": {
        "candidates": [{"parts": [{"payload": "这是一条虚构的回复"}],
                        "finished_by": "done"}],
        "meta": {"model_name": "delta-x1"},
    },
    "cut": {
        "candidates": [{"parts": [{"payload": "被截断的虚构内容"}],
                        "finished_by": "cut_off"}],
        "meta": {"model_name": "delta-x1",
                 "counts": {"in": 100, "out": 5, "sum": 105}},
    },
}


def _config_with_delta(tmpdir):
    with open(SRC, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    raw["vendors"]["delta"] = DELTA_QUIRKS
    p = os.path.join(tmpdir, "quirks_with_delta.yaml")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(raw, f, allow_unicode=True, sort_keys=False)
    return p


def test_fourth_vendor_normalizes_with_zero_code_change(tmp_path):
    """新增 delta 后，归一结果的键集合必须与前三家完全一致。"""
    cfg = _config_with_delta(str(tmp_path))
    m = load(cfg)
    assert "delta" in m, "第四家没被加载"
    q = m["delta"]

    def handler(request):
        return httpx.Response(200, json=DELTA_BODIES["normal"])

    adapter = OpenAICompatibleAdapter(q, transport=httpx.MockTransport(handler))
    req = GwRequest(messages=[GwMessage("user", "在找冷链配送")], model="delta-x1")
    resp = run(adapter.chat(req))

    d = resp.to_dict()
    assert set(d.keys()) == {"text", "finish_reason", "usage", "model",
                             "vendor", "vendor_finish_reason"}
    assert d["text"] == "这是一条虚构的回复"
    assert d["finish_reason"] == "stop"
    assert d["vendor"] == "delta"
    assert d["vendor_finish_reason"] == "done"
    assert d["usage"]["prompt_tokens"] == 111
    assert d["usage"]["completion_tokens"] == 22
    assert d["usage"]["total_tokens"] == 133
    assert d["usage"]["estimated"] is False


def test_fourth_vendor_finish_reason_mapping(tmp_path):
    cfg = _config_with_delta(str(tmp_path))
    q = load(cfg)["delta"]
    assert q.normalized_finish_reason("done") == "stop"
    assert q.normalized_finish_reason("cut_off") == "length"
    assert q.normalized_finish_reason("blocked") == "content_filter"
    assert q.normalized_finish_reason("used_tool") == "tool_calls"
    assert q.normalized_finish_reason("whatever") == "error"


def test_fourth_vendor_estimates_usage_when_missing(tmp_path):
    """第四家没给 usage 时同样走估算——这条路径对它是自动生效的。"""
    cfg = _config_with_delta(str(tmp_path))
    q = load(cfg)["delta"]

    def handler(request):
        return httpx.Response(200, json=DELTA_BODIES["no_usage"])

    adapter = OpenAICompatibleAdapter(q, transport=httpx.MockTransport(handler))
    req = GwRequest(messages=[GwMessage("user", "在找冷链配送")], model="delta-x1")
    resp = run(adapter.chat(req))
    assert resp.usage.estimated is True
    assert resp.usage.total_tokens > 0


def test_fourth_vendor_content_filter(tmp_path):
    cfg = _config_with_delta(str(tmp_path))
    q = load(cfg)["delta"]

    def handler(request):
        return httpx.Response(400, json={"fault": {"reason": "unsafe",
                                                   "desc": "内容未通过"}})

    adapter = OpenAICompatibleAdapter(q, transport=httpx.MockTransport(handler))
    req = GwRequest(messages=[GwMessage("user", "x")], model="delta-x1")
    with pytest.raises(GwError) as ei:
        run(adapter.chat(req))
    assert ei.value.code == "CONTENT_FILTERED"
    assert ei.value.vendor_code == "unsafe"


def _scan_vendor_literals(source: str):
    """扫一段源码里出现的厂名字面量。返回 [(行号, 值)]。"""
    import ast
    known = {"alpha", "beta", "gamma", "delta"}
    hits = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and node.value in known:
            hits.append((node.lineno, node.value))
    return hits


def test_vendor_literal_scanner_catches_violation():
    """自证：扫描器必须能抓到硬编码，否则下面的 0 命中不可信。"""
    bad = 'VENDOR = "delta"\nif name == "alpha":\n    pass\n'
    hits = _scan_vendor_literals(bad)
    assert ("delta" in [h[1] for h in hits]) and ("alpha" in [h[1] for h in hits]), hits


def test_vendor_literal_scanner_ignores_comments_and_docstrings():
    """注释与文档字符串里提到厂名不算硬编码——但要区分：字符串字面量算。"""
    harmless = '# 支持 alpha / beta / gamma\nX = 1\n'
    assert _scan_vendor_literals(harmless) == []


def test_no_gateway_source_file_was_touched():
    """硬证据：gateway/ 下没有任何针对 delta 的特殊分支。

    用 AST 扫 gateway/*.py 的字面量，不允许出现厂名硬编码。
    这条防的是「测试通过了，但其实是代码里偷偷加了 if vendor == 'delta'」。
    """
    import ast
    offenders = []
    gw = os.path.join(ROOT, "gateway")
    for f in sorted(os.listdir(gw)):
        if not f.endswith(".py"):
            continue
        src = open(os.path.join(gw, f), encoding="utf-8").read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value in ("delta", "Delta"):
                    offenders.append((f, node.lineno, node.value))
    assert not offenders, "gateway 代码里出现了厂商名硬编码：%s" % offenders


def test_vendor_names_only_appear_in_config():
    """厂商名只能出现在配置与测试里，不能出现在实现里。

    实现里出现厂商名，意味着写了 if/else 分支，配置驱动就是假的。
    """
    import ast
    known = {"alpha", "beta", "gamma", "delta"}
    gw = os.path.join(ROOT, "gateway")
    hits = []
    for f in sorted(os.listdir(gw)):
        if not f.endswith(".py"):
            continue
        src = open(os.path.join(gw, f), encoding="utf-8").read()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Constant) and node.value in known:
                hits.append((f, node.lineno, node.value))
    assert not hits, "实现里出现厂商名字面量（说明存在硬编码分支）：%s" % hits
