# -*- coding: utf-8 -*-
"""缺陷注入：往**文档与配置层**注入刻意缺陷，证明 verify 会因此变红。

与 mutate.py 的分工：
  · mutate.py 改的是模板/引擎，看「测试能不能抓到规则被改坏」；
  · inject.py 改的是**交付物本身**（模板 JSON、步骤文档、话术文档），
    看「校验链会不会放过一份坏交付物」——这类缺陷正常测试不覆盖，
    只有把交付物改坏再跑 verify 才能发现。

三种结局分开记：
  CAUGHT   注入后 verify 退出码非零（说明该缺陷会被拦住）
  MISSED   注入后 verify 仍然全绿（盲区）
  INVALID  锚点没命中（注入本身没生效，不算抓到）

安全：全部在临时副本里做，交付树只读；跑完比对源文件 sha256 未变。
运行：python tools/inject.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_REL = "sop/templates/visit.json"
ALT_REL = "templates/visit.json"
STEPS_REL = "docs/steps-visit.md"


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def copy_tree(dst):
    # ★ 必须带上 ACCEPTANCE.md 与 report/：打包闸门现在会断言这两件在包内
    #   （ACCEPTANCE 四元组 + 双平台日志），副本里缺了它们 make_zip 会失败，
    #   于是「原件必须全绿」这一步先红，整轮注入结果无法归因。
    # ★ spec.json 必须带：make_zip / make_sums 从它读 sums_skip_prefix，
    #   副本里缺了会 FileNotFoundError，于是「原件必须全绿」先红、整轮注入无法归因。
    for item in ("sop", "templates", "tests", "tools", "docs", "report",
                 "verify.py", "ACCEPTANCE.md", "README.md", "DATA_PROVENANCE.md",
                 "spec.json"):
        s = os.path.join(HERE, item)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__"))
        elif os.path.exists(s):
            shutil.copy2(s, os.path.join(dst, item))


def run_verify(workdir):
    p = subprocess.run([sys.executable, "verify.py"], cwd=workdir,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ---- 注入项：(编号, 说明, 注入函数) ----
def inj_01(d):
    """模板正本的触发事件改错 -> verify 里的 lint 或 AC2 必须变红"""
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    t["trigger"]["event"] = "visit.bogus_event"
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_02(d):
    """正本与副本不一致 -> 打包闸门/verify 的「逐字节一致」必须变红"""
    p = os.path.join(d, ALT_REL)
    t = json.load(open(p, encoding="utf-8"))
    t["steps"][0]["role"] = "前台2"
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_03(d):
    """删掉第①步的 cancel_if -> AC3「选未到访后取消」必须变红"""
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    t["steps"][0].pop("cancel_if", None)
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    # 副本同步，避免先被 inj_02 那条挡住而掩盖本条
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_04(d):
    """把②至⑤步的 condition 改成恒真 -> AC4「目的非招商全部跳过」必须变红"""
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    for s in t["steps"]:
        if s.get("conditional"):
            s["condition"] = "True"
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_05(d):
    """把第①步 role 改成招商顾问 -> AC2「派给前台」必须变红"""
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    t["steps"][0]["role"] = "招商顾问"
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_06(d):
    """正面声称真实手机号 -> lint 的 E030 必须变红"""
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    t["steps"][0]["guidance"] = "联系 " + "139" + "0000" + "1111" + " 预约"
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_07(d):
    """步骤文档缺失 -> verify 的文档完整性检查必须变红"""
    p = os.path.join(d, STEPS_REL)
    if not os.path.exists(p):
        return False
    os.remove(p)
    return True


def inj_08(d):
    """把第③步六条检查项合并回一条 -> 客户退回意见点名的缺陷必须被拦住。

    这是本次返工的原始缺陷形态：合并成「六个点位已逐一讲解」，
    执行页只能勾一个总框，记不下实际讲了哪几处。客户据此退回。
    """
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    for s in t["steps"]:
        if s["id"] == 3:
            s["checklist"] = ["六个点位已逐一讲解"]
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_09(d):
    """第③步只保留五条（漏掉「休闲区」）-> 点位逐一判据必须变红。

    与 I08 的区别：I08 是「合并」，本条是「漏项」。条数看起来接近 6 也不许放过。
    """
    p = os.path.join(d, SPEC_REL)
    t = json.load(open(p, encoding="utf-8"))
    for s in t["steps"]:
        if s["id"] == 3:
            s["checklist"] = [x for x in s["checklist"] if "休闲区" not in x]
    json.dump(t, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    p2 = os.path.join(d, ALT_REL)
    json.dump(t, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return True


def inj_10(d):
    """步骤文档的第③节把六点位删掉 -> 「文档与模板同步」判据必须变红"""
    p = os.path.join(d, STEPS_REL)
    t = open(p, encoding="utf-8").read()
    old = "、已讲解：开放工位区、已讲解：独立办公室、已讲解：会议室、已讲解：路演厅、已讲解：休闲区"
    if old not in t:
        return False
    open(p, "w", encoding="utf-8", newline="\n").write(t.replace(old, "", 1))
    return True


INJECTIONS = [
    ("I01", "模板触发事件改错", inj_01),
    ("I02", "正本与副本不一致", inj_02),
    ("I03", "删掉第①步 cancel_if（AC3 依赖）", inj_03),
    ("I04", "②至⑤步 condition 改恒真（AC4 依赖）", inj_04),
    ("I05", "第①步 role 改掉（AC2 依赖）", inj_05),
    ("I06", "正文写入真实格式手机号（E030）", inj_06),
    ("I07", "步骤文档缺失", inj_07),
    ("I08", "第③步六条检查项合并回一条（客户退回的原始缺陷）", inj_08),
    ("I09", "第③步漏掉「休闲区」一条", inj_09),
    ("I10", "步骤文档第③节删掉六点位", inj_10),
]


def main():
    files = [SPEC_REL, ALT_REL]
    before = {f: sha(os.path.join(HERE, f)) for f in files if os.path.exists(os.path.join(HERE, f))}

    # 基线：原件必须全绿，否则「变红」无法归因
    base_dir = tempfile.mkdtemp(prefix="inj_base_")
    copy_tree(base_dir)
    rc0, out0 = run_verify(base_dir)
    print("基线：原件 verify rc=%d（必须为 0，否则注入结果无法归因）" % rc0)
    if rc0 != 0:
        print("[FAIL] 原件就不绿，注入测试无意义")
        return 2

    caught = missed = invalid = 0
    for cid, desc, fn in INJECTIONS:
        d = tempfile.mkdtemp(prefix="inj_%s_" % cid)
        copy_tree(d)
        try:
            ok = fn(d)
        except Exception as e:
            print("[INVALID] %s %s -> 注入异常 %s: %s" % (cid, desc, type(e).__name__, e))
            invalid += 1
            continue
        if not ok:
            print("[INVALID] %s %s -> 锚点没命中" % (cid, desc))
            invalid += 1
            continue
        rc, out = run_verify(d)
        if rc != 0:
            fails = [l for l in out.splitlines() if l.startswith("[FAIL]")]
            print("[CAUGHT] %s %s -> 测试正确地变红了（%s）"
                  % (cid, desc, fails[0][:70] if fails else "rc=%d" % rc))
            caught += 1
        else:
            print("[MISSED] %s %s -> 注入后 verify 仍全绿（盲区）" % (cid, desc))
            missed += 1

    after = {f: sha(os.path.join(HERE, f)) for f in files if os.path.exists(os.path.join(HERE, f))}
    unchanged = before == after
    print("" + "=" * 66)
    print("注入测试说明：上面每条 CAUGHT 都是「故意改坏后测试变红」，这是它应该有的样子；"
          "要看的是 MISSED。")
    print("=" * 66)
    print("INJECT SUMMARY  抓到 %d/%d，未抓 %d，失效 %d"
          % (caught, len(INJECTIONS), missed, invalid))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    ok = (missed == 0 and invalid == 0 and unchanged and caught == len(INJECTIONS))
    print("INJECT %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
