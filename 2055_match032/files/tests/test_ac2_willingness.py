# -*- coding: utf-8 -*-
"""AC2：双方意愿未全部确认时推进到 meeting 返回 422 并说明原因。"""
from sqlalchemy import select

from app import db

from tests.conftest import EMP, both_willing, new_opp


def _events(pid):
    s = db.get_session()
    try:
        return s.execute(select(db.EventOutbox).where(db.EventOutbox.entity_id == pid)).scalars().all()
    finally:
        s.close()


def test_advance_to_meeting_without_both_willing_is_422(client):
    pid = new_opp(client)
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == "PRECONDITION_FAILED"
    assert body["detail"]["unmet"] == ["both_willing"]
    text = " ".join(body["detail"]["explain"])
    assert "双方意愿未全部确认" in text
    assert "buyer" in text and "seller" in text


def test_only_one_side_confirmed_names_the_missing_side(client):
    pid = new_opp(client)
    client.post("/api/opps/%s/willingness" % pid, headers=EMP,
                json={"party": "buyer", "value": True})
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    assert r.status_code == 422
    text = " ".join(r.json()["detail"]["explain"])
    assert "缺少 seller 的确认" in text
    assert "buyer" not in text.split("缺少")[1]


def test_422_has_no_side_effect(client):
    pid = new_opp(client)
    before = client.get("/api/opps/%s" % pid, headers=EMP).json()["data"]
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    assert r.status_code == 422
    after = client.get("/api/opps/%s" % pid, headers=EMP).json()["data"]
    assert after["stage"] == before["stage"] == "follow_up"
    assert after["lock_version"] == before["lock_version"]
    assert len(after["history"]) == 1
    assert _events(pid) == []


def test_both_confirmed_then_meeting_and_event_emitted(client):
    pid = new_opp(client)
    both_willing(client, pid)
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["stage"] == "meeting"
    evs = _events(pid)
    assert len(evs) == 1
    assert evs[0].name == "opportunity.stage_changed"
    assert '"from_stage": "follow_up"' in evs[0].payload
    assert '"to_stage": "meeting"' in evs[0].payload


def test_meeting_to_outcome_needs_meeting_record(client):
    pid = new_opp(client)
    both_willing(client, pid)
    client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "meeting"})
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "outcome"})
    assert r.status_code == 422
    assert "约见记录" in " ".join(r.json()["detail"]["explain"])
    client.post("/api/opps/%s/meetings" % pid, headers=EMP, json={"note": "初次约见"})
    r = client.post("/api/opps/%s/advance" % pid, headers=EMP, json={"to_stage": "outcome"})
    assert r.status_code == 200 and r.json()["data"]["stage"] == "outcome"
