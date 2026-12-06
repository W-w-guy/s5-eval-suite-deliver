# -*- coding: utf-8 -*-
"""Playwright 真实浏览器驱动：在报价页上真的点选、真的等 JS 回填、真的读 DOM。

这一步补的是第一版的缺口。第一版只做了「服务端渲染 HTML → 正则读 id」，
那个值本来就是 Python 算好塞进去的，等于自己验自己：如果前端 JS 算错、
或者选择变了却没触发重算，那种测试一条都抓不到。

现在这里做的是：
  1. 打开页面（初始 #total-cents 为空）；
  2. 用真实点击选档位 / 空间类型 / 租期 / 付款方式，用真实 select 选房间；
  3. 等 #total-cents 被 JS 回填（wait_for_function）；
  4. 读它的 textContent，并与接口返回、期望 JSON 三方比对；
  5. 顺带断言下拉里不出现已租 / 已预留房间；
  6. 断言未选完条件时 #total-cents 保持为空（不会显示上一个条件的旧值）。

截图存到 report/screenshots/，作为「真的渲染过」的物证。
"""
import os

QUOTE_URL = "/sales/opportunities/%s/quote"


def _lib():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError as e:
        raise RuntimeError("未安装 playwright：%s" % e)


def available():
    try:
        _lib()
        return True
    except RuntimeError:
        return False


def run_one(page, base_url, opp_id, req):
    """在已打开的浏览器里跑一组报价，返回页面侧读到的值。"""
    page.goto(base_url + QUOTE_URL % opp_id, wait_until="load")
    page.wait_for_function("() => window.__ready === true")
    # 初始应为空（未选条件）
    initial = page.text_content("#total-cents") or ""
    page.check('input[name="tier"][value="%s"]' % req["tier"])
    page.check('input[name="space_type"][value="%s"]' % req["space_type"])
    page.wait_for_function("() => document.querySelectorAll('#room_no option').length > 1")
    rooms = page.eval_on_selector_all(
        "#room_no option", "els => els.map(e => e.value).filter(v => v)")
    page.select_option("#room_no", req["room_no"])
    page.check('input[name="term_months"][value="%d"]' % req["term_months"])
    page.check('input[name="pay_method"][value="%s"]' % req["pay_method"])
    page.wait_for_function(
        "() => { const t = document.getElementById('total-cents'); return t && t.textContent.trim() !== ''; }",
        timeout=5000)
    total_txt = (page.text_content("#total-cents") or "").strip()
    inst_txt = (page.text_content("#installments-cents") or "").strip()
    last = page.evaluate("() => window.__lastPreview")
    return {"initial_empty": initial.strip() == "", "rooms": rooms,
            "total_text": total_txt, "inst_text": inst_txt, "last_preview": last}


def run_all(base_url, quotes, shots_dir=None):
    """对多组报价各跑一遍，返回结果列表（失败不抛，记 errs）。"""
    out = []
    sync_playwright = _lib()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 900, "height": 900})
        try:
            for i, q in enumerate(quotes, 1):
                page = ctx.new_page()
                req = {"tier": q["tier"], "space_type": q["space_type"],
                       "room_no": q["room_no"], "term_months": q["term_months"],
                       "pay_method": q["pay_method"]}
                rec = {"quote_id": q["id"], "req": req, "errs": []}
                try:
                    got = run_one(page, base_url, 900 + i, req)
                    rec.update(got)
                    if shots_dir:
                        os.makedirs(shots_dir, exist_ok=True)
                        rec["shot"] = os.path.join(
                            shots_dir, "quote_%s.png" % q["id"].lower())
                        page.screenshot(path=rec["shot"], full_page=True)
                except Exception as e:
                    rec["errs"].append("%s: %s" % (type(e).__name__, e))
                finally:
                    page.close()
                out.append(rec)
        finally:
            browser.close()
    return out


def run_room_options(base_url, space_type, opp_id=901):
    """只读下拉选项：验已租 / 已预留房间不出现在页面上。"""
    sync_playwright = _lib()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(base_url + QUOTE_URL % opp_id, wait_until="load")
            page.wait_for_function("() => window.__ready === true")
            page.check('input[name="space_type"][value="%s"]' % space_type)
            page.wait_for_function("() => document.querySelectorAll('#room_no option').length > 1")
            return page.eval_on_selector_all(
                "#room_no option", "els => els.map(e => e.value).filter(v => v)")
        finally:
            browser.close()
