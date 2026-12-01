# -*- coding: utf-8 -*-
"""cal 命令行入口。

工单点名的调用形式：
    cal replay-match --weights <match_weights.yaml> --eval <评估集> --out <parquet>

退出码约定（工单 AC2 要求「报错退出」）：
    0  成功
    2  权重配置不合法（越界 / 步长 / 合计不为 1）
    3  评估集读不到或格式不对
    4  一致性校验未通过（tau < 1，仅在 --check 时启用）
参数错误由 argparse 用退出码 2，与「权重不合法」同为 2——
但 stderr 文案会明确区分是哪种，脚本按文案判而不是只看码。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _HERE not in sys.path:            # 支持 python -m cal.cli 与直接跑两种入口
    sys.path.insert(0, _HERE)

from cal import replay, scoring, weights as W   # noqa: E402

EXIT_OK = 0
EXIT_BAD_WEIGHTS = 2
EXIT_BAD_DATASET = 3
EXIT_INCONSISTENT = 4


def load_dataset(path: str):
    """支持两种评估集格式：
      - JSONL，每行一张卡（含 matches 与 production_rank）
      - 目录，内含 eval_cards_100.jsonl
      - JSON，顶层是 {"cards": [...]}
    """
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if os.path.isdir(path):
        cand = os.path.join(path, "eval_cards_100.jsonl")
        if not os.path.exists(cand):
            raise FileNotFoundError(cand)
        path = cand
    # 格式判定不能只看首字符：JSONL 的每行也以 { 开头。
    # 正确做法是「整文件能否被 json.loads 解析成单个对象」——
    # 能，就是 JSON；抛 Extra data，就是 JSONL。
    with open(path, encoding="utf-8") as f:
        text = f.read()
    stripped = text.lstrip()
    if not stripped:
        raise ValueError("评估集是空文件")
    if stripped[0] in "{[":
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            raw = None          # 解析不了就是 JSONL
        if raw is not None:
            if isinstance(raw, dict) and "cards" in raw:
                return {"cards": raw["cards"]}
            if isinstance(raw, list):
                return {"cards": raw}
            raise ValueError('JSON 格式评估集必须是 {"cards": [...]}')
    cards = [json.loads(l) for l in text.splitlines() if l.strip()]
    return {"cards": cards}


def cmd_replay_match(args) -> int:
    # 1) 权重：任何一条不合法都非零退出
    try:
        cfg = W.load(args.weights)
    except W.WeightError as e:
        print("[权重不合法] %s: %s" % (e.code, e.message), file=sys.stderr)
        if e.detail:
            print("  详情: %s" % json.dumps(e.detail, ensure_ascii=False), file=sys.stderr)
        return EXIT_BAD_WEIGHTS

    # 2) 评估集
    try:
        ds = load_dataset(args.eval)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        print("[评估集不可用] %r" % (e,), file=sys.stderr)
        return EXIT_BAD_DATASET
    if not ds.get("cards"):
        print("[评估集不可用] 没有任何需求卡", file=sys.stderr)
        return EXIT_BAD_DATASET

    # 3) 重放并写 parquet
    rows = replay.replay_all(ds, cfg["weights"], cfg["threshold"])
    n = replay.write_parquet(rows, args.out)
    cards = len(ds["cards"])
    pairs = len(rows)
    print("重放完成：%d 张需求卡，%d 对候选 → %s" % (cards, pairs, args.out))
    print("  权重指纹 %s  合计 %.6f  阈值 %.2f  匹配模块 %s"
          % (scoring.weights_fingerprint(cfg["weights"]),
             sum(cfg["weights"][f] for f in scoring.FACTORS),
             cfg["threshold"], scoring.MATCH_MODULE_VERSION))

    # 4) 可选：一致性校验（与 production_rank 比 Kendall tau）
    if args.check:
        res = replay.check_consistency(ds, cfg["weights"], cfg["threshold"])
        print("一致性：%d 张卡，min Kendall tau = %.6f，全部一致 = %s"
              % (res["count"], res["min_tau"], res["all_identical"]))
        if args.report:
            with open(args.report, "w", encoding="utf-8", newline="\n") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
            print("  逐卡明细 → %s" % args.report)
        if not res["all_identical"]:
            print("[不一致] 有 %d 张卡的重放排序与 production_rank 不同"
                  % sum(1 for c in res["cards"] if not c["identical"]), file=sys.stderr)
            return EXIT_INCONSISTENT
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cal", description="匹配分离线工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    rp = sub.add_parser("replay-match", help="按权重重算候选得分与排序")
    rp.add_argument("--weights", required=True, help="match_weights.yaml 路径")
    rp.add_argument("--eval", required=True, dest="eval", help="评估集（jsonl / 目录 / json）")
    rp.add_argument("--out", required=True, help="输出 parquet 路径")
    rp.add_argument("--check", action="store_true",
                    help="重放后与 production_rank 比 Kendall tau")
    rp.add_argument("--report", default=None, help="把逐卡一致性明细写到此 JSON")
    rp.set_defaults(func=cmd_replay_match)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
