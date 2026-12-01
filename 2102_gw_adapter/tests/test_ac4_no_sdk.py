# -*- coding: utf-8 -*-
"""AC4：代码中不 import 任何厂商官方 SDK（依赖清单可核对）。

两条独立路径：
  1. AST 扫所有 .py 的 import 语句（不是字符串搜索——字符串搜索会被注释和
     文档字符串误伤，也会漏掉 importlib 动态导入之外的常规写法）；
  2. 扫 requirements.txt 的包名。

检测器自身必须能命中：先造一段违规代码断言被识别，再断言真实代码 0 命中。
只断言后者的话，正则/名单写错会恒为 0 命中，是假绿。
"""
from __future__ import annotations

import ast
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 厂商官方 SDK 的顶层包名。命中任意一个即违规。
BANNED_SDKS = {
    "openai", "anthropic", "google", "google_generativeai", "generativeai",
    "dashscope", "zhipuai", "qianfan", "erniebot", "baidubce",
    "tencentcloud", "volcengine", "azure", "cohere", "mistralai",
    "together", "groq", "replicate", "ollama", "litellm",
}


def iter_py_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in
                   {"__pycache__", ".pytest_cache", ".git", "dist", "verify_logs"}]
        for f in sorted(files):
            if f.endswith(".py"):
                yield os.path.join(base, f)


def find_banned_imports(source: str, filename: str = "<src>"):
    """返回 [(顶层包名, 行号)]。用 AST，不用正则。"""
    tree = ast.parse(source, filename=filename)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top in BANNED_SDKS:
                    found.append((top, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.level:      # 相对导入不涉及外部包
                continue
            mod = (node.module or "").split(".")[0]
            if mod in BANNED_SDKS:
                found.append((mod, node.lineno))
    return found


def test_detector_catches_violation():
    """反证：检测器必须能抓到违规写法，否则下面的「0 命中」不可信。"""
    bad = "import openai\nfrom anthropic import Client\nimport os\n"
    hits = find_banned_imports(bad)
    names = [h[0] for h in hits]
    assert "openai" in names, "检测器漏掉了 import openai"
    assert "anthropic" in names, "检测器漏掉了 from anthropic import"


def test_detector_ignores_mentions_in_strings_and_comments():
    """检测器不能把注释、文档字符串、普通字符串当成 import。"""
    harmless = (
        '# 我们不使用 openai 官方 SDK\n'
        'DOC = "anthropic 的 SDK 也不允许"\n'
        "import json\n"
    )
    assert find_banned_imports(harmless) == []


def test_detector_ignores_relative_import():
    harmless = "from . import openai_like_helper\n"
    assert find_banned_imports(harmless) == []


def test_no_vendor_sdk_imported_in_source():
    """真实代码里必须 0 命中。"""
    violations = []
    for path in iter_py_files():
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        src = open(path, encoding="utf-8").read()
        for top, line in find_banned_imports(src, path):
            violations.append((rel, top, line))
    assert not violations, "发现厂商官方 SDK 导入：%s" % violations


def test_requirements_has_no_vendor_sdk():
    """依赖清单里也不能出现厂商 SDK。"""
    path = os.path.join(ROOT, "requirements.txt")
    assert os.path.exists(path), "缺少 requirements.txt"
    bad = []
    for raw in open(path, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name = re.split(r"[=<>!\[\s]", line, 1)[0].strip().lower()
        if name.replace("-", "_") in BANNED_SDKS:
            bad.append(name)
    assert not bad, "requirements.txt 里出现厂商 SDK：%s" % bad


def test_requirements_lists_only_allowed_packages(quirks_map=None):
    """正面清单：依赖只有 httpx / pyyaml / pytest 三类。"""
    path = os.path.join(ROOT, "requirements.txt")
    allowed = {"httpx", "pyyaml", "pytest", "pytest_asyncio", "pyyaml"}
    got = set()
    for raw in open(path, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if line:
            got.add(re.split(r"[=<>!\[\s]", line, 1)[0].strip().lower().replace("-", "_"))
    extra = {g for g in got if g not in allowed and g != "pytest_asyncio"}
    assert not extra, "requirements.txt 出现未预期的包：%s" % extra


def test_provider_adapter_is_protocol_not_sdk_subclass():
    """抽象层不能继承任何厂商 SDK 的基类。"""
    from gateway.adapter import OpenAICompatibleAdapter, ProviderAdapter
    assert issubclass(OpenAICompatibleAdapter, object)
    bases = [b.__module__ for b in OpenAICompatibleAdapter.__mro__[1:]]
    for m in bases:
        assert m.split(".")[0] not in BANNED_SDKS, "适配器继承了厂商 SDK：%s" % m
