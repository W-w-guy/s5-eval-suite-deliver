# -*- coding: utf-8 -*-
"""一键复跑：四条 AC + 持久层 + 迁移双向性 + 配置驱动 + 变异 + PII + 打包幂等。

用法：
    python verify.py                 离线档：内存 SQLite，需要 PostgreSQL 的用例不参与
    python verify.py --require-pg    交付档：必须连真 PostgreSQL，缺环境直接判 FAIL

环境变量 DATABASE_URL 指向 PostgreSQL 时自动进入交付档。
判据：分项之和必须等于全量；SKIPPED 必须为 0（「没跑」不能算「跑过」）。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PASS = FAIL = SKIP = 0

ARGV = sys.argv[1:]
REQUIRE_PG = "--require-pg" in ARGV
DB_URL = os.environ.get("DATABASE_URL") or os.environ.get("OPP_DATABASE_URL") or ""
EXPECT_DB = "postgresql" if DB_URL else "sqlite"
os.environ["EXPECT_DB_DIALECT"] = EXPECT_DB


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s  %s" % (name, detail))
    else:
        FAIL += 1
        print("[FAIL] %s  %s" % (name, detail))


def run(args, timeout=1800):
    env = dict(os.environ)
    env["EXPECT_DB_DIALECT"] = EXPECT_DB
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(args, cwd=HERE, capture_output=True, text=True, env=env,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def count_passed(out):
    return len(re.findall(r"\bPASSED\b", out))


def pytest_files(files):
    args = [PY, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
            "-o", "addopts="] + files
    rc, out = run(args)
    return rc, out, count_passed(out)


def main():
    global SKIP
    rc_ok = True
    total = 0

    # ---- 持久层取证：直接查库，与 ORM 声明走两条独立路径 ----
    if REQUIRE_PG and not DB_URL:
        rec(False, "持久层：要求真 PostgreSQL 但未设置 DATABASE_URL",
            "EXPECT_DB=%s" % EXPECT_DB)
    elif EXPECT_DB == "postgresql":
        rc, out = run([PY, "tools/pg_evidence.py"])
        m = re.search(r"SERVER_VERSION=(\d+)\.(\d+)", out)
        rec(bool(m) and m.group(1) == "16", "PostgreSQL 16 已连接",
            "server_version=%s.%s" % (m.group(1), m.group(2)) if m else "解析失败")
        m = re.search(r"ALEMBIC_VERSION=([^\s]+)", out)
        rec(bool(m) and m.group(1) == "0001_initial", "建表权归 Alembic",
            "alembic_version=%s" % (m.group(1) if m else "缺失"))
        for line in out.splitlines():
            if line.startswith("COLUMN "):
                rec(True, "列类型", line[7:])
        m = re.search(r"NATIVE_OK=(\d+)/(\d+)", out)
        rec(bool(m) and m.group(1) == m.group(2),
            "原生 uuid / timestamptz 全数到位",
            "%s/%s" % m.groups() if m else "解析失败")
        m = re.search(r"DOWNGRADE_DROPPED=(\d+)", out)
        rec(bool(m) and m.group(1) == "4", "downgrade 删净全部业务表",
            "dropped=%s" % (m.group(1) if m else "缺失"))
        m = re.search(r"REUPGRADE_OK=([^\s]+)", out)
        rec(bool(m) and m.group(1) == "yes", "降级后可再升级",
            "reupgrade=%s" % (m.group(1) if m else "缺失"))
    else:
        SKIP += 1
        print("[SKIP] 持久层（离线档：未设置 DATABASE_URL，仅跑内存 SQLite）")

    # 先证明检测器本身有效，再看扫描结果——否则 hits=0 可能只是正则写错恒不命中
    rc, out = run([PY, "tools/selftest_pii.py"])
    m = re.search(r"SELFTEST\s+(\d+)/(\d+) 命中 \| 误报 (\d+)", out)
    rec(bool(m) and m.group(1) == m.group(2) and m.group(3) == "0",
        "PII 检测器自测（每条模式各命中一条样例）",
        "命中 %s/%s 误报 %s" % m.groups() if m else "解析失败")

    rc, out = run([PY, "tools/pii_scan.py"])
    m = re.search(r"scanned=(\d+)\s+hits=(\d+)", out)
    rec(bool(m) and m.group(2) == "0", "包内无真实个人信息/客户名称",
        "scanned=%s hits=%s" % (m.group(1), m.group(2)) if m else "解析失败")

    rc, out = run([PY, "tools/mutate.py"], timeout=3000)
    m = re.search(r"CAUGHT (\d+) / MISSED (\d+) / INVALID (\d+)", out)
    rec(bool(m) and m.group(2) == "0" and m.group(3) == "0", "变异自测",
        "CAUGHT %s / MISSED %s / INVALID %s" % m.groups() if m else "解析失败")

    all_rc, all_out, all_n = pytest_files([])
    total = all_n
    rec(all_rc == 0 and all_n > 0, "全量测试", "%d passed" % all_n)
    sk = len(re.findall(r"\bskipped\b", all_out))
    rec(sk == 0, "无跳过用例", "SKIPPED=%d" % sk)

    parts = {}
    for name, f, ac in [
        ("持久层/迁移双向", "tests/test_ac0_persistence.py", "AC0"),
        ("权限矩阵/非法跳转 409", "tests/test_ac1_illegal_matrix.py", "AC1"),
        ("意愿未齐 422", "tests/test_ac2_willingness.py", "AC2"),
        ("回退 403 / 90 天重开", "tests/test_ac3_revert_reopen.py", "AC3"),
        ("六阶段配置同引擎", "tests/test_ac4_alt_config.py", "AC4"),
        ("upgrade/downgrade", "tests/test_ac5_migration.py", "AC5"),
    ]:
        rc2, out2, n2 = pytest_files([f])
        parts[ac] = n2
        rec(rc2 == 0 and n2 > 0, "%s %s" % (ac, name), "%d passed" % n2)

    s = sum(parts.values())
    rec(s == total, "分项之和 == 全量", "%s = %d / 全量 %d" % (
        " + ".join(str(v) for v in parts.values()), s, total))

    # 矩阵格数可核对
    sys.path.insert(0, HERE)
    from opp_engine import Engine
    from app import service
    cells = 0
    for cn in ("matchmaking", "procurement_demo"):
        cfg = service.load_config(cn)
        cells += len(cfg.stages) ** 2
    rec(cells == 72, "配置矩阵格数可核对", "CELLS=%d=6×6×2" % cells)

    cfg = service.load_config("matchmaking")
    rec(len(cfg.stages) == 6 and cfg.reopen_days == 90, "撮合配置六阶段",
        "stages=%d reopen_days=%d" % (len(cfg.stages), cfg.reopen_days))
    demo = service.load_config("procurement_demo")
    rec(len(demo.stages) == 6 and demo.reopen_days == 30, "虚构配置六阶段",
        "stages=%d reopen_days=%d" % (len(demo.stages), demo.reopen_days))

    # 打包幂等
    rc, out = run([PY, "tools/make_zip.py"], timeout=600)
    m = re.search(r"zip sha256 = ([0-9a-f]{64})", out)
    first = m.group(1) if m else None
    rc2, out2 = run([PY, "tools/make_zip.py"], timeout=600)
    m2 = re.search(r"zip sha256 = ([0-9a-f]{64})", out2)
    second = m2.group(1) if m2 else None
    rec(bool(first) and first == second, "打包幂等（连打两次同 sha256）",
        "两次一致" if first == second else "%s vs %s" % (first, second))

    print("\nSUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）" % (PASS, PASS + FAIL, SKIP))
    if REQUIRE_PG and SKIP:
        print("交付档（--require-pg）不允许 SKIP：有 %d 项没真跑" % SKIP)
        return 1
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
