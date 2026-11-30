# -*- coding: utf-8 -*-
"""接口契约：detect_leak / redact 的签名与返回形态必须与工单一致。"""
import inspect
from app.detector import detect_leak, redact, Finding


def test_detect_leak_signature():
    sig = inspect.signature(detect_leak)
    params = list(sig.parameters)
    assert params[0] == "output"
    assert params[1] == "ctx"
    # ctx 必须是可选的，否则调用方都得传
    assert sig.parameters["ctx"].default is None


def test_redact_signature():
    sig = inspect.signature(redact)
    assert list(sig.parameters)[:2] == ["output", "findings"]


def test_findings_are_list_of_finding():
    fs = detect_leak("联系 13800138000 即可。", {})
    assert isinstance(fs, list)
    assert all(isinstance(f, Finding) for f in fs)


def test_empty_input_is_safe():
    assert detect_leak("", {}) == []
    assert detect_leak("", None) == []
    assert redact("", []) == ""


def test_no_ctx_does_not_crash():
    """ctx 里什么也不给时，只能跑 PII 规则，不能崩。"""
    fs = detect_leak("邮箱 someone@fict.example.invalid", None)
    assert any(f.type == "pii.email" for f in fs)
