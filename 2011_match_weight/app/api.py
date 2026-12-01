# -*- coding: utf-8 -*-
"""HTTP 接口层（FastAPI）。

身份从请求头取（S2-IAM 的桩）：
    X-Actor-Id / X-Actor-Role / X-Org-Id / X-Site-Id
角色码一律 ASCII（employee / ops_supervisor），中文只作展示名。
这是踩过的坑：角色名写中文放进 HTTP header 会在编码层直接抛 UnicodeEncodeError。
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:            # 支持 python -m app.api 与直接跑两种入口
    sys.path.insert(0, _HERE)

from fastapi import FastAPI, Request                          # noqa: E402
from fastapi.responses import JSONResponse                    # noqa: E402
from pydantic import BaseModel, Field                         # noqa: E402

from app import db, service                                   # noqa: E402
from app.engine import EngineError                            # noqa: E402


class VersionCreate(BaseModel):
    code: str
    weights: dict | None = None
    penalties: dict | None = None
    note: str = ""


class VersionPatch(BaseModel):
    weights: dict | None = None
    penalties: dict | None = None
    note: str | None = None


class RunCreate(BaseModel):
    snapshot: dict
    weight_version_id: str | None = None
    top_n: int = Field(default=10, ge=1, le=100)


def resolve(headers) -> dict:
    return {
        "actor_id": headers.get("X-Actor-Id") or "anonymous",
        "role": headers.get("X-Actor-Role") or "employee",
        "org_id": headers.get("X-Org-Id") or "org-demo",
        "site_id": headers.get("X-Site-Id") or "site-east",
    }


def _ver_dict(v) -> dict:
    return {"id": v.id, "code": v.code,
            "weights": service._parse(v.weights),
            "penalties": service._parse(v.penalties),
            "status": v.status, "activated_at": v.activated_at,
            "activated_by": v.activated_by, "note": v.note,
            "created_at": v.created_at}


def _run_dict(r) -> dict:
    return {"id": r.id, "weight_version_id": r.weight_version_id,
            "algo_version": r.algo_version,
            "scores": service._parse(r.scores),
            "ranking": service._parse(r.ranking, []),
            "top_n": r.top_n, "created_at": r.created_at}


def make_app() -> FastAPI:
    app = FastAPI(title="匹配权重版本管理与历史推荐复现", version="1.0.0")
    db.get_engine()
    db.reset_schema()

    def _ctx(request: Request):
        return resolve(request.headers), db.get_session()

    def _err(e: EngineError):
        return JSONResponse(status_code=e.http,
                            content={"code": e.code, "message": e.message,
                                     "detail": e.detail})

    @app.exception_handler(EngineError)
    def _handler(request, exc):
        return _err(exc)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "algo_version": __import__("app.engine", fromlist=["x"]).ALGO_VERSION}

    # --- 版本管理 -------------------------------------------------------
    @app.post("/api/match/weight-versions")
    def create_version(body: VersionCreate, request: Request):
        principal, s = _ctx(request)
        try:
            row = service.create_version(s, principal, body.code, body.weights,
                                         body.penalties, body.note)
            s.commit()
            return {"success": True, "data": _ver_dict(row)}
        finally:
            s.close()

    @app.patch("/api/match/weight-versions/{vid}")
    def patch_version(vid: str, body: VersionPatch, request: Request):
        principal, s = _ctx(request)
        try:
            row = service.update_version(s, principal, vid, body.model_dump())
            s.commit()
            return {"success": True, "data": _ver_dict(row)}
        finally:
            s.close()

    @app.post("/api/match/weight-versions/{vid}/activate")
    def activate(vid: str, request: Request):
        principal, s = _ctx(request)
        try:
            row = service.activate_version(s, principal, vid)
            s.commit()
            return {"success": True, "data": _ver_dict(row)}
        finally:
            s.close()

    @app.get("/api/match/weight-versions")
    def list_versions(request: Request, status: str | None = None):
        principal, s = _ctx(request)
        try:
            rows = service.list_versions(s, principal, status)
            return {"success": True, "data": [_ver_dict(r) for r in rows]}
        finally:
            s.close()

    @app.get("/api/match/weight-versions/active")
    def active(request: Request):
        principal, s = _ctx(request)
        try:
            row = service.get_active(s, principal)
            return {"success": True, "data": _ver_dict(row) if row else None}
        finally:
            s.close()

    # --- 匹配运行与复现 --------------------------------------------------
    @app.post("/api/match/runs")
    def create_run(body: RunCreate, request: Request):
        principal, s = _ctx(request)
        try:
            row = service.create_run(s, principal, body.snapshot,
                                     body.weight_version_id, body.top_n)
            s.commit()
            return {"success": True, "data": _run_dict(row)}
        finally:
            s.close()

    @app.post("/api/match/runs/{rid}/replay")
    def replay(rid: str, request: Request):
        principal, s = _ctx(request)
        try:
            return {"success": True, "data": service.replay_run(s, principal, rid)}
        finally:
            s.close()

    @app.get("/api/match/runs/{rid}")
    def get_run(rid: str, request: Request):
        principal, s = _ctx(request)
        try:
            return {"success": True, "data": _run_dict(service.get_run(s, principal, rid))}
        finally:
            s.close()

    return app
