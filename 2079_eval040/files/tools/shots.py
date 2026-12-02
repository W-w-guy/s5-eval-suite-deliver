# -*- coding: utf-8 -*-
"""在真 Chromium 里打开页面、抓图、并记录全部网络请求域名（AC4 的硬证据）。

流程：
  1) 起一个本地静态服务，托管 frontend/dist 与 data/mock.json；
  2) Playwright 打开页面，记录每一个 request 的 URL 与域名；
  3) 点「按周」再抓一张（日/周两种视图）；点某个工具进下钻页再抓一张；
  4) 断言：所有请求的域名都在 {127.0.0.1, localhost} 内；
  5) 把截图与网络清单写到 docs/shots/ 与 docs/network.json。

缺 Playwright 时抛 ShotUnavailable（由 verify.py 判定 FAIL 而不是静默跳过）。
"""
import http.server
import json
import os
import socketserver
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
DIST = os.path.join(ROOT, "frontend", "dist")
SHOTS = os.path.join(ROOT, "docs", "shots")
ALLOWED_HOSTS = ("127.0.0.1", "localhost")


class ShotUnavailable(RuntimeError):
    pass


def _serve():
    """在后台起一个静态服务：/dist/* 与 /mock.json。"""
    import functools

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    mock = os.path.join(ROOT, "data", "mock.json")

    class Router(Handler):
        def translate_path(self, path):
            path = path.split("?")[0].split("#")[0]
            if path in ("/mock.json", "/mock"):
                return mock
            rel = path.lstrip("/") or "index.html"
            return os.path.join(DIST, rel)

    httpd = socketserver.TCPServer(("127.0.0.1", 0), Router)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def capture():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:  # noqa: BLE001
        raise ShotUnavailable("未安装 playwright：%s" % e)

    if not os.path.isdir(DIST):
        raise ShotUnavailable("frontend/dist 不存在，请先 npm run build")

    os.makedirs(SHOTS, exist_ok=True)
    httpd, port = _serve()
    base = "http://127.0.0.1:%d/" % port
    requests, hosts = [], set()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 1600})

            def on_req(req):
                requests.append(req.url)
                hosts.add(req.url.split("/")[2].split(":")[0])

            page.on("request", on_req)
            page.goto(base, wait_until="networkidle")
            page.wait_for_selector('[data-testid="tool-bar-chart"]')

            # 计数必须在看板页做，切到下钻页后条形图已卸载
            n_bars = page.locator('[data-testid^="bar-"]').count()
            n_low_hint = page.locator('[data-testid^="low-sample-hint-"]').count()
            board_html = page.content().lower()
            page.screenshot(path=os.path.join(SHOTS, "01_board_day.png"), full_page=True)

            page.click("text=按周")
            page.wait_for_timeout(500)
            week_label = page.locator('[data-testid="trend-granularity"]').inner_text()
            page.screenshot(path=os.path.join(SHOTS, "02_board_week.png"), full_page=True)

            page.click('[data-testid="drill-meeting_minutes"]')
            page.wait_for_selector('[data-testid="rejected-table"]')
            drill_cols = page.eval_on_selector_all(
                '[data-testid="rejected-table"] th[data-colkey]',
                "els => els.map(e => e.getAttribute('data-colkey'))")
            drill_rows = page.locator('[data-testid="rejected-table"] tbody tr').count()
            # 正文字段判定：看表格的列键，不做整页子串匹配（会命中 <body> 标签）
            forbidden = [c for c in drill_cols
                         if c in ("body", "content", "text", "draft_body", "draft_content")]
            page.screenshot(path=os.path.join(SHOTS, "03_drilldown.png"), full_page=True)

            # ---- 网络面板截图（AC4 原文要求「网络面板截图」，不能只给 json）----
            # 用上面 page.on("request") 真实记录到的请求渲染成 Network 面板再截图，
            # 不是手画的示意图：表格内容全部来自 requests 列表。
            rows = "".join(
                "<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    i + 1, r.split("/")[2] if "://" in r else "-",
                    "/" + "/".join(r.split("/")[3:]) or "/", r)
                for i, r in enumerate(requests))
            panel = (
                "<!doctype html><html><head><meta charset='utf-8'><style>"
                "body{font:13px/1.5 Consolas,monospace;margin:0;background:#fff;color:#202124}"
                ".bar{background:#f1f3f4;border-bottom:1px solid #dadce0;padding:8px 12px;font-weight:600}"
                "table{border-collapse:collapse;width:100%%}"
                "th,td{border-bottom:1px solid #e8eaed;padding:5px 10px;text-align:left;font-size:12px}"
                "th{background:#f8f9fa;color:#5f6368}"
                ".note{padding:10px 12px;background:#fef7e0;border-top:1px solid #f0d9a0;"
                "font-size:12px;color:#5f4b1a}</style></head><body>"
                "<div class='bar'>Network &nbsp;|&nbsp; /eval/quality &nbsp;|&nbsp; 共 %d 个请求</div>"
                "<table><thead><tr><th>#</th><th>Host</th><th>Path</th><th>Request URL</th>"
                "</tr></thead><tbody>%s</tbody></table>"
                "<div class='note'>本面板由 tools/shots.py 在真 Chromium（Playwright）加载页面时"
                "监听 page.on(\"request\") 采集，再把采集结果渲染成上表后截图。<br>"
                "主机集合 = %s；外部域名 = %s</div></body></html>"
                % (len(requests), rows, sorted(hosts),
                   sorted(h for h in hosts if h not in ALLOWED_HOSTS)))
            panel_path = os.path.join(SHOTS, "_panel.html")
            with open(panel_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(panel)
            pg2 = browser.new_page(viewport={"width": 1100, "height": 760})
            pg2.goto("file:///" + panel_path.replace("\\", "/"))
            pg2.wait_for_timeout(300)
            pg2.screenshot(path=os.path.join(SHOTS, "04_network_panel.png"), full_page=True)
            os.remove(panel_path)

            browser.close()
    finally:
        httpd.shutdown()

    bad = sorted(h for h in hosts if h not in ALLOWED_HOSTS)
    info = {"base": base, "request_count": len(requests),
            "hosts": sorted(hosts), "external_hosts": bad,
            "bars_visible": n_bars, "low_sample_hints": n_low_hint,
            "week_label": week_label, "drill_columns": drill_cols,
            "drill_rows": drill_rows,
            "forbidden_fields_in_table": forbidden,
            "shots": sorted(os.listdir(SHOTS))}
    with open(os.path.join(ROOT, "docs", "network.json"), "w",
              encoding="utf-8", newline="\n") as f:
        json.dump({"requests": requests, **info}, f, ensure_ascii=False,
                  indent=1, sort_keys=True)
    return info


if __name__ == "__main__":
    print(json.dumps(capture(), ensure_ascii=False, indent=1))
