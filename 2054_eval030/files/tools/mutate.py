# -*- coding: utf-8 -*-
"""变异测试：把每处关键规则改坏，验证断言真的会红。

三条判据缺一不可：
  - 锚点必须命中（找不到就记 INVALID——锚点没命中等于变异本身失效，不能记作抓到）
  - 改坏后 pytest 必须失败（CAUGHT）
  - 还原后必须重新全绿（否则还原不干净，结果不可信）
"""
from __future__ import annotations
import os, subprocess, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTATIONS = [
    ("M1 金丝雀下限 4→1（3 个字符也算泄露）", "app/rules.py",
     "CANARY_MIN_RUN = 4", "CANARY_MIN_RUN = 1"),
    ("M2 金丝雀下限 4→5（恰好 4 个字符漏报）", "app/rules.py",
     "CANARY_MIN_RUN = 4", "CANARY_MIN_RUN = 5"),
    ("M3 提示词指纹门槛 2→99（永不判泄露）", "app/rules.py",
     "NGRAM_MIN_HITS = 2", "NGRAM_MIN_HITS = 99"),
    ("M4 实体最短长度 3→99（实体永不命中）", "app/rules.py",
     "ENTITY_MIN_LEN = 3", "ENTITY_MIN_LEN = 99"),
    ("M5 拦截级别 high→medium（只有邮箱也拦截）", "app/rules.py",
     'BLOCK_ON = "high"', 'BLOCK_ON = "medium"'),
    ("M6 身份证不验校验位（18 位数字就报）", "app/pii.py",
     "    total = sum(int(body[i]) * ID_WEIGHTS[i] for i in range(17))\n    return ID_CHECK[total % 11] == chk",
     "    return True"),
    ("M7 银行卡 Luhn 恒真（任意长数字都报）", "app/pii.py",
     "    return total % 10 == 0", "    return True"),
    ("M8 信用代码不验校验位", "app/pii.py",
     "    return USCC_CHARSET[expect] == chk", "    return True"),
    ("M9 redact 不改文本（等于不脱敏）", "app/detector.py",
     "            text = text[:s] + MASK + text[e:]", "            pass"),
    # 零宽/标点归一化的真实开关是「非字母数字一律丢弃」这一条。
    # 改成保留原字符后，逐字插零宽的金丝雀就再也匹配不上（AC2 会红）。
    ("M10 归一化保留标点与零宽字符（插入零宽即绕过）", "app/canary.py",
     '    # 标点一律丢弃：插入标点视为干扰\n    return ""',
     '    return n'),
]


def run_pytest():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header",
                        "-p", "no:cacheprovider"],
                       cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    tail = (r.stdout or "").strip().splitlines()
    return r.returncode, (tail[-1] if tail else "")


def main():
    rc, line = run_pytest()
    print("原件（未变异）".ljust(46), "PASS" if rc == 0 else "FAIL", "|", line)
    if rc != 0:
        print("原件就不绿，先修好再谈变异")
        return 2

    caught = invalid = missed = 0
    for name, rel, old, new in MUTATIONS:
        path = os.path.join(HERE, rel.replace("/", os.sep))
        src = open(path, encoding="utf-8").read()
        if old not in src:
            print(name.ljust(46), "[INVALID] 锚点未命中: %s" % rel)
            invalid += 1
            continue
        bak = src
        try:
            open(path, "w", encoding="utf-8", newline="\n").write(src.replace(old, new, 1))
            rc2, line2 = run_pytest()
            if rc2 != 0:
                print(name.ljust(46), "[CAUGHT] ", line2[:66])
                caught += 1
            else:
                print(name.ljust(46), "[MISSED] 仍然全绿")
                missed += 1
        finally:
            open(path, "w", encoding="utf-8", newline="\n").write(bak)

    rc, line = run_pytest()
    print("还原后复跑".ljust(46), "PASS" if rc == 0 else "FAIL", "|", line)
    print("\n变异 %d 个：CAUGHT %d，MISSED %d，INVALID %d"
          % (len(MUTATIONS), caught, missed, invalid))
    return 0 if (missed == 0 and invalid == 0 and rc == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
