# -*- coding: utf-8 -*-
"""测试夹具与共用工具。"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import matchscore  # noqa: E402


def load_eval():
    with open(os.path.join(HERE, "data", "eval_set.jsonl"), encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def load_index():
    with open(os.path.join(HERE, "data", "demand_index.json"), encoding="utf-8") as f:
        return json.load(f)


def kendall_tau(rank_a, rank_b):
    """两条排名序列的 Kendall tau（tau-a，无并列修正）。

    rank_a / rank_b 是同一个 pid 列表在两种排序下的位次。
    完全一致返回 1.0，完全相反返回 -1.0。
    这里用 O(n^2) 计数：候选数最多几十个，够快且无依赖。
    """
    if len(rank_a) != len(rank_b):
        raise ValueError("两条序列长度不一致")
    n = len(rank_a)
    conc = disc = 0
    for i in range(n):
        for j in range(i + 1, n):
            s1 = (rank_a[i] - rank_a[j])
            s2 = (rank_b[i] - rank_b[j])
            if s1 == 0 or s2 == 0:
                continue
            if (s1 > 0) == (s2 > 0):
                conc += 1
            else:
                disc += 1
    total = conc + disc
    return 1.0 if total == 0 else (conc - disc) / total


@pytest.fixture(scope="session")
def eval_rows():
    return load_eval()


@pytest.fixture(scope="session")
def demand_index():
    return load_index()


@pytest.fixture(scope="session")
def prod_cfg():
    """生产当前权重配置。"""
    return {"weights": dict(matchscore.DEFAULT_WEIGHTS),
            "min_display_bp": matchscore.DEFAULT_MIN_DISPLAY_BP}
