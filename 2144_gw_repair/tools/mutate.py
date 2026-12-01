# -*- coding: utf-8 -*-
"""变异自测：把修复流程的关键行为逐个改坏，每处都必须让测试变红。

四条纪律（都踩过）：
  1. 只在临时副本上改，交付树只读；跑完断言源文件 sha256 未变。
  2. 变异体写入后先 py_compile —— 语法错误是「收集失败」不是「断言抓住」。
  3. 必须出现用例级 FAILED 行才算 CAUGHT；只有非零退出码记 WEAK。
  4. 锚点写完整行。

本单重点保的三件事：
  - 调用次数（多了白烧配额，少了修不好）
  - 「绝不把不合格 JSON 当成功返回」（一旦破了就是生产事故）
  - 用量必须计入（漏了就是超卖）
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

R = "gateway/repair.py"
S = "gateway/schema_check.py"
T = "gateway/types.py"
P = "prompts/gw_repair.md"

MUTATIONS = [
    # --- 调用次数与修复策略 ------------------------------------------------
    ("M01_首次不合格也直接返回", R,
     '        if obj is not None:\n            return {"ok": True, "result": obj,\n                    "log": CallLog(feature_code=self.feature_code, status="valid",\n                                   model_used=actual, attempts=attempts, usage=usage,\n                                   errors=step_errors, repaired_at_step=None,\n                                   trace=trace)}\n        step_errors.append(errs)',
     '        return {"ok": True, "result": obj or {},\n                "log": CallLog(feature_code=self.feature_code, status="valid",\n                               model_used=actual, attempts=attempts, usage=usage,\n                               errors=step_errors, repaired_at_step=None,\n                               trace=trace)}\n        step_errors.append(errs)'),

    # 原 M02 是「加一行自赋值」，行为完全没变 —— 无效变异，抓不到是必然的。
    # 换成真正改变控制流的：同模型修复轮直接跳过（拿首次的坏结果当修复结果）。
    ("M02_同模型修复轮不重调", R,
     '        obj, bad_text, errs, actual = self._call_and_check(\n            self.primary_model, repair_msgs, usage)\n        attempts += 1',
     '        attempts += 1'),

    ("M03_第二次修复用备用模型", R,
     '        obj, bad_text, errs, actual = self._call_and_check(\n            self.primary_model, repair_msgs, usage)\n        attempts += 1',
     '        obj, bad_text, errs, actual = self._call_and_check(\n            self.fallback_model or self.primary_model, repair_msgs, usage)\n        attempts += 1'),

    ("M04_备用模型也用修复消息", R,
     '            obj, bad_text, errs, actual = self._call_and_check(\n                self.fallback_model, messages, usage)',
     '            obj, bad_text, errs, actual = self._call_and_check(\n                self.fallback_model, build_repair_messages(messages, bad_text, errs), usage)'),

    ("M05_关掉降级仍然调备用模型", R,
     '        if self.allow_model_fallback and self.fallback_model:',
     '        if self.fallback_model:'),

    ("M06_额外调用次数上限放大到3", R,
     'MAX_EXTRA_CALLS = 2          # 工单：额外调用最多 2 次',
     'MAX_EXTRA_CALLS = 3          # 工单：额外调用最多 2 次'),

    # --- 「绝不把不合格当成功」-------------------------------------------
    ("M07_不合格也当成功返回", R,
     '        ok, errs, _impl = schema_check.validate(obj, self.schema)\n        return (obj if ok else None), text, errs, actual',
     '        ok, errs, _impl = schema_check.validate(obj, self.schema)\n        return obj, text, errs, actual'),

    ("M08_失败时也不抛异常", R,
     '        raise GwError(\n            "SCHEMA_VALIDATION_FAILED",',
     '        return {"ok": True, "result": {}, "log": log}\n        raise GwError(\n            "SCHEMA_VALIDATION_FAILED",'),

    ("M09_422改成400", R,
     '            http_status=422,',
     '            http_status=400,'),

    ("M10_失败日志记成valid", R,
     '        log = CallLog(feature_code=self.feature_code, status="schema_invalid",',
     '        log = CallLog(feature_code=self.feature_code, status="valid",'),

    # --- 用量 --------------------------------------------------------------
    ("M11_用量不累加", R,
     '        usage_total.add(usage)',
     '        pass'),

    ("M12_估算标记不传播", T,
     '        self.estimated = self.estimated or other.estimated',
     '        self.estimated = False'),

    # --- 修复消息 ----------------------------------------------------------
    ("M13_修复消息不附不合格输出", R,
     '    body_lines = ["【你上一次的输出】", bad_output, "", "【校验错误】"]',
     '    body_lines = ["【你上一次的输出】", "", "", "【校验错误】"]'),

    ("M14_错误条数不截断", R,
     'MAX_ERRORS_IN_PROMPT = 5     # 工单：前 5 条校验错误',
     'MAX_ERRORS_IN_PROMPT = 99    # 工单：前 5 条校验错误'),

    ("M15_删掉固定指令", R,
     'FIXED_INSTRUCTION = "只输出修正后的 JSON，不要任何解释。"',
     'FIXED_INSTRUCTION = ""'),

    ("M16_修复消息污染原消息", R,
     '    msgs = [dict(m) for m in original_messages]',
     '    msgs = original_messages'),

    # --- schema 校验 -------------------------------------------------------
    ("M17_校验恒通过", S,
     '    schema = schema or load_schema()\n    try:\n        import jsonschema',
     '    return True, [], "jsonschema"\n    schema = schema or load_schema()\n    try:\n        import jsonschema'),

    ("M18_数组输入时不报类型错", S,
     '    if not root_type_ok:\n        return ["$: %s（期望 %s，实际 %s）"\n                % (describe("type"), schema["type"], type(value).__name__)]',
     '    if False:\n        return ["$: %s（期望 %s，实际 %s）"\n                % (describe("type"), schema["type"], type(value).__name__)]'),

    ("M19_错误文案漏掉字段名", S,
     '    return "%s %r" % (base, field_name) if field_name else base',
     '    return base'),

    # --- 提示词文件 -------------------------------------------------------
    ("M20_提示词版本号改错", P,
     "- 版本：**gw-repair-v1**",
     "- 版本：**gw-repair-v9**"),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("gateway", "prompts", "schema", "data", "tests", "docs",
                 "tools", "pytest.ini", "requirements.txt"):
        src = os.path.join(HERE, item)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst, item),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        elif os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst, item))


def run_tests(root):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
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
        with tempfile.TemporaryDirectory(prefix="rp_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            nb = body.replace(old, new, 1)
            if nb == body:
                invalid += 1
                print("[INVALID] %s  替换后内容未变" % name)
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
                print("[CAUGHT] %s  -> 测试正确地变红了：%s" % (name, hits[0][:76]))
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
