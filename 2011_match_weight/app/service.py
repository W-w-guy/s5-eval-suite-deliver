# -*- coding: utf-8 -*-
"""业务服务：版本管理、激活、匹配运行与 replay。

激活是唯一有并发风险的操作，所以分两层保护：
  1. 应用层先做一次显式检查（给出可读的错误消息，而不是让用户看到数据库的
     IntegrityError 原文）；
  2. 数据库部分唯一索引兜底（并发下应用层检查会双双通过，只有索引拦得住）。
两层都要有，缺一不可：只有 1 会在并发时失效，只有 2 则错误信息不可读。
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import db, engine
from .engine import EngineError


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse(json_text, default=None):
    try:
        return json.loads(json_text) if json_text else (default if default is not None else {})
    except (TypeError, ValueError):
        return default if default is not None else {}


def audit(session, principal, entity, entity_id, action, detail=None) -> None:
    """审计日志。S2-AUDIT 的桩：真实实现里换成发往审计服务。"""
    session.add(db.AuditLog(
        org_id=principal["org_id"], site_id=principal["site_id"],
        entity=entity, entity_id=str(entity_id), action=action,
        actor_id=principal["actor_id"], actor_role=principal["role"],
        detail=json.dumps(detail or {}, ensure_ascii=False, sort_keys=True),
        at=now_iso(),
    ))


def _require_role(principal, *roles) -> None:
    if principal["role"] not in roles:
        raise EngineError("FORBIDDEN", "需要角色 %s，当前 %s"
                          % (" / ".join(roles), principal["role"]), 403)


# --- 版本管理 --------------------------------------------------------------
def create_version(session, principal, code, weights=None, penalties=None, note=""):
    """新建草稿。权重不合法在创建时就拒，不让脏数据进库。"""
    w = dict(weights or engine.DEFAULT_WEIGHTS)
    p = dict(penalties or engine.DEFAULT_PENALTIES)
    engine.validate_weights(w)
    engine.validate_penalties(p)
    if not code or not str(code).strip():
        raise EngineError("CODE_REQUIRED", "code 不能为空", 422)
    dup = session.execute(
        select(db.WeightVersion).where(
            db.WeightVersion.org_id == principal["org_id"],
            db.WeightVersion.code == str(code),
            db.WeightVersion.deleted_at.is_(None))).scalars().first()
    if dup is not None:
        raise EngineError("CODE_EXISTS", "code %r 已存在" % code, 409)
    row = db.WeightVersion(
        id=str(uuid.uuid4()), org_id=principal["org_id"], site_id=principal["site_id"],
        code=str(code), weights=json.dumps(w, sort_keys=True),
        penalties=json.dumps(p, sort_keys=True), status="draft",
        activated_at=None, activated_by=None, note=note or "",
        created_at=now_iso(), created_by=principal["actor_id"],
        updated_at=now_iso(), deleted_at=None,
    )
    session.add(row)
    session.flush()
    audit(session, principal, "weight_version", row.id, "create",
          {"code": code, "weights": w})
    return row


def update_version(session, principal, version_id, patch):
    """PATCH：仅草稿可改。active/retired 一律 409。"""
    row = get_version(session, principal, version_id)
    if row.status != "draft":
        raise EngineError("NOT_DRAFT", "只有草稿可以修改，当前状态 %r" % row.status, 409)
    changed = {}
    if "weights" in patch and patch["weights"] is not None:
        engine.validate_weights(patch["weights"])
        row.weights = json.dumps(patch["weights"], sort_keys=True)
        changed["weights"] = patch["weights"]
    if "penalties" in patch and patch["penalties"] is not None:
        engine.validate_penalties(patch["penalties"])
        row.penalties = json.dumps(patch["penalties"], sort_keys=True)
        changed["penalties"] = patch["penalties"]
    if "note" in patch and patch["note"] is not None:
        row.note = str(patch["note"])
        changed["note"] = row.note
    row.updated_at = now_iso()
    session.flush()
    audit(session, principal, "weight_version", row.id, "update", changed)
    return row


def activate_version(session, principal, version_id):
    """激活：仅运营主管；权重和必须为 1；同时只能有一个 active。"""
    _require_role(principal, "ops_supervisor")
    row = get_version(session, principal, version_id)
    if row.status == "retired":
        raise EngineError("ALREADY_RETIRED", "已退役的版本不能激活", 409)
    if row.status == "active":
        return row                      # 幂等：已经是 active 就直接返回
    w = _parse(row.weights)
    engine.validate_weights(w)          # 不合法在这里抛 422

    # 第一层：应用层检查（给人看的错误信息）
    current = session.execute(
        select(db.WeightVersion).where(
            db.WeightVersion.org_id == principal["org_id"],
            db.WeightVersion.status == "active",
            db.WeightVersion.deleted_at.is_(None))).scalars().first()
    if current is not None and current.id != row.id:
        current.status = "retired"
        current.updated_at = now_iso()
        audit(session, principal, "weight_version", current.id, "retire",
              {"reason": "被 %s 替换" % row.code})
        session.flush()

    row.status = "active"
    row.activated_at = now_iso()
    row.activated_by = principal["actor_id"]
    row.updated_at = now_iso()
    try:
        session.flush()
    except IntegrityError as e:
        # 第二层：数据库部分唯一索引。并发激活时只有它拦得住。
        session.rollback()
        raise EngineError(
            "ACTIVE_CONFLICT",
            "同时只能存在一个 active 版本（数据库唯一索引拒绝）", 409,
            {"db_error": str(e.orig)[:200]}) from e
    audit(session, principal, "weight_version", row.id, "activate",
          {"code": row.code, "weights": w})
    return row


def get_version(session, principal, version_id) -> db.WeightVersion:
    row = session.execute(
        select(db.WeightVersion).where(
            db.WeightVersion.id == str(version_id),
            db.WeightVersion.org_id == principal["org_id"],
            db.WeightVersion.deleted_at.is_(None))).scalars().first()
    if row is None:
        raise EngineError("VERSION_NOT_FOUND", "版本不存在或跨组织", 404)
    return row


def list_versions(session, principal, status=None):
    q = select(db.WeightVersion).where(
        db.WeightVersion.org_id == principal["org_id"],
        db.WeightVersion.deleted_at.is_(None))
    if status:
        q = q.where(db.WeightVersion.status == status)
    return session.execute(q.order_by(db.WeightVersion.created_at)).scalars().all()


def get_active(session, principal):
    return session.execute(
        select(db.WeightVersion).where(
            db.WeightVersion.org_id == principal["org_id"],
            db.WeightVersion.status == "active",
            db.WeightVersion.deleted_at.is_(None))).scalars().first()


# --- 匹配运行与复现 --------------------------------------------------------
def create_run(session, principal, snapshot, version_id=None, top_n=10):
    """跑一次匹配并落库。记录版本、算法版本、输入快照、得分、排序。"""
    if version_id:
        ver = get_version(session, principal, version_id)
    else:
        ver = get_active(session, principal)
    if ver is None:
        raise EngineError("NO_ACTIVE_VERSION", "还没有生效的权重版本", 409)
    if ver.status not in ("active", "retired"):
        raise EngineError("VERSION_NOT_EFFECTIVE",
                          "只能用生效过的版本跑匹配，当前 %r" % ver.status, 409)
    w = _parse(ver.weights)
    p = _parse(ver.penalties)
    scores, ranking = engine.run_match(snapshot, w, p, top_n)
    row = db.MatchRun(
        id=str(uuid.uuid4()), org_id=principal["org_id"], site_id=principal["site_id"],
        weight_version_id=ver.id, algo_version=engine.ALGO_VERSION,
        input_snapshot=json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
        scores=json.dumps(scores, sort_keys=True),
        ranking=json.dumps(ranking, ensure_ascii=False),
        top_n=int(top_n), created_at=now_iso(), created_by=principal["actor_id"],
    )
    session.add(row)
    session.flush()
    return row


def get_run(session, principal, run_id) -> db.MatchRun:
    row = session.execute(
        select(db.MatchRun).where(
            db.MatchRun.id == str(run_id),
            db.MatchRun.org_id == principal["org_id"])).scalars().first()
    if row is None:
        raise EngineError("RUN_NOT_FOUND", "匹配记录不存在", 404)
    return row


def replay_run(session, principal, run_id):
    """replay：用**当时记录的那个版本**的权重重算，与记录比对。

    关键：这里读的是 run.weight_version_id 指向的版本，不是当前 active 版本。
    否则「切换生效版本不改写历史推荐」就无法成立。
    """
    run = get_run(session, principal, run_id)
    ver = session.execute(
        select(db.WeightVersion).where(
            db.WeightVersion.id == run.weight_version_id)).scalars().first()
    if ver is None:
        raise EngineError("VERSION_NOT_FOUND", "记录引用的权重版本已不存在", 409)
    w = _parse(ver.weights)
    p = _parse(ver.penalties)
    record = {
        "algo_version": run.algo_version,
        "snapshot": _parse(run.input_snapshot),
        "scores": _parse(run.scores),
        "ranking": _parse(run.ranking, []),
        "top_n": run.top_n,
    }
    scores, ranking = engine.replay(record, w, p)
    diffs = engine.compare_replay(record, scores, ranking)
    return {"run_id": run.id, "algo_version": run.algo_version,
            "weight_version_id": run.weight_version_id, "weight_version_code": ver.code,
            "scores": scores, "ranking": ranking,
            "identical": not diffs, "differences": diffs}
