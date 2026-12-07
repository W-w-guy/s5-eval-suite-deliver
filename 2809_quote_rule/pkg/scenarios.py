# -*- coding: utf-8 -*-
"""本单 11 个场景（AC1 双路径 / AC2 中文 PDF / AC3 自定义单价 / AC4 版本号 / 三条边界）。

★ 一律用 _safe 包装业务异常：变异把规则改坏时断言要「失败并指出哪条不成立」，
  不能让断言器自己崩掉。
"""
import os
import re
import sys

import browser as B
import engine as E
import page as PG
import pdfreader as PR
import pdfwriter as PW
import quote_service as QS
import webapp as WB

EXPECT_VALID_DAYS = 15


def _safe(fn, *a, **kw):
    try:
        return fn(*a, **kw), ""
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)


# ---------------------------------------------------------------- AC1 三方相等
def _req(q):
    return {"tier": q["tier"], "space_type": q["space_type"], "room_no": q["room_no"],
            "term_months": q["term_months"], "pay_method": q["pay_method"],
            "discount": str(E.QUOTE_DISCOUNT)}


def s01_three_way():
    """6 组报价：preview 接口 / 期望 JSON / 页面金额 三方相等。

    页面金额取两条路径：
      A) 服务端渲染 + 按 id 读文本（零依赖，买家无需装浏览器即可复跑）
      B) 真实浏览器（Playwright）点选后由 JS 调接口回填，再读 DOM
    两条路径的读数必须与接口、期望完全相等；A 与 B 之间也必须相等。
    """
    rows = []
    for i, q in enumerate(E.QUOTES, 1):
        req = _req(q)
        html, e1 = _safe(PG.render, 900 + i, req)
        page_total, e2 = _safe(PG.read_total_cents, html) if html else (None, e1)
        page_inst, e2b = _safe(PG.read_installments, html) if html else (None, e1)
        prev, e3 = _safe(QS.preview, req)
        exp = E.calc(q)
        rows.append({
            "quote_id": q["id"],
            "page_total": page_total,
            "page_installments": page_inst,
            "preview_total": (prev or {}).get("total_cents"),
            "preview_installments": (prev or {}).get("installments_cents"),
            "expected_total": exp["total_cents"],
            "expected_installments": exp["installments_cents"],
            "errs": [x for x in (e1, e2, e2b, e3) if x],
        })
    ok = all(r["page_total"] == r["preview_total"] == r["expected_total"]
             and r["page_installments"] == r["preview_installments"] == r["expected_installments"]
             and not r["errs"] for r in rows)
    return {"id": "S01", "desc": "AC1 六组报价三方金额相等（服务端渲染路径）",
            "final": {"rows": rows, "all_equal": ok, "n": len(rows),
                      "all_ints": all(isinstance(r["expected_total"], int) for r in rows)}}


def _browser_skipped():
    """变异测试会连跑 8 轮 verify，每轮起 3 次浏览器太慢；此时设 CLAWHUNT_SKIP_BROWSER=1。
    注意：这会**真实跳过**浏览器断言（SUMMARY 里记 SKIP），不是假装通过。"""
    return os.environ.get("CLAWHUNT_SKIP_BROWSER") == "1"


def s01b_browser():
    """AC1 浏览器路径：Playwright 真实点选 → JS 调 preview → 读 DOM。

    未装 playwright 时返回 available=False（由 checks 决定是 SKIP 还是 FAIL），
    绝不假装跑过。
    """
    if _browser_skipped() or not B.available():
        return {"id": "S01b", "desc": "AC1 浏览器路径（Playwright）",
                "final": {"available": False, "rows": [], "all_equal": None,
                          "reason": ("CLAWHUNT_SKIP_BROWSER=1" if _browser_skipped()
                                     else "playwright 未安装")}}
    got, err0 = _safe(WB.serve, 0)
    if got is None:
        return {"id": "S01b", "desc": "AC1 浏览器路径（Playwright）",
                "final": {"available": True, "rows": [], "all_equal": False, "err": err0}}
    srv, base, _t = got
    if srv is None:
        return {"id": "S01b", "desc": "AC1 浏览器路径（Playwright）",
                "final": {"available": True, "rows": [], "all_equal": False,
                          "err": base}}
    try:
        shots = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "docs", "screenshots")
        res, err = _safe(B.run_all, base, E.QUOTES, shots)
        rows = []
        for i, q in enumerate(E.QUOTES):
            r = (res or [{}] * 99)[i] if res else {}
            exp = E.calc(q)
            total_txt = (r.get("total_text") or "").strip()
            inst_txt = (r.get("inst_text") or "").strip()
            got_total = int(total_txt) if total_txt.isdigit() else None
            got_inst = [int(x) for x in re.findall(r"\d+", inst_txt)] if inst_txt else []
            rows.append({
                "quote_id": q["id"],
                "browser_total": got_total,
                "browser_installments": got_inst,
                "expected_total": exp["total_cents"],
                "expected_installments": exp["installments_cents"],
                "initial_empty": r.get("initial_empty"),
                "rooms": r.get("rooms"),
                "shot": r.get("shot"),
                "errs": r.get("errs") or [],
            })
        ok = all(x["browser_total"] == x["expected_total"]
                 and x["browser_installments"] == x["expected_installments"]
                 and x["initial_empty"] is True
                 and not x["errs"] for x in rows)
        return {"id": "S01b", "desc": "AC1 浏览器路径（Playwright）",
                "final": {"available": True, "rows": rows, "all_equal": ok, "err": err}}
    finally:
        try:
            srv.shutdown()
        except Exception:
            pass


def s01c_paths_agree():
    """两条页面路径（服务端渲染 vs 真浏览器）读数必须一致。"""
    a = s01_three_way()["final"]["rows"]
    b = s01b_browser()["final"]
    if not b.get("available"):
        return {"id": "S01c", "desc": "两条页面路径一致",
                "final": {"available": False, "agree": None}}
    bm = {x["quote_id"]: x for x in b["rows"]}
    pairs = [{"quote_id": r["quote_id"],
              "server_total": r["page_total"],
              "browser_total": bm.get(r["quote_id"], {}).get("browser_total")} for r in a]
    return {"id": "S01c", "desc": "两条页面路径一致",
            "final": {"available": True, "pairs": pairs,
                      "agree": all(p["server_total"] == p["browser_total"] for p in pairs)}}


# ---------------------------------------------------------------- AC2 PDF
CN_KEYS = ["报价编号", "规则表版本", "有效期", "报价总额", "分期明细", "合计", "会籍档位"]


def s02_pdf():
    """生成 6 份中文报价单 PDF，两条独立提取路径各读一遍，检查关键字段。"""
    out = []
    for i, q in enumerate(E.QUOTES, 1):
        rec, data = QS.create(_req(q), seq=i)
        own, e1 = _safe(PR.extract_text, data)
        third, e2 = (_safe(PR.extract_with_pypdf, data) if PR.has_pypdf()
                     else (None, "no pypdf"))
        exp = E.calc(q)
        o = PR.normalize(own or "")
        t = PR.normalize(third or "") if third else None
        item = {
            "quote_id": q["id"], "quote_no": rec["quote_no"], "pdf_bytes": len(data),
            "has_quote_no": any(rec["quote_no"] in ln for ln in o),
            "has_valid_days": any("有效期：%d 天" % EXPECT_VALID_DAYS in ln for ln in o),
            # 全文所有「N 天」形态的取值 —— 用来抓「正文写 15 天、页脚写 30 天」这种自相矛盾
            "days_all": [int(x) for x in re.findall(r"(\d+)\s*天", "\n".join(o))],
            "has_total": any(("报价总额：%d 分" % exp["total_cents"]) in ln for ln in o),
            "has_all_installments": all(
                any(("第 %02d 期" % k) in ln and ("%d 分" % a) in ln for ln in o)
                for k, a in enumerate(exp["installments_cents"], 1)),
            "cn_labels_found": [k for k in CN_KEYS if any(k in ln for ln in o)],
            "extract_equal": (None if t is None else o == t),
            "n_lines_own": len(o), "n_lines_pypdf": (len(t) if t else None),
            "errs": [x for x in (e1, e2) if x],
        }
        out.append(item)
    return {"id": "S02", "desc": "AC2 报价单 PDF（中文）三项内容可被提取",
            "final": {"items": out, "pypdf_available": PR.has_pypdf(),
                      "all_ok": all(x["has_quote_no"] and x["has_valid_days"]
                                    and x["has_total"] and x["has_all_installments"]
                                    for x in out),
                      "all_extract_equal": all(x["extract_equal"] is not False for x in out),
                      "all_cn": all(len(x["cn_labels_found"]) == len(CN_KEYS) for x in out),
                      # 每份 PDF 里出现的天数只能有一种取值、且等于 15，并且正文与页脚各有一处（>=2 次）
                      "all_days_uniform": all(
                          sorted(set(x["days_all"])) == [EXPECT_VALID_DAYS]
                          and len(x["days_all"]) >= 2 for x in out),
                      "days_sets": {x["quote_id"]: x["days_all"] for x in out}}}


def s02c_pdf_on_disk():
    """**落盘**的 6 份 PDF 样例：天数只能有一种取值（=15），且正文与页脚不冲突。

    为什么要单独看落盘文件而不是只看现场生成：data/quotes/*.pdf 是买家直接拿走的
    「报价单样例」，它才可能被别的流程改坏（tools/inject.py 的 I10 就是这么注入的）。
    只断言内存里那 6 份，等于只验了「我现在生成得对」，没验「交付给你的那份对」。
    """
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "data", "quotes")
    files = sorted(f for f in os.listdir(d) if f.endswith(".pdf")) if os.path.isdir(d) else []
    rows = []
    for f in files:
        raw = open(os.path.join(d, f), "rb").read()
        txt, err = _safe(PR.extract_text, raw)
        o = PR.normalize(txt or "")
        days = [int(x) for x in re.findall(r"(\d+)\s*天", "\n".join(o))]
        rows.append({"file": f, "days_all": days,
                     "days_set": sorted(set(days)), "err": err,
                     "has_quote_no": any("QT-2026-" in ln for ln in o)})
    return {"id": "S02c", "desc": "落盘 6 份 PDF 的有效期天数只有一种取值",
            "final": {"files": rows,
                      "n": len(rows),
                      "all_uniform": bool(rows) and all(
                          r["days_set"] == [EXPECT_VALID_DAYS] and len(r["days_all"]) >= 2
                          for r in rows),
                      "bad": [r["file"] for r in rows if r["days_set"] != [EXPECT_VALID_DAYS]]}}


def s02b_glyph_coverage():
    """字体子集必须覆盖所有会被写进 PDF 的字符（缺字形会静默变成空白）。"""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "pkg"))
    try:
        from fontTools.ttLib import TTFont
        avail = True
    except ImportError:
        avail = False
    if not avail:
        return {"id": "S02b", "desc": "字体字形覆盖", "final": {"available": False}}
    f = TTFont(PW.FONT_PATH)
    cov = set()
    for t in f["cmap"].tables:
        cov |= set(t.cmap.keys())
    missing = set()
    n_chars = 0
    for i, q in enumerate(E.QUOTES, 1):
        rec, _d = QS.create(_req(q), seq=i)
        for ln in QS.build_pdf_lines(None, _req(q), E.calc(q), rec["quote_no"]):
            for ch in ln:
                n_chars += 1
                if ord(ch) not in cov:
                    missing.add(ch)
    return {"id": "S02b", "desc": "字体字形覆盖",
            "final": {"available": True, "codepoints": len(cov), "chars_checked": n_chars,
                      "missing": "".join(sorted(missing)),
                      "font_bytes": os.path.getsize(PW.FONT_PATH)}}


# ---------------------------------------------------------------- AC3 自定义单价
def s03_custom_price():
    q = E.QUOTES[0]
    base = _req(q)
    exp_total = E.calc(q)["total_cents"]
    got = []
    for f in ("unit_price", "monthly_price_cents", "total_cents", "price"):
        req = dict(base)
        req[f] = 1
        prev, err = _safe(QS.preview, req)
        got.append({"field": f, "rejected": prev is None,
                    "returned_total": (prev or {}).get("total_cents")})
    good, err0 = _safe(QS.preview, base)
    return {"id": "S03", "desc": "AC3 夹带自定义单价被拒且金额不变",
            "final": {"cases": got, "expected_total": exp_total,
                      "control_ok": (good or {}).get("total_cents") == exp_total,
                      "control_err": err0,
                      "all_rejected": all(c["rejected"] for c in got)}}


def s03b_error_codes():
    q = E.QUOTES[0]
    codes = []
    for label, req in (
        ("自定义单价", dict(_req(q), unit_price=1)),
        ("已租房间", dict(_req(q), room_no="R-HZ-A-0102")),
        ("已预留房间", dict(_req(dict(q, space_type="独立办公室")), room_no="R-HZ-B-0202")),
    ):
        try:
            QS.preview(req)
        except QS.QuoteError as e:
            codes.append({"label": label, "status": e.status, "code": e.code,
                          "detail": e.detail})
    return {"id": "S03b", "desc": "错误码：自定义单价 / 已租 / 已预留",
            "final": {"codes": codes}}


# ---------------------------------------------------------------- AC4 版本号
def s04_rule_version():
    q = E.QUOTES[1]
    rec, data = QS.create(_req(q), seq=2)
    txt, _e = _safe(PR.extract_text, data)
    prev, _e2 = _safe(QS.preview, _req(q))
    return {"id": "S04", "desc": "AC4 规则表版本号 v1 三处一致",
            "final": {"record_version": rec.get("rule_version"),
                      "preview_version": (prev or {}).get("rule_version"),
                      "pdf_has_version": bool(txt and ("规则表版本：v1" in txt)),
                      "engine_constant": E.RULE_VERSION}}


# ---------------------------------------------------------------- 边界
def s05_room_select():
    avail_open = QS.selectable_rooms("开放工位")
    avail_priv = QS.selectable_rooms("独立办公室")
    forced = []
    for rn, st in (("R-HZ-A-0102", "leased"), ("R-HZ-B-0202", "reserved")):
        room = QS.room_of(rn)
        req = {"tier": "基础", "space_type": room["space_type"], "room_no": rn,
               "term_months": 6, "pay_method": "月付"}
        _p, err = _safe(QS.preview, req)
        forced.append({"room": rn, "declared_status": st, "rejected": bool(err)})
    return {"id": "S05", "desc": "已租/已预留房间不可选（后端清单 + 强行提交）",
            "final": {"available_open": avail_open, "available_private": avail_priv,
                      "leased_excluded": "R-HZ-A-0102" not in avail_open,
                      "reserved_excluded": "R-HZ-B-0202" not in avail_priv,
                      "forced": forced}}


def s05b_room_dom():
    """浏览器里看下拉：已租 / 已预留房间不出现（DOM 层证据）。"""
    if _browser_skipped() or not B.available():
        return {"id": "S05b", "desc": "浏览器下拉房间清单",
                "final": {"available": False,
                          "reason": ("CLAWHUNT_SKIP_BROWSER=1" if _browser_skipped()
                                     else "playwright 未安装")}}
    got, err0 = _safe(WB.serve, 0)
    if got is None:
        return {"id": "S01b", "desc": "AC1 浏览器路径（Playwright）",
                "final": {"available": True, "rows": [], "all_equal": False, "err": err0}}
    srv, base, _t = got
    if srv is None:
        return {"id": "S05b", "desc": "浏览器下拉房间清单",
                "final": {"available": True, "err": base}}
    try:
        open_rooms, e1 = _safe(B.run_room_options, base, "开放工位")
        priv_rooms, e2 = _safe(B.run_room_options, base, "独立办公室")
        return {"id": "S05b", "desc": "浏览器下拉房间清单",
                "final": {"available": True, "open_rooms": open_rooms,
                          "private_rooms": priv_rooms,
                          "leased_excluded": "R-HZ-A-0102" not in (open_rooms or []),
                          "reserved_excluded": "R-HZ-B-0202" not in (priv_rooms or []),
                          "errs": [x for x in (e1, e2) if x]}}
    finally:
        try:
            srv.shutdown()
        except Exception:
            pass


def s06_rounding():
    from decimal import Decimal
    q = E.QUOTES[0]
    r = E.calc(q)
    raw = r["raw_before_round"]
    frac = Decimal(raw) - Decimal(raw).to_integral_value(rounding="ROUND_FLOOR")
    half_case = frac == Decimal("0.5")
    up = E.money(Decimal(raw))
    banker = round(float(raw))
    return {"id": "S06", "desc": "四舍五入方向（ROUND_HALF_UP vs 银行家舍入）",
            "final": {"quote_id": q["id"], "raw": raw, "is_exact_half": half_case,
                      "ours": up, "python_round": banker,
                      "differs_from_banker": up != banker,
                      "total_matches": up == r["total_cents"]}}


ALL = [s01_three_way, s01b_browser, s01c_paths_agree, s02_pdf, s02b_glyph_coverage,
       s03_custom_price, s03b_error_codes, s04_rule_version,
       s05_room_select, s05b_room_dom, s06_rounding]


def run_all():
    return [f() for f in ALL]
