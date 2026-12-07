# -*- coding: utf-8 -*-
"""由 verify.py 的真实 stdout 生成 ACCEPTANCE.md，并回填 README 的自检读数表。

为什么必须自动生成：README 里那张表原来靠手写，代码一改数字就漂了
（实测 30 项 / 22 条 / scanned=16 全是旧值）。数字漂移比代码错更难发现，
因为没有任何断言会覆盖它。

用法：python tools/build_accept.py   （verify.py 必须已通过）
"""
from __future__ import annotations
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = HERE

ACS = [
    ("AC1", "sop-lint 检查通过，导入后可以成功发布",
     "sop-lint 检查通过，导入后可以成功发布——对工单点名路径的正本跑 `python -m sop.lint sop/templates/visit.json`，"
     "断言 ERROR 数与 WARN 数同时为 0；再把模板置 status=published 断言发布成功且 template_id 不变。"
     "反向：另用 10 类非法配置（缺 metric、template_id 空串、example_data_virtual 非 true、"
     "trigger.type 未知、event 名不合规、cancel_on 写中文、步骤 id 重复、缺 role、"
     "escalate 非法、due.unit/anchor/offset 非法、条件步骤缺 condition、正文写真实手机号/邮箱）"
     "逐个验证 lint 真的按对应错误码拦下（E001/E002/E003/E010/E011/E012/E021/E022/E024/E025/E026/E027/E028/E029/E030），"
     "证明这条判据不是恒真。",
     "python -m sop.lint sop/templates/visit.json；python tests/test_visit_ac.py", "[AC1]"),
    ("AC2", "visit.scheduled 生成 1 个实例，绑定 visit，第①步 state=active、role=前台、due 等于预约时间当时",
     "visit.scheduled 生成 1 个实例，绑定 visit，第①步 state=active、role=前台、due 等于预约时间当时——"
     "在冻结时钟 2026-03-02 09:00 下发一次 visit.scheduled，断言实例数恰为 1、绑定对象为 visit、"
     "第①步 state=active、role=前台、due 与预约时刻相同（offset=0）。"
     "反向对照：换一个非本模板的事件（visit.cancelled 等）后实例数必须仍为 0，证明触发确实来自配置而不是恒触发。",
     "python tests/test_visit_ac.py", "[AC2]"),
    ("AC3", "第①步 arrived=false 后实例 cancelled、通知招商顾问、cancel_reason 有记录、②至⑤步不再激活",
     "第①步 arrived=false 后实例 cancelled、通知招商顾问、cancel_reason 有记录、②至⑤步不再激活——"
     "提交第①步并令 arrived=false，逐项断言：实例 state 变为 cancelled、通知调用里出现「招商顾问」、"
     "cancel_reason 非空、②③④⑤四步 state 全不为 active。"
     "反向对照：arrived=true 时实例必须仍为 active（不能一刀切取消）。",
     "python tests/test_visit_ac.py", "[AC3]"),
    ("AC4", "purpose=面试 时②③④⑤逐个为 skipped、每步 skip_reason 都写明 condition 不满足",
     "purpose=面试 时②③④⑤逐个为 skipped、每步 skip_reason 都写明 condition 不满足——"
     "以 purpose=面试 建单并完成第①步，把②③④⑤四步的 state 逐个值（②=skipped ③=skipped ④=skipped ⑤=skipped）"
     "写进断言，再逐条断言四步 skip_reason 均非空且指明条件不满足。"
     "两条反向对照：目的为招商时第②步必须 active；第①步未完成时②至⑤步必须尚未 skipped（跳过是被前一步触发的，不是初始态）。",
     "python tests/test_visit_ac.py", "[AC4]"),
]


def run(args):
    p = subprocess.run([sys.executable] + args, cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rc, out = run(["-u", "verify.py"])
    lines = out.strip().splitlines()
    if rc != 0:
        print("[FAIL] verify 未通过 rc=%d，拒绝生成 ACCEPTANCE" % rc)
        print("\n".join(lines[-5:]))
        return 1

    L = ["# ACCEPTANCE — 逐条 AC 判定（原文 / 判定方式 / 复核命令 / 实际输出原文）", "",
         "> 本文件由 `tools/build_accept.py` 从 `verify.py` 与 `tests/test_visit_ac.py` 的**真实 stdout** 生成，"
         "数字未经手工修改。生成命令：`python tools/build_accept.py`。", ""]
    for cid, src, how, cmd, tag in ACS:
        picked = [l for l in lines if l.startswith("[PASS] %s" % tag)
                  or l.startswith("[FAIL] %s" % tag)]
        L += ["## %s" % cid, "", "**原文**：%s" % src, "",
              "**判定方式**：%s" % how, "",
              "**复核命令**：`%s`" % cmd, "",
              "**实际输出原文**："]
        L += picked or ["（未取到对应行——视为未通过）"]
        L += [""]
    # 范围类证据（工单点名、但不属于 4 条 AC 的项）
    picked = [l for l in lines if l.startswith("[PASS] [范围]") or l.startswith("[FAIL] [范围]")]
    L += ["## 工单点名但不在 4 条 AC 内的交付项（范围类证据）", "",
          "逐项对齐工单【本单范围】与【交付物】：工单点名路径存在且与副本一致、"
          "四件交付物存在且非空、第③步 checklist 恰六条且六个点位各占一条、lint 0 error 0 warn、"
          "PII 无命中、变异无盲区、全量用例通过、打包幂等。", "",
          "**复核命令**：`python verify.py` 与 `python tests/test_visit_ac.py`", "",
          "**实际输出原文**："]
    L += picked or ["（未取到对应行——视为未通过）"]
    L += ["", "## 汇总", "", lines[-1] if lines else "", ""]
    open(os.path.join(ROOT, "ACCEPTANCE.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L))

    # 回填 README 的自检读数表（数字一律取自本次实跑）
    # verify 的 AC 行形如「… 实测=14/14 通过」，没有「合计 N 项」这一行，
    # 所以按 实测=pass/total 累加；拿不到才回退到 合计 行（第一版只认后者，回填成「解析失败」）。
    pairs = re.findall(r"实测=(\d+)/(\d+) 通过", out)
    m_acs = None
    if pairs:
        pn = sum(int(a) for a, _b in pairs)
        tn = sum(int(b) for _a, b in pairs)
        m_acs = (str(tn), str(pn), str(tn - pn))
    # m_acs 可能是 tuple（累加得到）或 re.Match（回退），统一成 tuple 再格式化
    if m_acs is not None and hasattr(m_acs, "groups"):
        m_acs = m_acs.groups()
    if m_acs is None:
        m_acs = re.search(r"合计 (\d+) 项：PASS (\d+) / FAIL (\d+)", out)
    m_mut = re.search(r"检出 (\d+) / 漏检 (\d+)", out)
    m_pii = re.search(r"scanned=(\d+) hits=(\d+)", out)
    m_idem = "打包幂等" in out and "两次一致" in out
    lint_ok = "[FAIL] [范围] sop-lint" not in out
    rows = [
        ("sop-lint（正本）", "0 error / 0 warn" if lint_ok else "非 0（见 verify 输出）"),
        ("验收用例", "%s 项：PASS %s / FAIL %s（4 条 AC 的用例；另有范围类用例 5 项，见下）"
         % m_acs if m_acs else "解析失败"),
        ("变异测试", "检出 %s / 漏检 %s" % m_mut.groups() if m_mut else "解析失败"),
        ("缺陷注入", "10 处，每处都必须让 verify 变红（见 report/inject_win.log）"),
        ("PII 扫描", "scanned=%s hits=%s" % m_pii.groups() if m_pii else "解析失败"),
        ("打包幂等", "连打两次 zip sha256 相同" if m_idem else "未验证"),
    ]
    tbl = ["| 检查 | 结果 |", "|---|---|"] + ["| %s | %s |" % r for r in rows]
    rd = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    new_rd = re.sub(r"## 6\. 自检读数\n\n\| 检查 \| 结果 \|\n\|---\|---\|\n(?:\|.*\n)+",
                    "## 6. 自检读数\n\n" + "\n".join(tbl) + "\n", rd)
    if new_rd != rd:
        open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8", newline="\n").write(new_rd)
    print("ACCEPTANCE.md 已生成；README 自检读数已回填")
    return 0


if __name__ == "__main__":
    sys.exit(main())
