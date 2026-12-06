# -*- coding: utf-8 -*-
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import healthscore  # noqa: E402

DATA = os.path.join(ROOT, "data")
CONFIGS = os.path.join(ROOT, "configs")

PROD_W = {"event": 30, "interaction": 25, "resource": 20,
          "opportunity": 15, "space": 10}


@pytest.fixture
def prod_weights():
    return dict(PROD_W)


def snap(**kw):
    base = {k: None for k in healthscore.SUBITEMS}
    base.update({"company_pid": "cp-t", "snapshot_date": "2026-06-01",
                 "days_since_active": 0})
    base.update(kw)
    return base
