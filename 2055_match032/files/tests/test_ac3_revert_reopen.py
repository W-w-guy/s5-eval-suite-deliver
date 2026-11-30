# -*- coding: utf-8 -*-
"""AC3：非主管回退 403；超过 90 天的搁置商机无法重新打开。"""
from datetime import datetime, timedelta, timezone

from tests.conftest import EMP, SUP, both_willing, new_opp, set_stage


def _to_meeting(client):
    pid = new_opp(client)
    both_willing(client, pid)
    assert client.post("/api/opps/%s/advance" % pid, headers=EMP,
                       json={"to_stage": "meeting"}).status_code == 200
    return pid


def test_employee_revert_is_403(client):
    pid = _to_meeting(client)
    r = client.post("/api/opps/%s/revert" % pid, headers=EMP, json={"reason": "客户反悔"})
    assert r.status_code == 403
    assert r.json()["code"] == "FORBIDDEN_REVERT"
    assert client.get("/api/opps/%s" % pid, headers=EMP).json()["data"]["stage"] == "meeting"


def test_supervisor_revert_requires_reason(client):
    pid = _to_meeting(client)
    r = client.post("/api/opps/%s/revert" % pid, headers=SUP, json={})
    assert r.status_code == 422
    assert r.json()["code"] == "REASON_REQUIRED"


def test_supervisor_revert_one_step_only(client):
    pid = _to_meeting(client)
    r = client.post("/api/opps/%s/revert" % pid, headers=SUP,
                    json={"reason": "意愿其实是口头说的"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["stage"] == "follow_up"
    hist = r.json()["data"]["history"]
    assert [h["stage"] for h in hist] == ["follow_up", "meeting", "follow_up"]
    assert hist[-1]["action"] == "revert"


def test_no_previous_stage_when_at_entry(client):
    pid = new_opp(client)
    r = client.post("/api/opps/%s/revert" % pid, headers=SUP, json={"reason": "x"})
    assert r.status_code == 409
    assert r.json()["code"] == "NO_PREVIOUS_STAGE"


def test_hold_requires_reason(client):
    pid = _to_meeting(client)
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "on_hold"})
    assert r.status_code == 422
    assert r.json()["code"] == "REASON_REQUIRED"
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP,
                    json={"to_stage": "on_hold", "reason": "客户预算冻结"})
    assert r.status_code == 200
    assert r.json()["data"]["stage"] == "on_hold"
    assert r.json()["data"]["held_at"]


def _hold_with_age(client, days):
    pid = _to_meeting(client)
    client.post("/api/opps/%s/advance" % pid, headers=EMP,
                json={"to_stage": "on_hold", "reason": "客户预算冻结"})
    held = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat()
    set_stage(pid, "on_hold", held_at=held)
    return pid


def test_reopen_within_90_days_ok(client):
    pid = _hold_with_age(client, 89)
    r = client.post("/api/opps/%s/reopen" % pid, headers=EMP, json={})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["stage"] == "follow_up"
    assert r.json()["data"]["held_at"] is None


def test_reopen_exactly_90_days_still_ok(client):
    pid = _hold_with_age(client, 90)
    r = client.post("/api/opps/%s/reopen" % pid, headers=EMP, json={})
    assert r.status_code == 200, r.text


def test_reopen_after_90_days_is_409(client):
    pid = _hold_with_age(client, 91)
    r = client.post("/api/opps/%s/reopen" % pid, headers=EMP, json={})
    assert r.status_code == 409
    assert r.json()["code"] == "REOPEN_WINDOW_EXPIRED"
    assert r.json()["detail"]["limit"] == 90
    assert client.get("/api/opps/%s" % pid, headers=EMP).json()["data"]["stage"] == "on_hold"


def test_reopen_on_non_hold_stage_is_409(client):
    pid = _to_meeting(client)
    r = client.post("/api/opps/%s/reopen" % pid, headers=EMP, json={})
    assert r.status_code == 409
    assert r.json()["code"] == "ILLEGAL_TRANSITION"


def test_revert_two_step_history_goes_back_only_one(client):
    """历史 >=3 时，回退仍只退一步（抓「一路退到入口」）。"""
    pid = new_opp(client)
    both_willing(client, pid)
    client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    client.post("/api/opps/%s/meetings" % pid, headers=EMP, json={"note": "初次约见"})
    assert client.post("/api/opps/%s/advance" % pid, headers=EMP,
                       json={"to_stage": "outcome"}).status_code == 200
    r = client.post("/api/opps/%s/revert" % pid, headers=SUP, json={"reason": "结论要重议"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["stage"] == "meeting"      # 只退一步，不是退回 follow_up
    assert [h["stage"] for h in r.json()["data"]["history"]] == \
        ["follow_up", "meeting", "outcome", "meeting"]
