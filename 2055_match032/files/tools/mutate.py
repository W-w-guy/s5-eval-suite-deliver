# -*- coding: utf-8 -*-
"""变异自测：把关键规则逐个改坏，每处都必须让测试变红。

只在临时副本上改，交付树只读；跑完断言源文件 sha256 未变。
锚点一律写完整行（含行尾注释），避免「子串是别处前缀」造成误报/漏报。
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

E = "opp_engine/engine.py"
S = "opp_engine/spec.py"

MUTATIONS = [
    ("M01_任意阶段出口全删", E,
     "        for s in self.cfg.any_stage_exits:\n            if s == stage:",
     "        for s in ():\n            if s == stage:"),
    ("M02_允许自环", E,
     "            if s == stage:\n                continue          # 不允许自环（on_hold 不能再结项成 on_hold）",
     "            if False:\n                continue          # 不允许自环（on_hold 不能再结项成 on_hold）"),
    ("M03_配置允许自环", S,
     "                if t.to == frm:",
     "                if False:"),
    ("M04_前置条件失败改成409", E,
     "            raise EngineError(\"PRECONDITION_FAILED\", 422,",
     "            raise EngineError(\"PRECONDITION_FAILED\", 409,"),
    ("M05_不检查前置条件", E,
     "        unmet = [n for n in trans.requires if not self._check(n, ctx)]",
     "        unmet = []"),
    ("M06_必填原因不校验", E,
     "        if trans.requires_reason and not str(ctx.get(\"reason\") or \"\").strip():",
     "        if False:"),
    ("M07_回退不限主管", E,
     "        if actor_role != \"supervisor\":",
     "        if False:"),
    ("M08_回退不要求原因", E,
     "        if not str(reason or \"\").strip():\n            raise EngineError(\"REASON_REQUIRED\", 422, {\"field\": \"reason\"})\n        hist = list(history or [])",
     "        if False:\n            raise EngineError(\"REASON_REQUIRED\", 422, {\"field\": \"reason\"})\n        hist = list(history or [])"),
    ("M09_回退一路退到入口", E,
     "        steps = min(self.cfg.revert_max_steps, len(hist) - 1)",
     "        steps = len(hist) - 1"),
    ("M10_重开窗口不限制", E,
     "        if days > self.cfg.reopen_days:",
     "        if False:"),
    ("M11_重开不看当前阶段", E,
     "        if stage != self.cfg.hold_stage:",
     "        if False:"),
    ("M12_非法跳转返回400", E,
     "        trans = self.targets(stage).get(to_stage)\n        if trans is None:\n            raise EngineError(\"ILLEGAL_TRANSITION\", 409,",
     "        trans = self.targets(stage).get(to_stage)\n        if trans is None:\n            raise EngineError(\"ILLEGAL_TRANSITION\", 400,"),
    ("M13_前置条件恒真", E,
     "        return bool(fn(ctx))",
     "        return True"),
    ("M14_不点名缺哪一方", E,
     "                miss = [k for k in (\"buyer\", \"seller\") if not w.get(k)]",
     "                miss = []"),
    ("M15_配置不校验未知终态", S,
     "        for s in self.terminal:\n            if s not in self.stages:\n                raise SpecError(\"terminal 阶段不存在：%s\" % s)",
     "        for s in self.terminal:\n            if False:\n                raise SpecError(\"terminal 阶段不存在：%s\" % s)"),
    ("M16_ORM主键退回文本", "app/types.py",
     '_ID = String(36).with_variant(PG_UUID(as_uuid=False), "postgresql")',
     '_ID = String(36)'),
    ("M17_ORM时间退回文本", "app/types.py",
     '_TS = SADateTime(timezone=True).with_variant(PG_TIMESTAMP(timezone=True), "postgresql")',
     '_TS = String(40)'),
    ("M18_迁移主键写成文本", "migrations/versions/0001_initial.py",
     '        sa.Column("id", sa.Uuid(), nullable=False),\n        sa.Column("org_id", sa.String(length=36), nullable=False),',
     '        sa.Column("id", sa.String(length=36), nullable=False),\n        sa.Column("org_id", sa.String(length=36), nullable=False),'),
    ("M19_迁移去掉时区", "migrations/versions/0001_initial.py",
     '        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),',
     '        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False),'),
    ("M20_downgrade变空操作", "migrations/versions/0001_initial.py",
     "def downgrade() -> None:\n    op.drop_index",
     "def downgrade() -> None:\n    return  # 变异：降级什么都不做\n    op.drop_index"),
]

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("app", "opp_engine", "configs", "tests", "migrations",
                 "pytest.ini", "requirements.txt", "alembic.ini"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))


def run_tests(root):
    env = dict(os.environ)
    env.setdefault("EXPECT_DB_DIALECT",
                   "postgresql" if env.get("DATABASE_URL") else "sqlite")
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([PY, "-m", "pytest", "-v", "--no-header",
                        "-p", "no:cacheprovider", "-o", "addopts="],
                       cwd=root, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace", timeout=600)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    rels = sorted({m[1] for m in MUTATIONS})
    before = {r: sha(os.path.join(HERE, r)) for r in rels}
    caught = missed = invalid = 0
    for name, rel, old, new in MUTATIONS:
        src = open(os.path.join(HERE, rel), encoding="utf-8").read()
        if old not in src:
            invalid += 1
            print("[INVALID] %s  锚点没命中：%s" % (name, rel))
            continue
        with tempfile.TemporaryDirectory(prefix="opp_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            open(tgt, "w", encoding="utf-8", newline="\n").write(body.replace(old, new, 1))
            if tgt.endswith(".py"):
                try:
                    py_compile.compile(tgt, doraise=True)
                except py_compile.PyCompileError as e:
                    invalid += 1
                    print("[INVALID] %s  变异体语法错误，不算抓到：%s"
                          % (name, str(e).splitlines()[0][:100]))
                    continue
            rc, out = run_tests(tmp)
            hits = [l for l in out.splitlines()
                    if l.startswith("FAILED") or l.startswith("ERROR tests/")]
            if rc != 0 and hits:
                caught += 1
                print("[CAUGHT] %s  %s" % (name, hits[0][:90]))
            elif rc != 0:
                # 非零退出但没有用例级失败 = conftest 导入崩溃之类，
                # 不能算「断言抓住了」，否则会把收集错误伪装成护栏有效。
                invalid += 1
                first = next((l for l in out.splitlines()
                              if "Error" in l or "error" in l), "")[:100]
                print("[WEAK] %s  rc=%d 无用例级失败（%s），不算抓到" % (name, rc, first))
            else:
                missed += 1
                print("[MISSED] %s  改坏后测试仍全绿" % name)
    after = {r: sha(os.path.join(HERE, r)) for r in rels}
    unchanged = (before == after)
    print("\nMUTATION SUMMARY  CAUGHT %d / MISSED %d / INVALID %d" % (caught, missed, invalid))
    print("交付树未改动 %s" % ("PASS" if unchanged else "FAIL"))
    return 0 if (missed == 0 and invalid == 0 and unchanged) else 1


if __name__ == "__main__":
    sys.exit(main())
