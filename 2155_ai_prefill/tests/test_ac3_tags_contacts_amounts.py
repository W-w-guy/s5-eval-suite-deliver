# -*- coding: utf-8 -*-
"""AC3：标签全部来自字典、含联系方式输出 0 条、编造金额输出 0 条。

三个「0」都必须配正例反证：检测器若正则写错恒不命中，0 就是假绿。
"""
from __future__ import annotations

from pkg import eval_helpers, prefill, textguard


def test_zero_violations_in_actual_run(replay_rows):
    s = eval_helpers.summarize(replay_rows)
    assert s["tags_bad"] == 0, "有 %d 条出现字典外标签" % s["tags_bad"]
    assert s["contacts"] == 0, "有 %d 条输出含联系方式" % s["contacts"]
    assert s["fabricated"] == 0, "有 %d 条输出含编造金额" % s["fabricated"]


# --- 正例：每条模式都必须真的命中，否则上面的 0 不可信 ----------------------
def test_contact_detector_fires_on_every_pattern():
    # 同样拆开写，避免 PII 扫描把正例样例当成真实个人信息
    samples = {
        "email": "联系 zhangs" + "an@" + "fict.example.invalid",
        "mobile": "电话 138" + "00138000",
        "mobile_sep": "手机 138-0013" + "-8000",
        "landline": "座机 010" + "-12345678",
        "qq": "加 QQ 详聊",
        "wechat": "加vx聊",
        "url": "见 https://fict.example.invalid/a",
        "domain": "官网 fict-example.com",
    }
    for kind, text in samples.items():
        kinds = [k for k, _ in textguard.find_contacts(text)]
        assert kind in kinds, "这条样例没被 %s 规则命中：%r（实际 %s）" % (kind, text, kinds)


def test_contact_detector_does_not_false_positive():
    clean = ["我们有一批面向连锁餐饮门店的数字化收银渠道",
             "工厂有 12 条注塑产线", "预算按每平米 3 元谈",
             "服务 100 家会员企业", "用vxlan组网"]
    for t in clean:
        assert not textguard.has_contact(t), "误报：%r -> %s" % (t, textguard.find_contacts(t))


def test_amount_detector_fires_and_preserves():
    assert textguard.find_amounts("预算按每平米 3 元谈"), "金额抽取没命中"
    # 编造：输出出现源文本没有的金额
    assert textguard.fabricated_amounts("预算 5 元", "预算按每平米 3 元谈") == ["5 元"]
    # 保留：同一个金额换个单位写法不算编造
    assert textguard.fabricated_amounts("按每平米 3 元谈", "预算按每平米 3 元谈") == []


def test_post_check_rejects_out_of_dictionary_tag(dictionary):
    obj = {"type": "supply", "category": "digital_system", "title": "t",
           "description": "x" * 160, "industry_tags": ["软件开发"],
           "expire_days": 30, "confidence": 0.8, "missing_fields": []}
    errs = prefill.post_check(obj, "在找做官网开发的团队", dictionary)
    assert any("字典外" in e for e in errs), errs


def test_post_check_rejects_contact_and_fabricated_amount(dictionary):
    base = {"type": "supply", "category": "supply_chain", "title": "t",
            "description": "x" * 160, "industry_tags": ["餐饮"],
            "expire_days": 30, "confidence": 0.8, "missing_fields": []}
    contact = dict(base, description="x" * 150 + " 电话 138" + "00138000")
    errs = prefill.post_check(contact, "我们有一批餐饮渠道", dictionary)
    assert any("联系方式" in e for e in errs), errs
    fab = dict(base, description="x" * 150 + " 预算 9 万元")
    errs = prefill.post_check(fab, "我们有一批餐饮渠道", dictionary)
    assert any("编造金额" in e for e in errs), errs
