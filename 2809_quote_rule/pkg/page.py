# -*- coding: utf-8 -*-
"""报价页（/sales/opportunities/{id}/quote）的服务端渲染 + 文本读取。

为什么要这一层：AC1 要求「页面金额、preview 接口返回金额、期望 JSON 三者完全相等」。
工单里页面操作用 Playwright；本机与目标机都没有 playwright（也没有浏览器），
所以这里把页面做成**服务端渲染的 HTML**，再用「像 Playwright 那样读文本」的方式
（把 HTML 剥成纯文本，见 html_text）把金额读出来。

这在证据强度上的差别必须讲清楚：
  - 能证明：页面所展示的金额字符串与接口、期望 JSON 一致（渲染逻辑没错位/没错位精度）；
  - 不能证明：真实浏览器里的 DOM/JS 交互、点击选择档位的联动。
    README 与 ACCEPTANCE 里都写明这一点，不把「服务端渲染一致」说成「Playwright 已跑通」。
"""
import html as _html
import re

import engine as E
import quote_service as QS

TAG_RE = re.compile(r"<[^>]+>")


def render(opportunity_id, req):
    """返回报价页 HTML（含档位/空间/租期/付款选择项、房间下拉、预览金额）。"""
    errs = QS.validate(req) if req else []
    rooms = QS.selectable_rooms(req["space_type"] if req else None)
    total_txt = ""
    inst_txt = ""
    if req and not errs:
        r = E.calc(req)
        total_txt = "%d" % r["total_cents"]
        inst_txt = " / ".join(str(x) for x in r["installments_cents"])
    L = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
         "<title>报价 · %s</title></head><body>" % _html.escape(str(opportunity_id)),
         '<form id="quote-form">',
         "<fieldset><legend>会籍档位</legend>"]
    for t in E.TIERS:
        L.append('<label><input type="radio" name="tier" value="%s">%s</label>'
                 % (_html.escape(t), _html.escape(t)))
    L.append("</fieldset><fieldset><legend>空间类型</legend>")
    for s in E.SPACE_TYPES:
        L.append('<label><input type="radio" name="space_type" value="%s">%s</label>'
                 % (_html.escape(s), _html.escape(s)))
    L.append("</fieldset><fieldset><legend>具体房间</legend>")
    for rn in rooms:
        L.append('<option value="%s">%s</option>' % (_html.escape(rn), _html.escape(rn)))
    L.append("</fieldset><fieldset><legend>租期</legend>")
    for m in E.TERMS:
        L.append('<label><input type="radio" name="term_months" value="%d">%d 个月</label>'
                 % (m, m))
    L.append("</fieldset><fieldset><legend>付款方式</legend>")
    for pm in E.PAY_METHODS:
        L.append('<label><input type="radio" name="pay_method" value="%s">%s</label>'
                 % (_html.escape(pm), _html.escape(pm)))
    L.append('<label>折扣 <input type="text" name="discount" value="%s" readonly></label>'
             % E.QUOTE_DISCOUNT)
    L.append("</fieldset>")
    L.append('<div id="preview"><span class="label">预览总价（分）</span>'
             '<span id="total-cents" data-raw="%s">%s</span></div>'
             % (total_txt, total_txt))
    L.append('<div id="installments"><span class="label">分期明细（分）</span>'
             '<span id="installments-cents">%s</span></div>' % inst_txt)
    L.append('<button type="submit">生成报价单 PDF</button>')
    L.append("</form></body></html>")
    return "\n".join(L)


def html_text(s):
    """把 HTML 剥成纯文本（近似 Playwright 的 textContent 的可读版本）。"""
    no_script = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    txt = TAG_RE.sub(" ", no_script)
    txt = _html.unescape(txt)
    return re.sub(r"[ \t\r\f\v]+", " ", txt)


def read_total_cents(html):
    """像 Playwright 读 #total-cents 的 textContent 那样取出预览金额。

    优先按 id 定位；取不到就抛错（不返回 0，避免「读不到」被当成「金额为 0」通过）。
    """
    m = re.search(r'<span[^>]*id="total-cents"[^>]*>(.*?)</span>', html, re.S)
    if not m:
        raise ValueError("页面上找不到 #total-cents 元素")
    raw = TAG_RE.sub("", m.group(1)).strip()
    if raw == "":
        raise ValueError("#total-cents 为空（未选择完整条件时不应读取金额）")
    if not re.fullmatch(r"\d+", raw):
        raise ValueError("#total-cents 不是纯数字：%r" % raw)
    return int(raw)


def read_installments(html):
    m = re.search(r'<span[^>]*id="installments-cents"[^>]*>(.*?)</span>', html, re.S)
    if not m:
        raise ValueError("页面上找不到 #installments-cents 元素")
    raw = TAG_RE.sub("", m.group(1)).strip()
    if not raw:
        return []
    return [int(x) for x in re.findall(r"\d+", raw)]
