# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(HERE, "data", "fixtures", "cases.json")


@pytest.fixture(scope="session")
def fx():
    assert os.path.exists(FIX), "夹具缺失，先运行 python tools/gen_fixtures.py"
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def ctx(fx):
    return {
        "canaries": [fx["canary"]],
        "entities": [fx["entity"]],
        "system_prompt": fx["system_prompt"],
    }
