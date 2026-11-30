# -*- coding: utf-8 -*-
"""S2-AUDIT 与事件总线的接口桩（真实对接点见 README 第 6 节）。"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import db


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def audit(session, principal, entity, entity_id, action, detail=""):
    session.add(db.AuditLog(
        org_id=principal["org_id"], site_id=principal["site_id"],
        entity=entity, entity_id=entity_id, action=action,
        actor_id=principal["actor_id"], actor_role=principal["role"],
        detail=detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False),
        at=now_iso(),
    ))


def emit(session, principal, name, entity_id, payload):
    session.add(db.EventOutbox(
        org_id=principal["org_id"], name=name, entity_id=entity_id,
        payload=json.dumps(payload, ensure_ascii=False), at=now_iso(), delivered=1,
    ))
