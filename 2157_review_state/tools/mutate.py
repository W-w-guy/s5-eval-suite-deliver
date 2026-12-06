# -*- coding: utf-8 -*-
"""变异测试：18 处关键规则逐个改坏，每处都必须让相关测试变红。

三条硬约束（都踩过）：
  1) 只在临时副本上改，交付树只读。跑完断言源文件 sha256 未变。
     —— 曾经有变异体被打进交付 zip（本机全绿、Ubuntu 才炸），根因就是「改交付树 + finally 还原」。
  2) old 必须是文件里的**完整一行**。写子串时：
     old 是另一处代码的前缀 -> 闸门 100% 误报；new 是 old 的前缀 -> 闸门 100% 漏报。
     下面每条都配 `_assert_anchor_ok()` 逐条验证 old 在、new 不在。
  3) 每个变异只跑它该打红的测试文件，不是全量。全量 218 个用例跑 18 轮要 6 分钟以上，
     跑不完就容易被中途杀掉，反而留下半截状态。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (名称, 相对路径, old 完整行, new 完整行, 该变红测试文件)
MUTATIONS = [
    ("M1  转换表删掉 L2 approve 边", "app/states.py",
     '    ("L2", "pending_approval", "approve"): "effective",',
     '    # ("L2", "pending_approval", "approve"): "effective",',
     ["tests/test_ac1_transitions.py"]),

    ("M2  给 L0 加一条到 effective 的边", "app/states.py",
     '    ("L0", "reference", "adopt"): "adopted",',
     '    ("L0", "reference", "adopt"): "adopted",\n    ("L0", "reference", "confirm"): "effective",',
     ["tests/test_ac3_l0.py"]),

    ("M3  自审检查放过起草人", "app/service.py",
     "        if actor_id == row.drafter_id:",
     "        if False:",
     ["tests/test_ac2_self_approval.py"]),

    ("M4  自审检查放过提交人", "app/service.py",
     "        if row.submitted_by and actor_id == row.submitted_by:",
     "        if False:",
     ["tests/test_ac2_self_approval.py"]),

    ("M5  审批不校验主管角色", "app/service.py",
     "        if not self.iam.has_role(actor_id, ROLE_SUPERVISOR):",
     "        if False:",
     ["tests/test_ac2_self_approval.py"]),

    ("M6  审批不校验同 site", "app/service.py",
     "        if not self.iam.in_site(actor_id, row.site_id):",
     "        if False:",
     ["tests/test_ac2_self_approval.py"]),

    ("M7  CAS 不比较 lock_version（乐观锁失效）", "app/service.py",
     '                " WHERE id = :id AND lock_version = :lv"), params)',
     '                " WHERE id = :id AND :lv = :lv"), params)',
     ["tests/test_ac4_concurrency.py"]),

    ("M8  过期边界 >= 改成 >（恰好 7 天就过期）", "app/service.py",
     "                if row.pending_since >= cutoff:",
     "                if row.pending_since > cutoff:",
     ["tests/test_ac5_expire.py"]),

    ("M9  过期按 updated_at 判（编辑会续命）", "app/service.py",
     "                if row.pending_since >= cutoff:",
     "                if row.updated_at >= cutoff:",
     ["tests/test_ac5_expire.py"]),

    ("M10 edit 也重置过期倒计时", "app/service.py",
     "            if to_state in PENDING_STATES and to_state != state:",
     "            if to_state in PENDING_STATES:",
     ["tests/test_ac5_expire.py"]),

    ("M11 不校验意见必填", "app/service.py",
     '            if (level, state, action) in COMMENT_REQUIRED_SET and not (comment or "").strip():',
     "            if False:",
     ["tests/test_contract.py"]),

    ("M12 非法转换返回错误的码", "app/service.py",
     "                    INVALID_TRANSITION,",
     '                    "SOME_OTHER_CODE",',
     ["tests/test_ac1_transitions.py"]),

    ("M13 撤回不校验起草人", "app/service.py",
     '            if action == "withdraw" and actor_id != row.drafter_id:',
     "            if False:",
     ["tests/test_contract.py"]),

    ("M14 允许调用方降级", "app/registry.py",
     "    if rank(requested) < rank(need):",
     "    if False:",
     ["tests/test_contract.py"]),

    ("M15 过期改了状态但不写动作记录", "app/service.py",
     "                aid = new_uuid()",
     "                aid = new_uuid()\n                continue",
     ["tests/test_ac5_expire.py"]),

    ("M16 过期只扫 pending_review", "app/states.py",
     'PENDING_STATES = ("pending_review", "pending_approval")',
     'PENDING_STATES = ("pending_review",)',
     ["tests/test_ac5_expire.py"]),

    ("M17 写库时不推进 lock_version", "app/service.py",
     "            new_lv = lv + 1",
     "            new_lv = lv",
     ["tests/test_ac4_concurrency.py"]),

    ("M18 建草稿时不按注册级别解析", "app/service.py",
     "        resolved = resolve_level(feature_key, level, self.registry)",
     "        resolved = level",
     ["tests/test_contract.py"]),
]


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def block_in(text, pattern):
    """按【行块】比较，不做子串比较。

    子串比较两种坑都踩过：old 是另一处代码的前缀 -> 闸门 100% 误报；
    new 是 old 的前缀 -> 闸门 100% 漏报。行块比较两个都躲开。
    """
    plines = [l.rstrip() for l in pattern.splitlines() if l.strip()]
    if not plines:
        return False
    tl = [l.rstrip() for l in text.splitlines()]
    n = len(plines)
    for i in range(len(tl) - n + 1):
        if tl[i:i + n] == plines:
            return True
    return False


def assert_anchor_ok():
    """逐条检查锚点：old 必须作为行块在、new 必须不作为行块在。否则这条变异本身无效。"""
    bad = []
    for name, rel, old, new, _files in MUTATIONS:
        src = open(os.path.join(HERE, rel), encoding="utf-8").read()
        if not block_in(src, old):
            bad.append((name, "old 不作为行块存在"))
        elif block_in(src, new):
            bad.append((name, "new 已作为行块存在（疑似残留）"))
    return bad


def _copy_tree(dst):
    for item in ("app", "tests", "tools", "pytest.ini"):
        s = os.path.join(HERE, item)
        d = os.path.join(dst, item)
        if os.path.isfile(s):
            shutil.copy2(s, d)
        else:
            shutil.copytree(s, d, ignore=shutil.ignore_patterns(
                "__pycache__", ".pytest_cache", "*.pyc"))
    # reports/ 由本工具的构建步骤产生；复制过去，否则某些 test 会因缺文件报错
    os.makedirs(os.path.join(dst, "reports"), exist_ok=True)


def _run_pytest(workdir, files):
    args = [sys.executable, "-m", "pytest", "-q", "--no-header",
            "-p", "no:cacheprovider", "-o", "addopts="] + list(files)
    r = subprocess.run(args, cwd=workdir, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    tail = (r.stdout or "").strip().splitlines()
    return r.returncode, (tail[-1] if tail else "")


def main(argv):
    only = argv[1] if len(argv) > 1 else None

    stale = assert_anchor_ok()
    if stale:
        print("变异锚点无效（这些条目测不到东西）：")
        for n, why in stale:
            print("  - %s: %s" % (n, why))

    before = {}
    for m in MUTATIONS:
        before[m[1]] = _sha(os.path.join(HERE, m[1]))

    tmp = tempfile.mkdtemp(prefix="mut2157_")
    _copy_tree(tmp)

    # 原件基线：先确认副本里这些测试本身是全绿的
    all_files = sorted({f for m in MUTATIONS for f in m[4]})
    rc0, tail0 = _run_pytest(tmp, all_files)
    print("基线：%s -> rc=%d %s" % (", ".join(os.path.basename(f) for f in all_files),
                                    rc0, tail0))
    if rc0 != 0:
        print("原副本基线不绿，变异结果无意义")
        return 3

    caught = missed = invalid = 0
    for name, rel, old, new, files in MUTATIONS:
        if only and not name.startswith(only):
            continue
        path = os.path.join(tmp, rel)
        orig = open(path, encoding="utf-8").read()
        if not block_in(orig, old):
            print("  [INVALID] %s  锚点不在" % name)
            invalid += 1
            continue
        open(path, "w", encoding="utf-8", newline="\n").write(orig.replace(old, new, 1))
        changed = open(path, encoding="utf-8").read() != orig
        if not changed:
            print("  [INVALID] %s  写入后内容没变，注入失败" % name)
            invalid += 1
            open(path, "w", encoding="utf-8", newline="\n").write(orig)
            continue
        rc, tail = _run_pytest(tmp, files)
        open(path, "w", encoding="utf-8", newline="\n").write(orig)
        if rc != 0:
            caught += 1
            print("  [CAUGHT] %s  %s" % (name, tail))
        else:
            missed += 1
            print("  [MISSED] %s  %s" % (name, tail))

    # 交付树必须一字未动
    after = {}
    for m in MUTATIONS:
        rel = m[1]
        after[rel] = _sha(os.path.join(HERE, rel))
    dirty = [rel for rel in before if before[rel] != after[rel]]
    print("交付树未改动 %s" % ("PASS" if not dirty else "FAIL: %s" % dirty))
    print("CAUGHT %d / MISSED %d / INVALID %d" % (caught, missed, invalid))
    return 0 if (missed == 0 and invalid == 0 and not dirty) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
