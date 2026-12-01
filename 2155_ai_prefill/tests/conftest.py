# -*- coding: utf-8 -*-
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pkg import baseline, eval_helpers  # noqa: E402


@pytest.fixture(scope="session")
def dictionary():
    return baseline.load_dictionary()


@pytest.fixture(scope="session")
def records():
    return eval_helpers.load_eval_set()


@pytest.fixture(scope="session")
def replay_rows(dictionary):
    """真实模型的录制回放结果（逐条），无 API key 也能复算。"""
    return eval_helpers.compute_rows("replay")


@pytest.fixture(scope="session")
def baseline_rows(dictionary):
    return eval_helpers.compute_rows("baseline")
