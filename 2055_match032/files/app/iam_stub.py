# -*- coding: utf-8 -*-
"""S2-IAM 接口桩：身份、角色、数据范围。真实对接点见 README 第 6 节。

角色码一律 ASCII（中文只作展示名），避免进 HTTP 头时 ascii 编码失败。
"""
from __future__ import annotations

ROLE_DISPLAY = {
    "employee": "普通员工",
    "supervisor": "主管",
    "gw_admin": "网关管理员",
}

ORG_ID = "org-demo"
SITES = {"site-east": "站点东区", "site-west": "站点西区"}


def resolve(headers) -> dict:
    """从请求头取身份；缺头时按最小权限员工处理（不静默当成管理员）。"""
    h = {str(k).lower(): (v or "") for k, v in (headers or {}).items()}
    role = (h.get("x-actor-role") or "employee").strip()
    if role not in ROLE_DISPLAY:
        role = "employee"
    return {
        "actor_id": (h.get("x-actor-id") or "u-unknown").strip(),
        "role": role,
        "org_id": (h.get("x-org-id") or ORG_ID).strip(),
        "site_id": (h.get("x-site-id") or "site-east").strip(),
    }


def can_revert(principal) -> bool:
    return principal.get("role") == "supervisor"
