# -*- coding: utf-8 -*-
"""本单 42 条 AC 断言。期望金额全部硬编码，不与被测对象互推。

浏览器相关断言的处理：装了 playwright 就真跑（本包交付时两侧都装了，日志可见 PASS）；
没装则记 SKIP（若 tools/verify.py 带 --require-browser，则改为 FAIL），
不把「没跑」混进 PASS。
"""
import json
import os
import re

import browser as B
import engine as E
import page as PG
import pdfreader as PR
import pdfwriter as PW
import quote_service as QS
import scenarios as SC
from kitlib.checks import check, skip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")

# ---------------- 硬编码期望（独立手算，不从 calc 反推） ----------------
EXPECT_TOTALS = {"Q1": 1301225, "Q2": 10457193, "Q3": 4115454,
                 "Q4": 4678755, "Q5": 2122903, "Q6": 1728571}
EXPECT_INSTALLMENTS = {
    "Q1": [108435] * 11 + [108440],
    "Q2": [1307149] * 7 + [1307150],
    "Q3": [4115454],
    "Q4": [2339377, 2339378],
    "Q5": [1061451, 1061452],
    "Q6": [1728571],
}
EXPECT_COUNTS = {"Q1": 12, "Q2": 8, "Q3": 1, "Q4": 2, "Q5": 2, "Q6": 1}
EXPECT_RULE_VERSION = "v1"
EXPECT_VALID_DAYS = 15
EXPECT_ROOMS_OPEN = ["R-HZ-A-0101", "R-SZ-C-0301"]
EXPECT_ROOMS_PRIVATE = ["R-HZ-B-0201", "R-SZ-D-0401"]
EXPECT_LEASED = "R-HZ-A-0102"
EXPECT_RESERVED = "R-HZ-B-0202"
EXPECT_N_QUOTES = 6
EXPECT_PDF_MIN_BYTES = 8000          # 内嵌中文子集后体积上升，下限按实测留余量
EXPECT_CN_LABELS = ["报价编号", "规则表版本", "有效期", "报价总额", "分期明细",
                    "合计", "会籍档位"]


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def _browser_gate(name, detail_ok, detail_bad, cond):
    """浏览器断言统一入口：可用则 check，不可用则 skip（或按 --require-browser 判失败）。"""
    if B.available() and os.environ.get("CLAWHUNT_SKIP_BROWSER") != "1":
        return check(name, cond, detail_ok)
    if os.environ.get("CLAWHUNT_REQUIRE_BROWSER") == "1":
        return check(name, False, "playwright 未安装（本单要求必须真跑）%s" % detail_bad)
    why = ("CLAWHUNT_SKIP_BROWSER=1 主动跳过" if os.environ.get("CLAWHUNT_SKIP_BROWSER") == "1"
           else "playwright 未安装")
    return skip(name, "%s，跳过（%s）；带 --require-browser 可强制失败" % (why, detail_bad))


def main():
    # ================= AC1：6 组报价三方金额逐分相等 =================
    check("V01 报价组数为 6", len(E.QUOTES) == EXPECT_N_QUOTES, "实测 %d" % len(E.QUOTES))

    s01 = SC.s01_three_way()
    f1 = s01["final"]
    check("V02 AC1 6 组期望总额逐组等于硬编码值（先钉死期望表本身）",
          {r["quote_id"]: r["expected_total"] for r in f1["rows"]} == EXPECT_TOTALS,
          "%s" % {r["quote_id"]: r["expected_total"] for r in f1["rows"]})

    check("V03 AC1 页面金额（服务端渲染路径）等于期望 JSON",
          all(r["page_total"] == EXPECT_TOTALS[r["quote_id"]] for r in f1["rows"]),
          "%s" % {r["quote_id"]: r["page_total"] for r in f1["rows"]})

    check("V04 AC1 preview 接口金额等于期望 JSON",
          all(r["preview_total"] == EXPECT_TOTALS[r["quote_id"]] for r in f1["rows"]),
          "%s" % {r["quote_id"]: r["preview_total"] for r in f1["rows"]})

    check("V05 AC1 页面金额 == preview 金额 == 期望 JSON（三方逐组相等）",
          f1["all_equal"] is True,
          "不一致组：%s" % ([r["quote_id"] for r in f1["rows"]
                        if not (r["page_total"] == r["preview_total"] == r["expected_total"])]
                       or "无"))

    check("V06 AC1 分期明细也三方相等（不只是总额相等）",
          all(r["page_installments"] == r["preview_installments"] == r["expected_installments"]
              for r in f1["rows"]),
          "Q1=%s" % (f1["rows"][0]["page_installments"],))

    check("V07 AC1 分期明细逐组等于硬编码期望表",
          {r["quote_id"]: r["expected_installments"] for r in f1["rows"]} == EXPECT_INSTALLMENTS,
          "%s" % {r["quote_id"]: r["expected_installments"] for r in f1["rows"]})

    check("V08 AC1 分期期数逐组等于硬编码期望（12/8/1/2/2/1）",
          {r["quote_id"]: len(r["expected_installments"]) for r in f1["rows"]} == EXPECT_COUNTS,
          "%s" % {r["quote_id"]: len(r["expected_installments"]) for r in f1["rows"]})

    from decimal import Decimal
    raws = {q["id"]: Decimal(E.calc(q)["raw_before_round"]) for q in E.QUOTES}
    fractional = [k for k, v in raws.items() if v != v.to_integral_value()]
    check("V09 AC1 6 组原始值都含小数（取整规则真的被执行）",
          len(fractional) == EXPECT_N_QUOTES,
          "含小数的 %d/6 组：%s" % (len(fractional), fractional))

    check("V10 服务端渲染路径三处读取都没抛异常（相等不是因为都取不到值）",
          all(not r["errs"] for r in f1["rows"]) and f1["all_ints"] is True,
          "异常 %s" % ([r["errs"] for r in f1["rows"] if r["errs"]] or "无"))

    # ================= AC1 浏览器路径（Playwright） =================
    s1b = SC.s01b_browser()
    fb = s1b["final"]
    bm = {x["quote_id"]: x for x in (fb.get("rows") or [])}

    _browser_gate(
        "V11 AC1 浏览器路径：6 组在真实 Chromium 里点选后 DOM 金额等于期望值",
        "%s" % {k: v.get("browser_total") for k, v in bm.items()},
        "浏览器路径未验证", fb.get("all_equal") is True)

    if B.available() and os.environ.get("CLAWHUNT_SKIP_BROWSER") != "1":
        check("V12 AC1 浏览器路径：每组进入页面时金额为空（不会显示上一组残留旧值）",
              all(x.get("initial_empty") is True for x in fb["rows"]),
              "%s" % {x["quote_id"]: x.get("initial_empty") for x in fb["rows"]})

        check("V13 AC1 浏览器路径：DOM 分期明细也等于期望（不只是总额）",
              all(x.get("browser_installments") == EXPECT_INSTALLMENTS[x["quote_id"]]
                  for x in fb["rows"]),
              "Q2=%s" % (bm.get("Q2", {}).get("browser_installments"),))

        check("V14 AC1 浏览器路径：6 组都没有抛异常（点选/等待/读 DOM 全流程跑通）",
              all(not x.get("errs") for x in fb["rows"]),
              "异常 %s" % ([x["errs"] for x in fb["rows"] if x.get("errs")] or "无"))

        check("V15 AC1 真实浏览器截图已落盘（docs/screenshots/，6 张）",
              all(x.get("shot") and os.path.isfile(x["shot"]) for x in fb["rows"]),
              "截图 %d 张，最小 %d 字节"
              % (sum(1 for x in fb["rows"] if x.get("shot") and os.path.isfile(x["shot"])),
                 min([os.path.getsize(x["shot"]) for x in fb["rows"]
                      if x.get("shot") and os.path.isfile(x["shot"])] or [0])))

        s1c = SC.s01c_paths_agree()["final"]
        check("V16 AC1 两条页面路径（服务端渲染 vs 真实浏览器）读数完全一致",
              s1c.get("agree") is True and all(p["server_total"] == p["browser_total"]
                                               for p in s1c["pairs"]),
              "%s" % {p["quote_id"]: (p["server_total"], p["browser_total"])
                      for p in s1c["pairs"]})

    # ================= AC2：中文 PDF 文本提取 =================
    s02 = SC.s02_pdf()
    f2 = s02["final"]
    check("V17 AC2 6 份报价单 PDF 都生成成功且体积 > %d 字节" % EXPECT_PDF_MIN_BYTES,
          len(f2["items"]) == EXPECT_N_QUOTES
          and all(x["pdf_bytes"] > EXPECT_PDF_MIN_BYTES for x in f2["items"]),
          "体积 %s" % [x["pdf_bytes"] for x in f2["items"]])

    check("V18 AC2 每份 PDF 都能提取到报价编号（QT-2026-NNNN）",
          all(x["has_quote_no"] for x in f2["items"]),
          "编号 %s" % [x["quote_no"] for x in f2["items"]])

    check("V19 AC2 每份 PDF 都能提取到有效期「有效期：15 天」（中文字面量，不随常量漂移）",
          all(x["has_valid_days"] for x in f2["items"]),
          "%d/6 份含「有效期：15 天」" % sum(x["has_valid_days"] for x in f2["items"]))

    check("V19b AC2 6 份 PDF 里出现的有效期天数只有一种取值（=15 天），正文与页脚不冲突",
          f2["all_days_uniform"] is True,
          "每份抓到的全部天数：%s" % f2["days_sets"])

    check("V20 AC2 每份 PDF 都能提取到「报价总额：N 分」，且 N 等于 AC1 期望值",
          all(x["has_total"] for x in f2["items"]),
          "全部命中：%s" % all(x["has_total"] for x in f2["items"]))

    check("V21 AC2 每份 PDF 都能提取到完整分期明细（逐期「第 NN 期 … 分」）",
          all(x["has_all_installments"] for x in f2["items"]),
          "全部含逐期金额：%s" % all(x["has_all_installments"] for x in f2["items"]))

    check("V22 AC2 6 份 PDF 都提取到全部 7 个中文标签（不是只命中一两个）",
          f2["all_cn"] is True,
          "%s" % {x["quote_id"]: len(x["cn_labels_found"]) for x in f2["items"]})

    if f2["pypdf_available"]:
        check("V23 AC2 交叉验证：自写提取器与 pypdf 提取的非空行完全相同",
              f2["all_extract_equal"] is True,
              "不一致份数 %s" % ([x["quote_id"] for x in f2["items"]
                              if x["extract_equal"] is False] or "0"))
    else:
        skip("V23 AC2 交叉验证（pypdf）", "pypdf 未安装")

    s2b = SC.s02b_glyph_coverage()["final"]
    if s2b.get("available"):
        check("V24 内嵌字体覆盖全部会被写进 PDF 的字符（缺字形会静默变空白）",
              s2b["missing"] == "",
              "字体码位 %d / 检查 %d 字符 / 缺失 %r / 字体 %d 字节"
              % (s2b["codepoints"], s2b["chars_checked"], s2b["missing"], s2b["font_bytes"]))
    else:
        skip("V24 字体字形覆盖", "fontTools 未安装")

    # ================= AC3：夹带自定义单价 =================
    s03b = SC.s03b_error_codes()
    codes = s03b["final"]["codes"] or [
        {"label": "(无)", "status": None, "code": "(无错误被抛出)", "detail": ""}]
    custom = [c for c in codes if c["label"] == "自定义单价"] or codes[:1]
    check("V25 AC3 夹带 unit_price 返回 422 且原因码为 CUSTOM_PRICE_NOT_ALLOWED",
          custom[0]["status"] == 422 and custom[0]["code"] == "CUSTOM_PRICE_NOT_ALLOWED",
          "%s %s" % (custom[0]["status"], custom[0]["code"]))

    s03 = SC.s03_custom_price()
    f3 = s03["final"]
    check("V26 AC3 四种自定义单价字段全部被拒",
          f3["all_rejected"] is True
          and [c["field"] for c in f3["cases"]]
          == ["unit_price", "monthly_price_cents", "total_cents", "price"],
          "被拒 %s" % [c["field"] for c in f3["cases"] if c["rejected"]])

    check("V27 AC3 被拒的请求不返回任何金额（不静默忽略、不返回被篡改后的价）",
          all(c["returned_total"] is None for c in f3["cases"]),
          "返回金额 %s" % [c["returned_total"] for c in f3["cases"]])

    check("V28 AC3 反证：去掉自定义单价字段后成功，且金额等于期望值（不是恒被拒）",
          f3["control_ok"] is True and f3["expected_total"] == EXPECT_TOTALS["Q1"],
          "对照总额 %s / 期望 %s" % (f3["expected_total"], EXPECT_TOTALS["Q1"]))

    check("V29 AC3 错误消息里说明「价格只能来自规则表 v1」（可据此排障）",
          "规则表" in custom[0]["detail"] and EXPECT_RULE_VERSION in custom[0]["detail"],
          "%s" % custom[0]["detail"])

    # ================= AC4：规则表版本号 =================
    s04 = SC.s04_rule_version()
    f4 = s04["final"]
    check("V30 AC4 报价记录里的 rule_version 为 v1",
          f4["record_version"] == EXPECT_RULE_VERSION, "记录值 %s" % f4["record_version"])

    check("V31 AC4 preview 返回与 PDF 文本里也都是 v1，三处一致",
          f4["preview_version"] == f4["record_version"] == EXPECT_RULE_VERSION
          and f4["pdf_has_version"] is True,
          "记录 %s / 接口 %s / PDF %s"
          % (f4["record_version"], f4["preview_version"], f4["pdf_has_version"]))

    check("V32 AC4 6 份报价记录的 rule_version 全部为 v1",
          all(QS.create({"tier": q["tier"], "space_type": q["space_type"],
                         "room_no": q["room_no"], "term_months": q["term_months"],
                         "pay_method": q["pay_method"]}, seq=i)[0]["rule_version"]
              == EXPECT_RULE_VERSION for i, q in enumerate(E.QUOTES, 1)),
          "6 份逐份核对")

    # ================= 边界 =================
    s05 = SC.s05_room_select()
    f5 = s05["final"]
    check("V33 已租房间 %s 不在可选清单，强行提交返回 422" % EXPECT_LEASED,
          f5["leased_excluded"] is True and f5["forced"][0]["rejected"] is True,
          "可选开放工位 %s" % (f5["available_open"],))

    check("V34 已预留房间 %s 同样不可选（预留与已租一视同仁）" % EXPECT_RESERVED,
          f5["reserved_excluded"] is True and f5["forced"][1]["rejected"] is True,
          "可选独办 %s" % (f5["available_private"],))

    check("V35 后端可选房间清单与硬编码期望一致",
          f5["available_open"] == EXPECT_ROOMS_OPEN
          and f5["available_private"] == EXPECT_ROOMS_PRIVATE,
          "工位 %s / 独办 %s" % (f5["available_open"], f5["available_private"]))

    s5b = SC.s05b_room_dom()["final"]
    _browser_gate(
        "V36 浏览器下拉里不出现已租 / 已预留房间（DOM 层证据）",
        "开放工位 %s / 独办 %s" % (s5b.get("open_rooms"), s5b.get("private_rooms")),
        "DOM 未验证",
        s5b.get("leased_excluded") is True and s5b.get("reserved_excluded") is True)

    s06 = SC.s06_rounding()
    f6 = s06["final"]
    check("V37 四舍五入方向：Q1 原始值恰为 .5，向上进位得 %d（与 round() 的 %d 不同）"
          % (EXPECT_TOTALS["Q1"], EXPECT_TOTALS["Q1"] - 1),
          f6["is_exact_half"] is True and f6["ours"] == EXPECT_TOTALS["Q1"]
          and f6["differs_from_banker"] is True,
          "raw=%s 我们=%s round()=%s" % (f6["raw"], f6["ours"], f6["python_round"]))

    check("V38 尾差落在最后一期：Q2 前 7 期相同、第 8 期多 1 分",
          EXPECT_INSTALLMENTS["Q2"][:7] == [1307149] * 7
          and EXPECT_INSTALLMENTS["Q2"][7] == 1307150
          and sum(EXPECT_INSTALLMENTS["Q2"]) == EXPECT_TOTALS["Q2"],
          "Q2 分期 %s" % (EXPECT_INSTALLMENTS["Q2"],))

    check("V39 各期之和严格等于总额（6 组逐组核对，1 分不差）",
          all(sum(E.calc(q)["installments_cents"]) == E.calc(q)["total_cents"]
              and E.calc(q)["installments_sum_cents"] == EXPECT_TOTALS[q["id"]]
              for q in E.QUOTES),
          "6 组逐组核对")

    exp_js = sorted(f for f in os.listdir(os.path.join(ROOT, "data", "expected"))
                    if f.endswith(".json"))
    check("V40 6 份期望金额 JSON 落盘，逐份 total_cents 等于硬编码期望",
          len(exp_js) == EXPECT_N_QUOTES
          and all(_load("data/expected/%s" % f)["total_cents"] == EXPECT_TOTALS[
                      _load("data/expected/%s" % f)["quote_id"]] for f in exp_js),
          "%d 份：%s" % (len(exp_js), exp_js[:2]))

    pdfs = sorted(f for f in os.listdir(os.path.join(ROOT, "data", "quotes"))
                  if f.endswith(".pdf"))
    check("V41 6 份报价单 PDF 已落盘，文件名含报价编号",
          len(pdfs) == EXPECT_N_QUOTES and all("QT-2026-" in f for f in pdfs),
          "%d 份：%s" % (len(pdfs), pdfs[:2]))

    s02c = SC.s02c_pdf_on_disk()["final"]
    check("V41b 落盘的 6 份 PDF 样例同样只出现一种有效期天数（=15 天），页脚不写死别的天数",
          s02c["all_uniform"] is True,
          "%d 份 / 异常 %s / 逐份天数 %s"
          % (s02c["n"], s02c["bad"] or "无",
             {r["file"][:14]: r["days_all"] for r in s02c["files"]}))

    font_rel = PW.FONT_REL
    check("V42 内嵌中文字体与许可文件随包交付（OFL 可再分发）",
          os.path.isfile(os.path.join(ROOT, font_rel))
          and os.path.isfile(os.path.join(ROOT, "data/fonts/OFL.txt")),
          "%s %d 字节 + OFL.txt %d 字节"
          % (font_rel, os.path.getsize(os.path.join(ROOT, font_rel)),
             os.path.getsize(os.path.join(ROOT, "data/fonts/OFL.txt"))))

    # ---------------- 交付物完整性（工单【交付物】五项逐一点名） ----------------
    # ★ 为什么单独一组：#2597 实测『测试全绿但交付物缺失』——注入删掉工单点名的文档，
    #   verify 仍全绿，因为没有任何一条断言在看它。工单【交付物】那行必须拆成 checklist。
    DELIV = [
        ("V43 用例文件 tests/test_examples.py 存在且含 pytest 用例", "tests/test_examples.py", 200),
        ("V44 README 存在且写了运行与测试方法", "README.md", 1500),
        ("V45 ACCEPTANCE 存在（逐条 AC 四元组）", "ACCEPTANCE.md", 800),
        ("V46 DATA_PROVENANCE 存在（数据来源可复核）", "DATA_PROVENANCE.md", 300),
    ]
    for title, rel, minb in DELIV:
        fp = os.path.join(ROOT, rel.replace("/", os.sep))
        size = os.path.getsize(fp) if os.path.isfile(fp) else -1
        check(title, size >= minb, "%s %d 字节（下限 %d）" % (rel, size, minb))

    # ★ V47 单独写：不能去 stat verify 自己正在写入的那份日志。
    #   实测踩到：verify 的输出重定向到 report/verify_win.log，V47 在同一进程里读到的是
    #   **半截文件**（6976），而最终落盘 7127 —— 日志里因此留下一个与自己不符的数字。
    #   改为断言 report/ 目录内全部报告文件（数量 + 每个非空），输出文件数与最小字节，
    #   这两个值不随「谁正在被写」漂移，两侧日志也就不会再互相打架。
    _rep = os.path.join(ROOT, "report")
    _rep_files = sorted(os.listdir(_rep)) if os.path.isdir(_rep) else []
    _rep_sizes = [os.path.getsize(os.path.join(_rep, f)) for f in _rep_files]
    #   必须**点名**两份运行日志都在：只判「文件数 >= 5」抓不到「删掉其中一份」——
    #   tools/inject.py 的 I09 就是删 verify_win.log，第一版改成计数后它立刻漏抓（实测）。
    _need = ["verify_win.log", "verify_ubuntu.log"]
    check("V47 运行报告存在且非空（工单点名的『运行报告』）",
          len(_rep_files) >= 5 and min(_rep_sizes or [0]) >= 400
          and all(n in _rep_files for n in _need),
          # 只报文件数与点名，不报字节数：日志每次重跑都会变，把会变的数印在日志里
          # 就制造了「日志说的和包里的不符」这类自相矛盾（本轮为此返工两次）。
          "report/ %d 个文件，含 %s"
          % (len(_rep_files), [n for n in _need if n in _rep_files]))

