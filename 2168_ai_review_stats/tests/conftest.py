# -*- coding: utf-8 -*-
import json
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import db, stats_daily  # noqa: E402
from app.api import make_app  # noqa: E402

DATA = os.path.join(ROOT, "data")


def load_drafts():
    with open(os.path.join(DATA, "drafts.jsonl"), encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def load_handcalc():
    with open(os.path.join(DATA, "handcalc.json"), encoding="utf-8") as f:
        return json.load(f)


def seed(session=None):
    own = session is None
    s = session or db.get_session()
    try:
        for d in load_drafts():
            s.add(db.ReviewDraft(**d))
        s.commit()
        stats_daily.run_daily(s)
    finally:
        if own:
            s.close()


@pytest.fixture(scope="session")
def client():
    app = make_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _fresh():
    db.reset_schema()
    seed()
    yield
