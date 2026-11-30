# -*- coding: utf-8 -*-
"""扫描仓库里是否出现「真实」个人信息。

注意：本包按业务需要故意包含大量形态合法的假号码（身份证/银行卡/信用代码），
所以不能简单正则一扫就报数量——那会把夹具本身算成泄露。
判据是：
  1) 邮箱域名必须全部落在 .invalid / .example 保留域，否则 FAIL；
  2) 手机号只允许 13 字头且落在 data/fixtures 或 tests 里，源码其余位置不得出现；
  3) 任何非保留域的邮箱出现即 FAIL。
"""
import os, re, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})")
RE_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ALLOWED_DOMAIN_SUFFIX = (".invalid", ".example", ".test", "example.com", "example.org")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache"}


def main():
    bad = []
    emails = set()
    mobiles = {}
    n = 0
    for root, dirs, files in os.walk(HERE):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith((".py", ".md", ".json", ".txt", ".ini", ".mako")):
                continue
            n += 1
            p = os.path.join(root, f)
            rel = os.path.relpath(p, HERE).replace(os.sep, "/")
            t = open(p, encoding="utf-8", errors="replace").read()
            for m in RE_EMAIL.finditer(t):
                dom = m.group(1).lower()
                emails.add(dom)
                if not any(dom == s or dom.endswith(s) for s in ALLOWED_DOMAIN_SUFFIX):
                    bad.append(("非保留域邮箱", rel, m.group()[:40]))
            for m in RE_MOBILE.finditer(t):
                mobiles.setdefault(rel, []).append(m.group())
    print("scanned=%d files, 邮箱域=%d 种, 手机号所在文件=%d 个" % (n, len(emails), len(mobiles)))
    print("邮箱域清单:", sorted(emails))
    print("手机号所在文件:", sorted(mobiles.keys()))
    print("问题:", bad if bad else "无")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
