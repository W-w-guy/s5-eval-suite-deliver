# -*- coding: utf-8 -*-
"""生产匹配模块的打分实现（本单唯一真相源）。

★ 为什么公式放在这里而不是 cal/：
  工单要求「打分函数直接引用匹配模块的同一实现，并把其版本号写入输出，不复制代码」。
  所以 cal/ 只做编排（读参数、循环、排序、写文件），一行公式都不写；
  公式全部在本模块，cal/cli.py 通过 matchscore.compute() 调用。
  tools/check_no_dup.py 用 AST 扫描 cal/ 下每个文件，禁止出现「乘权重」形态的
  二元乘法、禁止把 100 当除数、禁止权重累乘 —— 并先用一份违规样例自证检查器有效。

★ 为什么用整数而不是浮点：
  权重的步长是 0.05、合计 1，用整数百分比表示（0..50，合计 100）可以精确表达，
  不会出现 0.1+0.2 != 0.3 这类误差。得分也用整数基点（0..10000）：
  score_bp = Σ(w_pct_i × feature_i)，feature_i ∈ [0,100]，w_pct 合计 100，
  所以 score_bp 最大正好 10000。整数比较天然可复现，排序结果不会因平台而变。

★ 排序规则（与生产一致）：
  得分降序；得分相同时按 candidate_pid 升序 —— 保证结果确定，
  同一份输入在任何机器上重放都得到同一个 rank 序列。
"""
from __future__ import annotations

VERSION = "2.3.1"          # 生产匹配模块版本号，会写进输出每一行

SCORE_BP_MAX = 10000

# 特征分项：权重以整数百分比表示，合计必须为 100（即合计为 1）
FEATURES = ("industry", "region", "scale", "intent", "history")

# 生产当前权重（整数百分比，合计 100）
DEFAULT_WEIGHTS = {
    "industry": 30,
    "region": 20,
    "scale": 15,
    "intent": 25,
    "history": 10,
}

# 匹配模块使用的过滤阈值（最低展示分，整数基点）
DEFAULT_MIN_DISPLAY_BP = 4000

WEIGHT_MIN_PCT = 0
WEIGHT_MAX_PCT = 50         # 单项不超过 0.5
WEIGHT_STEP_PCT = 5         # 步长 0.05


class MatchError(ValueError):
    """配置或数据非法。"""


def compute(features: dict, weights: dict | None = None) -> int:
    """算一个候选的得分（整数基点，0..10000）。

    features 是各特征分项的原始值（0..100 的整数）。
    """
    w = DEFAULT_WEIGHTS if weights is None else weights
    total = 0
    for k in FEATURES:
        fv = features.get(k)
        if fv is None:
            raise MatchError("缺少特征分项：%s" % k)
        if not isinstance(fv, int) or isinstance(fv, bool):
            raise MatchError("特征分项必须是整数：%s=%r" % (k, fv))
        if fv < 0 or fv > 100:
            raise MatchError("特征分项必须在 0..100：%s=%d" % (k, fv))
        total += w[k] * fv          # w 是百分数，fv 是 0..100 → 积最大 50*100
    return total                    # 上限 = Σw × 100 = 10000


def sort_key(candidate_pid: str, score_bp: int):
    """排序键：得分降序、同分按 candidate_pid 升序。

    用元组 (-score, pid) 排序即得该语义；单列成函数便于测试与复用，
    避免各处各写一遍导致 tie-break 规则漂移。
    """
    return (-score_bp, candidate_pid)


def rank_candidates(rows, weights=None, min_display_bp=None):
    """给一组候选打分行排序，返回带 rank 与阈值标记的行。

    rows: [{"demand_pid":..., "candidate_pid":..., "features": {...}}, ...]（同一张需求卡）
    """
    md = DEFAULT_MIN_DISPLAY_BP if min_display_bp is None else min_display_bp
    scored = [(r["candidate_pid"], compute(r["features"], weights)) for r in rows]
    scored.sort(key=lambda t: sort_key(t[0], t[1]))
    out = []
    for i, (cid, sbp) in enumerate(scored, 1):
        out.append({"candidate_pid": cid, "score_bp": sbp, "rank": i,
                    "above_min_display": sbp >= md})
    return out

def validate_weights(weights) -> dict:
    """校验权重配置，返回规范化后的整数百分比字典。

    规则（工单原文）：每个特征分项权重 0–0.5、步长 0.05、合计为 1；
    换算成整数百分比就是 0–50、步长 5、合计 100。
    不合规一律抛 MatchError —— CLI 捕获后以退出码 2 退出，不产出任何结果文件。
    """
    if not isinstance(weights, dict):
        raise MatchError("weights 必须是映射")
    unknown = [k for k in weights if k not in FEATURES]
    if unknown:
        raise MatchError("未知特征分项：%s（允许 %s）"
                         % ("、".join(sorted(unknown)), "、".join(FEATURES)))
    missing = [k for k in FEATURES if k not in weights]
    if missing:
        raise MatchError("缺少特征分项：%s" % "、".join(missing))
    out = {}
    for k in FEATURES:
        v = weights[k]
        if isinstance(v, bool) or not isinstance(v, int):
            raise MatchError("%s 的权重必须是整数百分比（0–50），收到 %r" % (k, v))
        if v < WEIGHT_MIN_PCT or v > WEIGHT_MAX_PCT:
            raise MatchError("%s 的权重必须在 0–50 之间（即 0–0.5），当前 %d" % (k, v))
        if v % WEIGHT_STEP_PCT != 0:
            raise MatchError("%s 的权重必须是 %d 的整数倍（步长 0.05），当前 %d"
                             % (k, WEIGHT_STEP_PCT, v))
        out[k] = v
    total = sum(out.values())
    if total != 100:
        raise MatchError("权重合计必须为 100（即合计为 1），当前 %d（%s）"
                         % (total, "、".join("%s=%d" % (k, out[k]) for k in FEATURES)))
    return out


def validate_min_display(bp) -> int:
    if isinstance(bp, bool) or not isinstance(bp, int):
        raise MatchError("min_display_bp 必须是整数基点，收到 %r" % (bp,))
    if bp < 0 or bp > SCORE_BP_MAX:
        raise MatchError("min_display_bp 必须在 0..%d，当前 %d" % (SCORE_BP_MAX, bp))
    return bp


def parse_simple_yaml(text: str) -> dict:
    """极简 YAML 子集解析（零依赖）。

    只支持本单配置用到的形态：两层映射 + 整数/浮点标量 + # 注释。
    买家装了 PyYAML 时 CLI 会优先用它；没装就走这里，保证零依赖可跑。
    复杂 YAML（锚点、多文档、列表嵌套）一律不支持，遇到就抛错而不是猜。
    """
    root, cur = {}, None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line.startswith(("  ", "\t")):
            if cur is None:
                raise MatchError("缩进块缺少父键：%r" % raw)
            k, _, v = line.strip().partition(":")
            if not _:
                raise MatchError("无法解析：%r" % raw)
            root[cur][k.strip()] = _scalar(v.strip())
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise MatchError("无法解析：%r" % raw)
        k, v = k.strip(), v.strip()
        if v == "":
            root[k] = {}
            cur = k
        else:
            root[k] = _scalar(v)
            cur = None
    return root


def _scalar(v):
    if v == "" or v.lower() in ("null", "~"):
        return None
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v.strip('"\'')
