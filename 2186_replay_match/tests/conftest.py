# -*- coding: utf-8 -*-
"""测试共用夹具。"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cal import scoring, weights as W   # noqa: E402

DATA = os.path.join(ROOT, "data")


@pytest.fixture(scope="session")
def cards():
    with open(os.path.join(DATA, "eval_cards_100.jsonl"), encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


@pytest.fixture(scope="session")
def dataset(cards):
    return {"cards": cards}


@pytest.fixture(scope="session")
def sample_cfg():
    return W.load(os.path.join(ROOT, "configs", "match_weights.sample.yaml"))


@pytest.fixture(scope="session")
def prod_weights():
    return dict(scoring.PRODUCTION_WEIGHTS)
