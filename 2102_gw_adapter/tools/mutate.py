# -*- coding: utf-8 -*-
"""变异自测：把关键实现与配置逐个改坏，每处都必须让测试变红。

四条纪律（都踩过坑）：
  1. 只在临时副本上改，交付树只读；跑完断言源文件 sha256 未变。
  2. 变异体写入后先 py_compile —— 语法错误导致的 rc=4 是「收集失败」不是
     「断言抓住」，混在一起会让 CAUGHT 数虚高。
  3. 必须出现用例级 FAILED 行才算 CAUGHT；只有非零退出码记 WEAK。
  4. 锚点写完整行。子串锚点会在「A 是 B 的前缀」时误报，或改不到真实行。

本单特殊性：**配置（gw_quirks.yaml）是核心交付物**，所以变异必须覆盖配置侧。
只改代码不改配置，等于没测「配置驱动」这个卖点。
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

# 子进程一律不弹控制台窗口。
# 踩过的坑：父进程用 DETACHED_PROCESS 启动时自己没有控制台，
# 于是每个 subprocess.run 子进程都会新建一个控制台窗口 ——
# 变异测试跑 22 次 pytest 就是 22 个黑窗，直接干扰用户工作。
# CREATE_NO_WINDOW 让子进程继承「无窗口」，这才是正确做法。
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


A = "gateway/adapter.py"
Q = "gateway/quirks.py"
T = "gateway/tokenizer.py"
Y = "config/gw_quirks.yaml"

MUTATIONS = [
    # --- 代码侧 -------------------------------------------------------------
    ("M01_finish_reason未知值不归error", Q,
     '        return self.finish_reason_map.get(str(vendor_value), "error")',
     '        return self.finish_reason_map.get(str(vendor_value), str(vendor_value))'),

    ("M02_缺失finish_reason归stop", Q,
     '        if vendor_value is None:\n            return "error"',
     '        if vendor_value is None:\n            return "stop"'),

    ("M03_usage缺失时不估算", A,
     '            ep, ec, et = tokenizer.estimate_usage(request_messages or [], content)\n'
     '            usage = Usage(prompt_tokens=ep, completion_tokens=ec,\n'
     '                          total_tokens=et, estimated=True)',
     '            usage = Usage(prompt_tokens=0, completion_tokens=0,\n'
     '                          total_tokens=0, estimated=True)'),

    ("M04_估算不标记estimated", A,
     '                          total_tokens=et, estimated=True)',
     '                          total_tokens=et, estimated=False)'),

    ("M05_有usage也强行估算", A,
     '        if isinstance(p, int) and isinstance(c, int):',
     '        if False:'),

    # 原 M06「估算器对空文本返回 0 以外」是无效变异：max(tokens,1) 属死代码，
    # 改掉它行为不变。换成真正影响结果的变异——把 CJK 规则改成与非 CJK 同价。
    ("M06_估算器把CJK按ASCII计价", T,
     '    return cjk + (other + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN',
     '    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN'),

    ("M07_降级链跳过json_object", A,
     '            if self.quirks.supports_json_object():\n'
     '                return "json_object", True\n'
     '            return None, True',
     '            return None, True'),

    ("M08_降级不注入schema", A,
     '        if inject and req.json_schema:\n            msgs = self._inject_schema_hint(msgs, req.json_schema)',
     '        if False:\n            msgs = self._inject_schema_hint(msgs, req.json_schema)'),

    ("M09_原生支持时也注入schema", A,
     '        if inject and req.json_schema:',
     '        if req.json_schema:'),

    ("M10_内容拦截不判", Q,
     '        if not in_codes:\n            return False',
     '        if True:\n            return False'),

    ("M11_错误码统一成UPSTREAM_ERROR", Q,
     '        return self.error.get("code_map", {}).get(str(vendor_code), "UPSTREAM_ERROR")',
     '        return "UPSTREAM_ERROR"'),

    ("M12_不回读厂商原始finish_reason", A,
     '            vendor_finish_reason="" if vendor_finish is None else str(vendor_finish),',
     '            vendor_finish_reason="",'),

    ("M13_200加success_false不判失败", A,
     '        if parsed.get("success") is False:\n            self._raise_from_http(resp.status_code, parsed, resp.text)',
     '        if False:\n            self._raise_from_http(resp.status_code, parsed, resp.text)'),

    ("M14_health把401判为不健康", A,
     '            return resp.status_code < 500',
     '            return resp.status_code == 200'),

    ("M15_流式分片序号不自增", A,
     '                    index += 1',
     '                    index += 0'),

    # --- 配置侧（本单核心交付物）-------------------------------------------
    ("M16_配置beta的max_tokens映射改错", Y,
     "      max_tokens: length         # 厂商用 max_tokens 表示被截断",
     "      max_tokens: stop           # 厂商用 max_tokens 表示被截断"),

    ("M17_配置gamma的end_turn映射改错", Y,
     "      end_turn: stop             # 这家的正常结束叫 end_turn",
     "      end_turn: error            # 这家的正常结束叫 end_turn"),

    ("M18_配置gamma删掉json_object能力", Y,
     "      json_object: false         # json_object 也不支持，只能靠提示词约束",
     "      json_object: true          # json_object 也不支持，只能靠提示词约束"),

    ("M19_配置alpha声明支持schema但关掉object", Y,
     "      json_schema: true          # 原生支持 response_format={\"type\":\"json_schema\"}\n      json_object: true",
     "      json_schema: true          # 原生支持 response_format={\"type\":\"json_schema\"}\n      json_object: false"),

    ("M20_配置gamma的usage路径改错", Y,
     "      prompt: result.usage.prompt",
     "      prompt: usage.prompt"),

    # --- 配置驱动是否真的是卖点：故意在代码里硬编码厂名 ------------------
    ("M21_代码里硬编码gamma的正文路径", A,
     '        content = q.extract_content(body)',
     '        content = (dig(body, "result.output.content") if self.vendor == "gamma"\n                   else q.extract_content(body))'),

    # --- 第四家厂商的配置化能力被写死 -----------------------------------
    ("M22_降级链只认json_schema", A,
     '        if want == "json_object":\n            if self.quirks.supports_json_object():\n                return "json_object", False\n            return None, True',
     '        if want == "json_object":\n            return "json_object", False'),
]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(dst):
    for item in ("gateway", "config", "fixtures", "tests", "tools",
                 "pytest.ini", "requirements.txt"):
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
        with tempfile.TemporaryDirectory(prefix="gw_mut_") as tmp:
            _copy(tmp)
            tgt = os.path.join(tmp, rel)
            body = open(tgt, encoding="utf-8").read()
            new_body = body.replace(old, new, 1)
            if new_body == body:
                invalid += 1
                print("[INVALID] %s  替换后内容未变" % name)
                continue
            open(tgt, "w", encoding="utf-8", newline="\n").write(new_body)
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
                print("[CAUGHT] %s  -> 测试正确地变红了：%s" % (name, hits[0][:80]))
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
