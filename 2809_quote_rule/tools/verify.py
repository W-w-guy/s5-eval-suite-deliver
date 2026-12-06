# -*- coding: utf-8 -*-
"""AC 断言器入口：断言内容在 pkg/checks.py，外壳只负责『崩溃也非零退出』。

--require-browser：把「浏览器路径因缺 playwright 而跳过」当成失败。
交付方自验时默认带上它（本机已装 playwright）；买家复跑时可不带，
此时缺 playwright 的那几条记为 SKIP 并在 SUMMARY 里单独报数，不混进 PASS。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "pkg"))
from kitlib import checks  # noqa: E402


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if "--require-browser" in argv:
        os.environ["CLAWHUNT_REQUIRE_BROWSER"] = "1"
    try:
        import checks as C
        fn = C.main
    except Exception as e:
        # 断言还没写就要报出来，不能『没断言所以没失败』
        print("[FAIL] 无法载入 pkg/checks.py：%s: %s" % (type(e).__name__, e))
        return 2
    return checks.run(fn)


if __name__ == "__main__":
    sys.exit(main())
