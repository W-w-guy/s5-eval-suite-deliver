# -*- coding: utf-8 -*-
"""cal replay-match：按任意候选权重重算每张需求卡的候选得分与排序。

★ 本包只做编排：读配置 → 读评估集 → 逐卡调用 matchscore.rank_candidates → 写输出。
  打分、过滤阈值、排序（含同分按 candidate_pid 升序）全部来自 matchscore
  （生产同一实现），这里一行公式都没有 —— tools/check_no_dup.py 用 AST 扫出来验证。

★ 为什么排序也放在 matchscore：
  工单要求「排序规则与生产一致」，若 CLI 自己再写一遍排序，两条路径迟早漂移，
  而同分 tie-break 恰恰是 AC3 要验的那一条。单一真相源才能保证重放结果确定。

退出码：0 成功 / 2 配置非法（如权重合计≠100、单项>0.5）/ 3 数据非法 / 4 输出失败
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

import matchscore


class ConfigError(Exception):
    pass


class DataError(Exception):
    pass


def load_weights(path):
    """读 match_weights.yaml：weights / min_display_bp。"""
    if not os.path.exists(path):
        raise ConfigError("权重文件不存在：%s" % path)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    raw = None
    try:
        import yaml                                    # 装了就用官方库
        raw = yaml.safe_load(text) or {}
    except ImportError:
        raw = matchscore.parse_simple_yaml(text)       # 没装走内置子集解析
    except Exception as e:
        raise ConfigError("YAML 解析失败：%s" % e)
    if not isinstance(raw, dict):
        raise ConfigError("权重文件顶层必须是映射")
    if "weights" not in raw:
        raise ConfigError("权重文件缺少 weights 段")
    try:
        weights = matchscore.validate_weights(raw["weights"])
    except matchscore.MatchError as e:
        raise ConfigError(str(e))
    md = raw.get("min_display_bp", matchscore.DEFAULT_MIN_DISPLAY_BP)
    try:
        md = matchscore.validate_min_display(md)
    except matchscore.MatchError as e:
        raise ConfigError(str(e))
    return {"weights": weights, "min_display_bp": md,
            "source": os.path.abspath(path)}


def iter_eval(spec):
    """读评估集。支持 *.jsonl 与 *.csv。每行是一对（需求卡, 候选）。"""
    if not os.path.exists(spec):
        raise DataError("评估集不存在：%s" % spec)
    if spec.endswith(".csv"):
        with open(spec, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                yield _coerce_row(row)
        return
    with open(spec, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield _coerce_row(json.loads(line))
            except json.JSONDecodeError as e:
                raise DataError("第 %d 行不是合法 JSON：%s" % (lineno, e))


def _coerce_row(r):
    if not isinstance(r, dict) or "demand_pid" not in r or "candidate_pid" not in r:
        raise DataError("每行必须含 demand_pid 与 candidate_pid：%r" % (r,))
    feats = r.get("features")
    if not isinstance(feats, dict):
        raise DataError("%s/%s 的 features 必须是映射"
                        % (r.get("demand_pid"), r.get("candidate_pid")))
    return {"demand_pid": str(r["demand_pid"]),
            "candidate_pid": str(r["candidate_pid"]),
            "features": feats}


def group_by_demand(rows):
    """按需求卡分组，保持首次出现的顺序（输出可复现）。"""
    groups = {}
    order = []
    for r in rows:
        k = r["demand_pid"]
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(r)
    return [(k, groups[k]) for k in order]


def replay(rows, cfg):
    """重放：返回按卡展开的明细行。"""
    out = []
    for demand_pid, pairs in group_by_demand(rows):
        ranked = matchscore.rank_candidates(
            pairs, weights=cfg["weights"], min_display_bp=cfg["min_display_bp"])
        for item in ranked:
            out.append({
                "demand_pid": demand_pid,
                "candidate_pid": item["candidate_pid"],
                "score_bp": item["score_bp"],
                "rank": item["rank"],
                "above_min_display": item["above_min_display"],
                "match_version": matchscore.VERSION,
            })
    return out


COLUMNS = ["demand_pid", "candidate_pid", "score_bp", "rank",
           "above_min_display", "match_version"]


def write_output(rows, path):
    """写 .parquet（需 pyarrow）/ .csv / .jsonl（后两者零依赖）。"""
    ext = os.path.splitext(path)[1].lower()
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    if ext == ".parquet":
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            raise ConfigError("写 parquet 需要 pyarrow：pip install pyarrow，"
                              "或改用 --out 输出 .csv / .jsonl（零依赖）")
        table = pa.Table.from_pylist(rows)
        pq.write_table(table, path)
        return len(rows)
    if ext == ".csv":
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        return len(rows)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cal replay-match")
    ap.add_argument("--weights", required=True, help="match_weights.yaml")
    ap.add_argument("--eval", required=True, help="评估集（.jsonl 或 .csv）")
    ap.add_argument("--out", required=True, help="输出文件（.parquet/.csv/.jsonl）")
    a = ap.parse_args(argv)
    try:
        cfg = load_weights(a.weights)
        rows = list(iter_eval(a.eval))
        if not rows:
            raise DataError("评估集为空")
        replayed = replay(rows, cfg)
        n = write_output(replayed, a.out)
    except ConfigError as e:
        sys.stderr.write("[CONFIG_ERROR] %s\n" % e)
        return 2
    except DataError as e:
        sys.stderr.write("[DATA_ERROR] %s\n" % e)
        return 3
    except OSError as e:
        sys.stderr.write("[OUTPUT_ERROR] %s\n" % e)
        return 4
    sys.stdout.write("replayed %d rows  match_version=%s  out=%s\n"
                     % (n, matchscore.VERSION, a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
