# -*- coding: utf-8 -*-
"""S2-IAM 接口桩（工单【依赖】：可先用接口桩或 mock）。

对接点（README 也写明）：
  真实实现应替换为 IAM 服务的「取用户角色」与「取数据范围(site)」两个调用；
  本桩用内存字典模拟，接口签名保持形态，便于直接换掉。

★不能用「角色不可见」把被测规则短路掉：
  历史上踩过——用普通员工调 L2 动作时，先被「不是主管」拦住，
  于是「自审禁止」这条永远走不到。所以本桩允许同时具备 supervisor 角色，
  让 SELF_APPROVAL_FORBIDDEN 成为唯一拦截点。
"""
from __future__ import annotations

ROLE_EMPLOYEE = "employee"
ROLE_SUPERVISOR = "supervisor"


class IamStub:
    """users: {user_id: {"roles": [...], "sites": [...]}}"""

    def __init__(self, users=None):
        self.users = dict(users or {})
        self.calls = []

    def add(self, user_id, roles, sites):
        self.users[user_id] = {"roles": list(roles), "sites": list(sites)}

    def roles_of(self, user_id):
        self.calls.append(("roles_of", user_id))
        return list((self.users.get(user_id) or {}).get("roles") or [])

    def sites_of(self, user_id):
        self.calls.append(("sites_of", user_id))
        return list((self.users.get(user_id) or {}).get("sites") or [])

    def has_role(self, user_id, role):
        return role in self.roles_of(user_id)

    def in_site(self, user_id, site_id):
        return site_id in self.sites_of(user_id)
