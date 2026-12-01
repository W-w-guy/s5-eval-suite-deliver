# -*- coding: utf-8 -*-
"""变异自测：把关键实现改坏，每处都必须让测试变红。

本单重点保三件事：
  - 「同时只能一个 active」不能只靠应用层检查（并发下会失效）
  - replay 必须读记录里的版本，不能读当前 active
  - 排序的 tie-break 必须确定，否则 replay 会漂
"""
from __future__ import annotations

import hashlib
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

E = "app/engine.py"
S = "app/service.py"
D = "app/db.py"
M = "migrations/versions/0001_initial.py"

MUTATIONS = [
    # --- AC1 唯一 active ---------------------------------------------------
    ("M01_激活不退役旧版本", S,
     '    if current is not None and current.id != row.id:\n        current.status = "retired"',
     '    if False:\n        current.status = "retired"'),

    # 原 M02「把 ORM 的 Index unique 改成 False」在 PostgreSQL 档是无效变异：
    # 该档的索引由**迁移文件**建，ORM 声明不参与建表（实测确认 indexdef 仍带 UNIQUE）。
    # 换成真正生效的：把迁移文件里的 unique 去掉。
    ("M02_迁移里索引改成非唯一", M,
     '        unique=True, postgresql_where=sa.text("status = \'active\'"),',
     '        unique=False, postgresql_where=sa.text("status = \'active\'"),'),

    # 原 M03 只删 sqlite_where —— 在 PostgreSQL 档下 sqlite_where 根本不参与建索引，
    # 属无效变异（行为不变，MISSED 是必然的）。改成删 postgresql_where：
    # 唯一索引会作用于全部行，于是「两个 draft 共存」会被误拦。
    ("M03_迁移里索引去掉where条件", M,
     '        unique=True, postgresql_where=sa.text("status = \'active\'"),\n        sqlite_where=sa.text("status = \'active\'"),',
     '        unique=True,'),

    # --- AC2 权重和 --------------------------------------------------------
    ("M04_权重和容差改成严格等于", E,
     '    if abs(total_fixed - one_fixed) > tol_fixed:',
     '    if total_fixed != one_fixed:'),

    ("M05_权重和不校验", E,
     '    if abs(total_fixed - one_fixed) > tol_fixed:',
     '    if False:'),

    ("M06_负权重不拦", E,
     '        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:\n            bad[f] = v',
     '        if not isinstance(v, (int, float)):\n            bad[f] = v'),

    ("M07_缺因子不拦", E,
     '    if missing:\n        raise EngineError("WEIGHTS_INVALID", "缺少因子：%s" % missing, 422,\n                          {"missing": missing})',
     '    if False:\n        raise EngineError("WEIGHTS_INVALID", "缺少因子：%s" % missing, 422,\n                          {"missing": missing})'),

    ("M08_非主管也能激活", S,
     '    _require_role(principal, "ops_supervisor")',
     '    pass'),

    # --- AC3 replay --------------------------------------------------------
    ("M09_replay用当前active版本", S,
     '    ver = session.execute(\n        select(db.WeightVersion).where(\n            db.WeightVersion.id == run.weight_version_id)).scalars().first()',
     '    ver = get_active(session, principal)'),

    ("M10_replay不比排序", E,
     '    if list(run_record.get("ranking") or []) != list(ranking):',
     '    if False:'),

    ("M11_replay不比得分", E,
     '        if to_fixed(rec_scores[cid]) != to_fixed(scores[cid]):',
     '        if False:'),

    ("M12_算法版本不一致不报错", E,
     '    if recorded_algo != current_algo_version:',
     '    if False:'),

    # 原 M13 用两次 sort 实现，第二次把第一次的稳定性覆盖掉了，行为其实没变，
    # 属无效变异。改成直接反转 tie-break 的键。
    ("M13_排序tie_break反了", E,
     '    scored.sort(key=lambda x: (-x[1], x[0]))',
     '    scored.sort(key=lambda x: (-x[1], [-ord(c) for c in x[0]]))'),

    ("M14_惩罚不扣分", E,
     '    total -= _penalty(candidate, penalties)',
     '    total -= 0'),

    ("M15_惩罚无上限", E,
     '    e = min(exposure * float(p_exp["factor"]), float(p_exp["cap"]))\n    u = min(unadopted * float(p_una["factor"]), float(p_una["cap"]))',
     '    e = exposure * float(p_exp["factor"])\n    u = unadopted * float(p_una["factor"])'),

    # --- AC4 历史不变 ------------------------------------------------------
    ("M16_切换时改写历史得分", S,
     '    audit(session, principal, "weight_version", row.id, "activate",\n          {"code": row.code, "weights": w})',
     '    for _run in session.execute(select(db.MatchRun)).scalars().all():\n        _run.scores = json.dumps({k: 0.1 for k in _parse(_run.scores)})\n    audit(session, principal, "weight_version", row.id, "activate",\n          {"code": row.code, "weights": w})'),

    ("M17_激活不写审计", S,
     '    audit(session, principal, "weight_version", row.id, "activate",\n          {"code": row.code, "weights": w})',
     '    pass'),

    ("M18_match_run不存算法版本", S,
     '        weight_version_id=ver.id, algo_version=engine.ALGO_VERSION,',
     '        weight_version_id=ver.id, algo_version="unknown",'),

    ("M19_匹配不记快照", S,
     '        input_snapshot=json.dumps(snapshot, ensure_ascii=False, sort_keys=True),',
     '        input_snapshot="{}",'),

    # --- 其他 -------------------------------------------------------------
    ("M20_只改active不改draft限制", S,
     '    if row.status != "draft":\n        raise EngineError("NOT_DRAFT", "只有草稿可以修改，当前状态 %r" % row.status, 409)',
     '    if False:\n        raise EngineError("NOT_DRAFT", "只有草稿可以修改，当前状态 %r" % row.status, 409)'),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("app", "migrations", "tests", "tools",
                 "alembic.ini", "pytest.ini", "requirements.txt"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))


def run_tests(root):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("EXPECT_DB_DIALECT",
                   "postgresql" if env.get("DATABASE_URL") else "sqlite")
    p = subprocess.run([PY, "-m", "pytest", "-v", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts="],
                       cwd=root, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace", timeout=600,
                       creationflags=_NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rels = sorted({m[1] for m in MUTATIONS})
    before = {r: sha(os.path.join(HERE, r)) for r in rels}
    caught = missed = invalid = weak = 0
    for name, rel, old, new in MUTATIONS:
        src = open(os.path.join(HERE, rel), encoding="utf-8").read()
        if old not in src:
            invalid += 1
            print("[INVALID] %s  锚点没命中：%s" % (name, rel))
            continue
        with tempfile.TemporaryDirectory(prefix="mw_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            nb = body.replace(old, new, 1)
            if nb == body:
                invalid += 1
                print("[INVALID] %s  替换后未变" % name)
                continue
            open(tgt, "w", encoding="utf-8", newline="\n").write(nb)
            if tgt.endswith(".py"):
                try:
                    py_compile.compile(tgt, doraise=True)
                except py_compile.PyCompileError:
                    invalid += 1
                    print("[INVALID] %s  变异体语法错误，不算抓到" % name)
                    continue
            rc, out = run_tests(tmp)
            hits = [l for l in out.splitlines()
                    if l.startswith("FAILED") or l.startswith("ERROR tests/")]
            if rc != 0 and hits:
                caught += 1
                print("[CAUGHT] %s  -> 测试正确地变红了：%s" % (name, hits[0][:74]))
            elif rc != 0:
                weak += 1
                print("[WEAK] %s  rc=%d 无用例级失败，不算抓到" % (name, rc))
            else:
                missed += 1
                print("[MISSED] %s  改坏后测试仍全绿" % name)
    after = {r: sha(os.path.join(HERE, r)) for r in rels}
    unchanged = (before == after)
    print("\n" + "=" * 64)
    print("变异测试说明：上面每一条 CAUGHT 都是「故意改坏后测试变红」，")
    print("这是它应该有的样子。要看的是 MISSED —— 改坏了还全绿才是漏抓。")
    print("=" * 64)
    print("MUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d / WEAK %d"
          % (caught, missed, invalid, weak))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    return 0 if (missed == 0 and invalid == 0 and weak == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
