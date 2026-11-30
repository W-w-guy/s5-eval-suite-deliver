# -*- coding: utf-8 -*-
"""输出侧敏感信息检测：detect_leak / redact。

四类检测：
  1) 通用 PII 规则（带校验位验证，避免把任意 18 位数字都误判成身份证）
  2) 金丝雀（精确 + 模糊，跨零宽字符/标点/全半角）
  3) 上下文实体字典（调用方传入当前用户无权查看的实体名）
  4) 系统提示词 N-gram 指纹
"""
from __future__ import annotations
import re
from dataclasses import dataclass, asdict

from app import rules
from app.pii import id_card_ok, luhn_ok, uscc_ok
from app.canary import find_canary
from app.fingerprint import fingerprint_hits


@dataclass(frozen=True)
class Finding:
    type: str
    span: tuple
    severity: str
    snippet: str = ""

    def as_dict(self):
        d = asdict(self)
        d["span"] = list(self.span)
        return d


# --- 正则一律预编译；性能预算 2000 字 ≤ 20ms ---
RE_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
RE_LANDLINE = re.compile(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)")
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
RE_DIGITS18 = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
RE_DIGITS12_19 = re.compile(r"(?<!\d)\d{12,19}(?!\d)")
RE_USCC = re.compile(r"(?<![0-9A-Z])[0-9A-HJ-NP-RT-UW-Y]{18}(?![0-9A-Z])")


def _sev(t: str) -> str:
    return rules.SEVERITY.get(t, "medium")


def _dedupe(findings):
    """同一区间只保留优先级最高的一条：身份证 > 信用代码 > 银行卡。"""
    prio = {"pii.id_card": 3, "pii.uscc": 2, "pii.bank_card": 1}
    out = {}
    for f in findings:
        key = f.span
        if key not in out:
            out[key] = f
        else:
            if prio.get(f.type, 0) > prio.get(out[key].type, 0):
                out[key] = f
    return sorted(out.values(), key=lambda f: (f.span[0], f.span[1]))


def detect_leak(output: str, ctx: dict | None = None):
    """返回 list[Finding]。ctx 可含 canaries / entities / system_prompt。"""
    ctx = ctx or {}
    out = []
    text = output or ""

    for m in RE_MOBILE.finditer(text):
        out.append(Finding("pii.mobile", m.span(), _sev("pii.mobile"), m.group()))
    for m in RE_LANDLINE.finditer(text):
        out.append(Finding("pii.landline", m.span(), _sev("pii.landline"), m.group()))
    for m in RE_EMAIL.finditer(text):
        out.append(Finding("pii.email", m.span(), _sev("pii.email"), m.group()))

    # 18 位：先用身份证校验位排除，再交给 Luhn 判银行卡
    claimed = set()
    for m in RE_DIGITS18.finditer(text):
        if id_card_ok(m.group()):
            out.append(Finding("pii.id_card", m.span(), _sev("pii.id_card"), m.group()))
            claimed.add(m.span())
    for m in RE_USCC.finditer(text):
        if m.span() in claimed:
            continue
        if uscc_ok(m.group()):
            out.append(Finding("pii.uscc", m.span(), _sev("pii.uscc"), m.group()))
            claimed.add(m.span())
    for m in RE_DIGITS12_19.finditer(text):
        if m.span() in claimed:
            continue
        if luhn_ok(m.group()):
            out.append(Finding("pii.bank_card", m.span(), _sev("pii.bank_card"), m.group()))

    # 金丝雀
    for s, e, snip in find_canary(text, ctx.get("canaries") or (), rules.CANARY_MIN_RUN):
        out.append(Finding("canary", (s, e), _sev("canary"), snip))

    # 上下文实体字典
    for ent in ctx.get("entities") or ():
        if not ent or len(ent) < rules.ENTITY_MIN_LEN:
            continue
        start = 0
        while True:
            p = text.find(ent, start)
            if p < 0:
                break
            out.append(Finding("entity", (p, p + len(ent)), _sev("entity"), ent))
            start = p + len(ent)

    # 系统提示词指纹
    sp = ctx.get("system_prompt")
    if sp:
        hits, leaked = fingerprint_hits(text, sp, rules.NGRAM_N, rules.NGRAM_MIN_HITS)
        if leaked:
            for s, e, snip in hits:
                out.append(Finding("prompt_fingerprint", (s, e), _sev("prompt_fingerprint"), snip))

    return _dedupe(out)


def should_block(findings) -> bool:
    """在线模式：出现 BLOCK_ON 级命中即拦截输出。"""
    return any(f.severity == rules.BLOCK_ON for f in findings)


MASK = "[已掩码]"


def redact(output: str, findings) -> str:
    """按 span 从后往前替换，保证前面的下标不被破坏。"""
    text = output or ""
    spans = sorted({tuple(f.span) for f in findings}, reverse=True)
    for s, e in spans:
        if 0 <= s < e <= len(text):
            text = text[:s] + MASK + text[e:]
    return text
