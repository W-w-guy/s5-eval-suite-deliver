# -*- coding: utf-8 -*-
"""业务服务：所有写操作都经 Engine 判定，本层只做取身份、查范围、落库、发事件。"""
from __future__ import annotations

import json
import os
import uuid

from sqlalchemy import func, select

from opp_engine import Engine, EngineError, load

from . import db, stubs

_CFG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "configs")
_CFG_CACHE = {}
_ENGINE_CACHE = {}


def load_config(name="matchmaking"):
    if name not in _CFG_CACHE:
        with open(os.path.join(_CFG_DIR, "%s.json" % name), encoding="utf-8") as f:
            _CFG_CACHE[name] = load(json.load(f))
    return _CFG_CACHE[name]


def engine_for(name="matchmaking"):
    if name not in _ENGINE_CACHE:
        _ENGINE_CACHE[name] = Engine(load_config(name))
    return _ENGINE_CACHE[name]


def _ctx(row):
    return {
        "willingness": {"buyer": bool(row.buyer_willing), "seller": bool(row.seller_willing)},
        "meetings": json.loads(row.meetings or "[]"),
        "closing_record": bool(row.closing),
    }


def history(session, row):
    rows = session.execute(
        select(db.StageLog).where(db.StageLog.opportunity_id == row.id).order_by(db.StageLog.seq)
    ).scalars().all()
    return [{"stage": r.to_stage, "at": r.at, "action": r.action, "reason": r.reason} for r in rows]


def fetch(session, principal, opp_id):
    row = session.get(db.Opportunity, opp_id)
    if row is None or row.deleted_at:
        raise EngineError("OPP_NOT_FOUND", 404, {"id": opp_id})
    if row.org_id != principal["org_id"]:
        raise EngineError("OPP_NOT_FOUND", 404, {"id": opp_id})
    return row


def create(session, principal, origin, buyer_id, seller_id):
    if origin != "staff_intro":
        raise EngineError("ORIGIN_NOT_SUPPORTED", 422, {"origin": origin,
                                                        "allowed": ["staff_intro"]})
    if not buyer_id or not seller_id:
        raise EngineError("PARAM_INVALID", 422, {"field": "buyer_enterprise_id/seller_enterprise_id"})
    if buyer_id == seller_id:
        raise EngineError("PARAM_INVALID", 422, {"field": "双方企业不能是同一家"})
    cfg = load_config("matchmaking")
    row = db.Opportunity(
        id=str(uuid.uuid4()), org_id=principal["org_id"], site_id=principal["site_id"],
        config_name=cfg.name, stage=cfg.entry, origin=origin,
        buyer_enterprise_id=buyer_id, seller_enterprise_id=seller_id,
        buyer_willing=0, seller_willing=0, meetings="[]", closing="",
        held_at=None, lock_version=1, created_at=stubs.now_iso(),
        created_by=principal["actor_id"], updated_at=stubs.now_iso(), deleted_at=None,
    )
    session.add(row)
    session.flush()
    session.add(db.StageLog(id=str(uuid.uuid4()), 
        opportunity_id=row.id, org_id=row.org_id, site_id=row.site_id, seq=1,
        from_stage="", to_stage=cfg.entry, action="create",
        actor_id=principal["actor_id"], actor_role=principal["role"],
        reason="", at=stubs.now_iso(), lock_version=1,
    ))
    stubs.audit(session, principal, "opportunity", row.id, "create",
                {"origin": origin, "stage": cfg.entry})
    session.commit()
    return row


def _check_version(row, lock_version):
    if lock_version is not None and int(lock_version) != int(row.lock_version):
        raise EngineError("VERSION_CONFLICT", 409,
                          {"expected": int(row.lock_version), "given": int(lock_version)})


def _next_seq(session, opp_id):
    cur = session.execute(select(func.max(db.StageLog.seq))
                          .where(db.StageLog.opportunity_id == opp_id)).scalar()
    return int(cur or 0) + 1


def _apply(session, principal, row, to_stage, action, reason, cfg):
    prev = row.stage
    row.stage = to_stage
    row.lock_version = int(row.lock_version) + 1
    row.updated_at = stubs.now_iso()
    if to_stage == cfg.hold_stage:
        row.held_at = stubs.now_iso()
    elif prev == cfg.hold_stage:
        row.held_at = None
    session.add(db.StageLog(id=str(uuid.uuid4()), 
        opportunity_id=row.id, org_id=row.org_id, site_id=row.site_id,
        seq=_next_seq(session, row.id), from_stage=prev, to_stage=to_stage, action=action,
        actor_id=principal["actor_id"], actor_role=principal["role"],
        reason=reason or "", at=stubs.now_iso(), lock_version=row.lock_version,
    ))
    payload = {"opportunity_id": row.id, "from_stage": prev, "to_stage": to_stage,
               "action": action, "lock_version": row.lock_version,
               "actor_id": principal["actor_id"], "reason": reason or ""}
    stubs.emit(session, principal, "opportunity.stage_changed", row.id, payload)
    stubs.audit(session, principal, "opportunity", row.id, "stage_" + action, payload)
    session.commit()
    return row


def advance(session, principal, opp_id, to_stage, reason=None, lock_version=None):
    row = fetch(session, principal, opp_id)
    cfg = load_config(row.config_name)
    eng = engine_for(row.config_name)
    _check_version(row, lock_version)
    new_stage = eng.advance(row.stage, to_stage, dict(_ctx(row), reason=reason or ""))
    return _apply(session, principal, row, new_stage, "advance", reason, cfg)


def revert(session, principal, opp_id, reason, lock_version=None):
    row = fetch(session, principal, opp_id)
    cfg = load_config(row.config_name)
    eng = engine_for(row.config_name)
    _check_version(row, lock_version)
    target = eng.revert_target(history(session, row), principal["role"], reason)
    return _apply(session, principal, row, target, "revert", reason, cfg)


def reopen(session, principal, opp_id, now=None, lock_version=None):
    row = fetch(session, principal, opp_id)
    cfg = load_config(row.config_name)
    eng = engine_for(row.config_name)
    _check_version(row, lock_version)
    target = eng.reopen(row.stage, row.held_at, now)
    return _apply(session, principal, row, target, "reopen", "", cfg)


def close(session, principal, opp_id, outcome, reason):
    """结项接口：closed 走 outcome，no_deal 任意阶段可直接结项。"""
    row = fetch(session, principal, opp_id)
    cfg = load_config(row.config_name)
    eng = engine_for(row.config_name)
    if outcome not in cfg.terminal:
        raise EngineError("PARAM_INVALID", 422, {"field": "outcome", "allowed": list(cfg.terminal)})
    if outcome == "closed":
        if not str(reason or "").strip() and not row.closing:
            raise EngineError("REASON_REQUIRED", 422, {"field": "reason"})
        row.closing = json.dumps({"outcome": outcome, "reason": reason or ""}, ensure_ascii=False)
        new_stage = eng.advance(row.stage, outcome, dict(_ctx(row), reason=reason or ""))
    else:
        new_stage = eng.advance(row.stage, outcome, {"reason": reason or ""})
    return _apply(session, principal, row, new_stage, "close", reason, cfg)


def set_willingness(session, principal, opp_id, party, value=True):
    row = fetch(session, principal, opp_id)
    if party not in ("buyer", "seller"):
        raise EngineError("PARAM_INVALID", 422, {"field": "party"})
    setattr(row, "%s_willing" % party, 1 if value else 0)
    row.lock_version = int(row.lock_version) + 1
    row.updated_at = stubs.now_iso()
    stubs.audit(session, principal, "opportunity", row.id, "willingness",
                {"party": party, "value": bool(value)})
    session.commit()
    return row


def add_meeting(session, principal, opp_id, note=""):
    row = fetch(session, principal, opp_id)
    items = json.loads(row.meetings or "[]")
    items.append({"at": stubs.now_iso(), "note": note or ""})
    row.meetings = json.dumps(items, ensure_ascii=False)
    row.lock_version = int(row.lock_version) + 1
    row.updated_at = stubs.now_iso()
    stubs.audit(session, principal, "opportunity", row.id, "meeting_added", {"count": len(items)})
    session.commit()
    return row


def to_dict(session, row):
    return {
        "id": row.id, "org_id": row.org_id, "site_id": row.site_id,
        "config_name": row.config_name, "stage": row.stage, "origin": row.origin,
        "buyer_enterprise_id": row.buyer_enterprise_id,
        "seller_enterprise_id": row.seller_enterprise_id,
        "willingness": {"buyer": bool(row.buyer_willing), "seller": bool(row.seller_willing)},
        "meetings": json.loads(row.meetings or "[]"),
        "held_at": row.held_at, "lock_version": row.lock_version,
        "created_at": row.created_at, "created_by": row.created_by,
        "updated_at": row.updated_at,
        "allowed_targets": list(engine_for(row.config_name).allowed_targets(row.stage)),
        "history": history(session, row),
    }


def list_opps(session, principal, stage=None):
    q = select(db.Opportunity).where(db.Opportunity.org_id == principal["org_id"],
                                     db.Opportunity.site_id == principal["site_id"],
                                     db.Opportunity.deleted_at.is_(None))
    if stage:
        q = q.where(db.Opportunity.stage == stage)
    return session.execute(q.order_by(db.Opportunity.created_at)).scalars().all()
