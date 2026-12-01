# -*- coding: utf-8 -*-
"""配置校验：写错的 quirks 必须在加载期就炸，不能带病运行。

为什么单独一个文件：配置是本单的核心交付物（新增厂商靠它，不改代码）。
配置写错如果只在运行期暴露，会被误当成「厂商故障」排查，代价很高。

这里也覆盖「配置自相矛盾」——比如声明支持 json_schema 却不支持 json_object，
降级链会断裂，必须在加载期拒绝。
"""
from __future__ import annotations

import copy
import os
import tempfile

import pytest
import yaml

from gateway import quirks as Q

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "config", "gw_quirks.yaml")


def _write(tmp_path, mutate):
    """把真实配置读出来，交给 mutate 改，再写临时文件返回路径。"""
    with open(SRC, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    raw = copy.deepcopy(raw)
    mutate(raw)
    p = os.path.join(str(tmp_path), "quirks.yaml")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(raw, f, allow_unicode=True, sort_keys=False)
    return p


def test_real_config_loads():
    m = Q.load()
    assert set(m) == {"alpha", "beta", "gamma"}
    for q in m.values():
        assert q.base_url.startswith("https://")
        assert q.response_path.get("content")


def test_rejects_json_schema_without_json_object(tmp_path):
    """声明支持 json_schema 却不支持 json_object —— 降级链会断裂，必须拒绝。

    这条就是变异 M19 的落点：没有它，配置自相矛盾只会表现为
    conftest 导入崩溃（ERROR），看不出是哪条规则被违反。
    """
    def mutate(raw):
        raw["vendors"]["alpha"]["capabilities"]["json_object"] = False
    path = _write(tmp_path, mutate)
    with pytest.raises(Q.QuirksError) as ei:
        Q.load(path)
    assert "json_object" in str(ei.value)


def test_rejects_bad_finish_reason_target(tmp_path):
    """映射目标必须是五个归一值之一。"""
    def mutate(raw):
        raw["vendors"]["beta"]["finish_reason_map"]["max_tokens"] = "truncated"
    path = _write(tmp_path, mutate)
    with pytest.raises(Q.QuirksError) as ei:
        Q.load(path)
    assert "finish_reason_map" in str(ei.value)


def test_rejects_missing_required_section(tmp_path):
    """缺少必填段（如 response_path）必须在加载期报出来。"""
    def mutate(raw):
        del raw["vendors"]["gamma"]["response_path"]
    path = _write(tmp_path, mutate)
    with pytest.raises(Q.QuirksError) as ei:
        Q.load(path)
    assert "response_path" in str(ei.value)


def test_rejects_missing_capability_key(tmp_path):
    def mutate(raw):
        del raw["vendors"]["alpha"]["capabilities"]["streaming"]
    path = _write(tmp_path, mutate)
    with pytest.raises(Q.QuirksError) as ei:
        Q.load(path)
    assert "capabilities" in str(ei.value)


def test_rejects_empty_vendors(tmp_path):
    def mutate(raw):
        raw["vendors"] = {}
    path = _write(tmp_path, mutate)
    with pytest.raises(Q.QuirksError):
        Q.load(path)


def test_defaults_are_merged_into_vendor(tmp_path):
    """厂商段没写的超时字段，要能从 defaults 继承下来。"""
    m = Q.load()
    for q in m.values():
        assert "connect_s" in q.timeout, "%s 没有继承 defaults 的 connect_s" % q.name
        assert "max_connections" in q.pool


def test_vendor_override_wins_over_defaults(tmp_path):
    """厂商自己写的值优先于 defaults。"""
    m = Q.load()
    assert m["beta"].timeout["read_s"] == 90.0, "beta 自己的 read_s 没生效"
    assert m["alpha"].timeout["connect_s"] == 3.0
