# -*- coding: utf-8 -*-
"""FastAPI 路由层：身份 → 数据范围 → 状态机判定 → 错误码映射。

EngineError 自带 http 与 code，直接映射；不让 FastAPI 默认 500 吞掉业务语义。
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from opp_engine import EngineError

from . import db, service
from .iam_stub import resolve


class CreateReq(BaseModel):
    origin: str = Field(default="staff_intro")
    buyer_enterprise_id: str
    seller_enterprise_id: str


class AdvanceReq(BaseModel):
    to_stage: str
    reason: str | None = None
    lock_version: int | None = None


class RevertReq(BaseModel):
    reason: str | None = None
    lock_version: int | None = None


class ReopenReq(BaseModel):
    lock_version: int | None = None


class CloseReq(BaseModel):
    outcome: str
    reason: str | None = None


class WillingnessReq(BaseModel):
    party: str
    value: bool = True


class MeetingReq(BaseModel):
    note: str = ""


def make_app() -> FastAPI:
    app = FastAPI(title="商机阶段状态机与流转接口", version="1.0.0")
    db.get_engine()
    db.reset_schema()

    def _ctx(request: Request):
        principal = resolve(request.headers)
        return principal, db.get_session()

    def _err(e: EngineError):
        return JSONResponse(status_code=e.http,
                            content={"code": e.code, "detail": e.detail})

    @app.exception_handler(EngineError)
    async def _engine_error(_request, exc: EngineError):
        return _err(exc)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.post("/api/opps")
    def create_opp(req: CreateReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.create(s, p, req.origin, req.buyer_enterprise_id, req.seller_enterprise_id)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.get("/api/opps")
    def list_opps(request: Request, stage: str | None = None):
        p, s = _ctx(request)
        try:
            rows = service.list_opps(s, p, stage)
            return {"ok": True, "data": [service.to_dict(s, r) for r in rows], "total": len(rows)}
        finally:
            s.close()

    @app.get("/api/opps/{opp_id}")
    def get_opp(opp_id: str, request: Request):
        p, s = _ctx(request)
        try:
            return {"ok": True, "data": service.to_dict(s, service.fetch(s, p, opp_id))}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/advance")
    def advance(opp_id: str, req: AdvanceReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.advance(s, p, opp_id, req.to_stage, req.reason, req.lock_version)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/revert")
    def revert(opp_id: str, req: RevertReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.revert(s, p, opp_id, req.reason, req.lock_version)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/reopen")
    def reopen(opp_id: str, req: ReopenReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.reopen(s, p, opp_id, None, req.lock_version)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/close")
    def close(opp_id: str, req: CloseReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.close(s, p, opp_id, req.outcome, req.reason)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/willingness")
    def willingness(opp_id: str, req: WillingnessReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.set_willingness(s, p, opp_id, req.party, req.value)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.post("/api/opps/{opp_id}/meetings")
    def meetings(opp_id: str, req: MeetingReq, request: Request):
        p, s = _ctx(request)
        try:
            row = service.add_meeting(s, p, opp_id, req.note)
            return {"ok": True, "data": service.to_dict(s, row)}
        finally:
            s.close()

    @app.get("/api/stage-log/{opp_id}")
    def stage_log(opp_id: str, request: Request):
        p, s = _ctx(request)
        try:
            row = service.fetch(s, p, opp_id)
            return {"ok": True, "data": service.history(s, row)}
        finally:
            s.close()

    return app


app = make_app()
