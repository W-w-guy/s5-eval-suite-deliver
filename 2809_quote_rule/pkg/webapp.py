# -*- coding: utf-8 -*-
"""报价页与 preview 接口（零依赖 http.server），供真实浏览器（Playwright）驱动。

页面与接口的分工
----------------
后端是唯一的算价来源：JS **不做任何计算**，只把选择条件 POST /api/sales/quotes/preview，
再把返回的 total_cents 写进 #total-cents。这样「页面显示的钱」与「接口算的钱」
结构上不可能不一致——除非前端没触发或写错位置，而那正是 Playwright 要验的。

路由
----
  GET  /sales/opportunities/{id}/quote   报价页（含真实 JS）
  GET  /api/rooms?space_type=...         可选房间（只返回 available）
  POST /api/sales/quotes/preview         预览算价
  POST /api/sales/quotes                 生成报价记录 + PDF（返回 base64）
  GET  /api/v1/health                    健康检查
"""
import base64
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import engine as E
import quote_service as QS

RE_QUOTE_PAGE = re.compile(r"^/sales/opportunities/([^/]+)/quote$")

PAGE_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>报价 · {opp}</title>
<style>
 body{{font-family:system-ui,"Noto Sans SC",sans-serif;margin:24px;color:#222}}
 fieldset{{margin:12px 0;padding:8px 12px;border:1px solid #ccc;border-radius:6px}}
 label{{margin-right:14px;cursor:pointer}}
 #total-cents{{font-size:22px;font-weight:600;color:#0a5}}
 .row{{margin:10px 0}}
 #msg{{color:#c00}}
</style></head>
<body>
<h1>招商报价 · 机会 {opp}</h1>
<form id="quote-form">
  <fieldset><legend>会籍档位</legend>{tiers}</fieldset>
  <fieldset><legend>空间类型</legend>{spaces}</fieldset>
  <fieldset><legend>具体房间</legend><select id="room_no" name="room_no"><option value="">请选择</option></select></fieldset>
  <fieldset><legend>租期</legend>{terms}</fieldset>
  <fieldset><legend>付款方式</legend>{pays}</fieldset>
  <fieldset><legend>折扣</legend>
    <input id="discount" name="discount" value="{discount}" readonly> （按规则表固定）
  </fieldset>
</form>
<div class="row">预览总价（分）：<span id="total-cents"></span></div>
<div class="row">分期明细（分）：<span id="installments-cents"></span></div>
<div class="row" id="msg"></div>
<script>
const form = document.getElementById('quote-form');
const totalEl = document.getElementById('total-cents');
const instEl = document.getElementById('installments-cents');
const roomSel = document.getElementById('room_no');
const msgEl = document.getElementById('msg');

function current(){{
  const g = n => {{ const e = form.querySelector(`input[name="${{n}}"]:checked`); return e ? e.value : null; }};
  return {{ tier: g('tier'), space_type: g('space_type'), room_no: roomSel.value || null,
           term_months: g('term_months') ? Number(g('term_months')) : null,
           pay_method: g('pay_method'), discount: document.getElementById('discount').value }};
}}

async function loadRooms(){{
  const st = current().space_type;
  roomSel.innerHTML = '<option value="">请选择</option>';
  totalEl.textContent = ''; instEl.textContent = '';
  if (!st) return;
  const r = await fetch('/api/rooms?space_type=' + encodeURIComponent(st));
  const data = await r.json();
  for (const rn of data.rooms){{
    const o = document.createElement('option'); o.value = rn; o.textContent = rn;
    roomSel.appendChild(o);
  }}
}}

async function refresh(){{
  const q = current();
  msgEl.textContent = '';
  if (!q.tier || !q.space_type || !q.room_no || !q.term_months || !q.pay_method){{
    totalEl.textContent = ''; instEl.textContent = ''; return;
  }}
  const r = await fetch('/api/sales/quotes/preview', {{
    method:'POST', headers:{{'Content-Type':'application/json'}}, body: JSON.stringify(q)
  }});
  const data = await r.json();
  if (!r.ok){{ totalEl.textContent=''; instEl.textContent=''; msgEl.textContent = data.detail || '预览失败'; return; }}
  totalEl.textContent = String(data.total_cents);
  instEl.textContent = data.installments_cents.join(' / ');
  window.__lastPreview = data;
}}

form.addEventListener('change', async (ev) => {{
  if (ev.target.name === 'space_type'){{ await loadRooms(); }}
  await refresh();
}});
window.__ready = true;
</script>
</body></html>"""


def render_page(opp):
    def radios(name, values, label=None):
        return "".join(
            '<label><input type="radio" name="%s" value="%s">%s</label>'
            % (name, v, (label(v) if label else v)) for v in values)
    return PAGE_HTML.format(
        opp=opp,
        tiers=radios("tier", E.TIERS),
        spaces=radios("space_type", E.SPACE_TYPES),
        terms=radios("term_months", [str(m) for m in E.TERMS], lambda v: "%s 个月" % v),
        pays=radios("pay_method", E.PAY_METHODS),
        discount=E.QUOTE_DISCOUNT,
    )


def make_handler():
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False))

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            if not raw:
                return {}
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                raise QS.QuoteError(400, "BAD_JSON", "请求体不是合法 JSON：%s" % e)

        def do_GET(self):
            if self.path == "/api/v1/health":
                return self._json(200, {"ok": True})
            if self.path.startswith("/api/rooms"):
                st = None
                if "?" in self.path:
                    qs = self.path.split("?", 1)[1]
                    for kv in qs.split("&"):
                        if kv.startswith("space_type="):
                            st = kv.split("=", 1)[1]
                            from urllib.parse import unquote
                            st = unquote(st)
                return self._json(200, {"rooms": QS.selectable_rooms(st)})
            m = RE_QUOTE_PAGE.match(self.path)
            if m:
                return self._send(200, render_page(m.group(1)), "text/html; charset=utf-8")
            return self._json(404, {"detail": "no route %s" % self.path})

        def do_POST(self):
            try:
                b = self._body()
                if self.path == "/api/sales/quotes/preview":
                    return self._json(200, QS.preview(b))
                if self.path == "/api/sales/quotes":
                    rec, data = QS.create(b, seq=int(b.get("_seq") or 1))
                    rec["pdf_b64"] = base64.b64encode(data).decode("ascii")
                    return self._json(201, rec)
                return self._json(404, {"detail": "no route %s" % self.path})
            except QS.QuoteError as e:
                return self._json(e.status, {"detail": e.detail, "code": e.code})

    return H


def serve(port=0):
    """启动服务，返回 (server, base_url, thread)。port=0 由系统分配。"""
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler())
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1], t


if __name__ == "__main__":
    import sys
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8000
    _srv, base, _t = serve(port)
    print("listening on %s" % base, flush=True)
    threading.Event().wait()
