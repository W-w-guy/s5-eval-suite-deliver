# -*- coding: utf-8 -*-
"""cal replay-health：按任意候选权重与生命周期阈值重算历史快照。

★ 本包只做编排：读配置 → 读快照 → 逐行调用 healthscore.replay_row → 写输出。
  标准化、加权、缺失策略、状态判定全部来自 healthscore（生产同一实现），
  这里一行公式都没有——tools/check_no_dup.py 会用 AST 扫出来验证。

退出码：0 成功 / 2 配置非法（如权重之和≠100）/ 3 数据非法 / 4 输出失败
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

import healthscore


def load_weights(path):
    """读 weights.yaml：weights / thresholds / missing_policy。"""
    try:
        import yaml
    except ImportError:                                   # pragma: no cover
        raise SystemExit("需要 PyYAML：pip install pyyaml")
    if not os.path.exists(path):
        raise ConfigError("权重文件不存在：%s" % path)
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ConfigError("权重文件顶层必须是映射")
    weights = raw.get("weights")
    if weights is None:
        raise ConfigError("权重文件缺少 weights 段")
    thresholds = raw.get("thresholds") or {}
    policy = raw.get("missing_policy") or "zero"
    try:
        weights = healthscore.validate_weights(weights)
    except healthscore.HealthError as e:
        raise ConfigError(str(e))
    if policy not in healthscore.MISSING_POLICIES:
        raise ConfigError("missing_policy 只能是 %s（当前 %r）"
                          % ("/".join(healthscore.MISSING_POLICIES), policy))
    merged = dict(healthscore.DEFAULT_THRESHOLDS)
    merged.update(thresholds)
    return {"weights": weights, "thresholds": merged,
            "missing_policy": policy, "source": os.path.abspath(path)}


class ConfigError(Exception):
    pass


class DataError(Exception):
    pass


def iter_snapshots(spec):
    """--snapshots 支持：*.jsonl / *.csv / sqlite://<path>#<table>。"""
    if spec.startswith("sqlite://"):
        yield from _iter_sqlite(spec)
        return
    if not os.path.exists(spec):
        raise DataError("快照文件不存在：%s" % spec)
    if spec.endswith(".csv"):
        with open(spec, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                yield _coerce(row)
        return
    with open(spec, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as e:
                raise DataError("第 %d 行不是合法 JSON：%s" % (lineno, e))


def _iter_sqlite(spec):
    import sqlite3
    body = spec[len("sqlite://"):]
    if "#" not in body:
        raise DataError("sqlite 规格要写成 sqlite://<path>#<table>")
    path, table = body.split("#", 1)
    if not os.path.exists(path):
        raise DataError("sqlite 文件不存在：%s" % path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute('SELECT * FROM "%s"' % table)
        for row in cur:
            yield {k: row[k] for k in row.keys()}
    finally:
        conn.close()


def _coerce(row):
    """CSV 里全是字符串：数字列还原成 int，空串还原成 None。"""
    out = dict(row)
    for k in healthscore.SUBITEMS + ("days_since_active", "health_score"):
        if k in out and isinstance(out[k], str):
            v = out[k].strip()
            if v == "" or v.lower() in ("none", "null"):
                out[k] = None
            elif v.lstrip("-").isdigit():
                out[k] = int(v)
    return out


def replay(rows, cfg, limit=None):
    """逐行重算，产出输出记录。"""
    n = 0
    for snap in rows:
        if not isinstance(snap, dict):
            raise DataError("快照行必须是对象")
        for key in ("company_pid", "snapshot_date"):
            if key not in snap:
                raise DataError("快照缺少 %s" % key)
        try:
            rec = healthscore.replay_row(snap, cfg["weights"],
                                         cfg["missing_policy"], cfg["thresholds"])
        except healthscore.HealthError as e:
            raise DataError("company_pid=%s：%s" % (snap.get("company_pid"), e))
        yield rec
        n += 1
        if limit and n >= limit:
            return


def write_out(records, path):
    """写 parquet（需 pyarrow）；.csv / .jsonl 为零依赖回退。"""
    cols = (["company_pid", "snapshot_date", "score", "state", "engine_version"]
            + ["contrib_" + k for k in healthscore.SUBITEMS]
            + ["norm_" + k for k in healthscore.SUBITEMS])
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)

    if path.endswith(".parquet"):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            raise OutputError("写 parquet 需要 pyarrow：pip install pyarrow；"
                              "或把 --out 改成 .csv / .jsonl")
        rows = list(records)
        table = pa.Table.from_pylist(rows)
        meta = {b"healthscore_version": healthscore.VERSION.encode(),
                b"generator": b"cal replay-health"}
        table = table.replace_schema_metadata(meta)
        pq.write_table(table, path, compression="snappy")
        return len(rows)

    if path.endswith(".csv"):
        n = 0
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in records:
                w.writerow(r)
                n += 1
        return n

    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    return n


class OutputError(Exception):
    pass


def cmd_replay_health(argv):
    ap = argparse.ArgumentParser(prog="cal replay-health",
                                 description="按候选权重回放历史快照的健康分")
    ap.add_argument("--weights", required=True, help="weights.yaml 路径")
    ap.add_argument("--snapshots", required=True, help="快照 jsonl/csv 路径，或 sqlite://<path>#<table>")
    ap.add_argument("--out", required=True, help="输出路径（.parquet / .csv / .jsonl）")
    ap.add_argument("--limit", type=int, default=None, help="只算前 N 行（调试用）")
    a = ap.parse_args(argv)

    try:
        cfg = load_weights(a.weights)
    except ConfigError as e:
        print("配置错误：%s" % e, file=sys.stderr)
        return 2
    try:
        n = write_out(replay(iter_snapshots(a.snapshots), cfg, a.limit), a.out)
    except DataError as e:
        print("数据错误：%s" % e, file=sys.stderr)
        return 3
    except OutputError as e:
        print("输出错误：%s" % e, file=sys.stderr)
        return 4
    print("重算完成：%d 行 → %s" % (n, a.out))
    print("engine_version=%s  weights=%s  missing_policy=%s  thresholds=%s" % (
        healthscore.VERSION,
        "/".join(str(cfg["weights"][k]) for k in healthscore.SUBITEMS),
        cfg["missing_policy"],
        "active_min=%d,silent_max=%d,silent_days=%d" % (
            cfg["thresholds"]["active_min"], cfg["thresholds"]["silent_max"],
            cfg["thresholds"]["silent_days"])))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print("用法：cal replay-health --weights <weights.yaml> --snapshots <路径> --out <parquet>")
        return 0
    if argv[0] != "replay-health":
        print("未知子命令：%s（仅支持 replay-health）" % argv[0], file=sys.stderr)
        return 2
    return cmd_replay_health(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
