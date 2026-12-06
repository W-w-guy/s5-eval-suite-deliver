# -*- coding: utf-8 -*-
"""ReviewStateMachine：所有状态变化的唯一入口。

判据优先级（顺序即契约，改顺序会改变错误码归属，因此写死在这里并有测试锁住）：
  1. 草稿存在性                      -> DRAFT_NOT_FOUND
  2. expect_version 前置检查（仅显式传时）-> VERSION_CONFLICT
  3. (level, state, action) 查转换表  -> INVALID_TRANSITION
  4. 权限与自审                      -> NOT_DRAFTER / SELF_APPROVAL_FORBIDDEN
  5. 意见必填                        -> COMMENT_REQUIRED
  6. lock_version 乐观锁 CAS         -> VERSION_CONFLICT

为什么转换表排在权限前面：AC1 要求「每个非法转换返回 INVALID_TRANSITION」。
若权限先拦，一个非法转换在权限不足的用户手里会返回权限错误，
于是「非法转换一律 INVALID_TRANSITION」这条就只能在特定用户下成立，断言会变得可疑。
把纯粹的「这条边存在吗」放最前，语义最干净：状态机先判形状，再判人。

所有状态变化与 ai_review_actions 写入在同一个事务里完成：CAS 更新和动作记录
要么都成功、要么都不写，不存在「状态变了但没留痕」的中间态。
"""
from __future__ import annotations

from datetime import datetime, timedelta

import sqlalchemy as sa

from .config import expire_days
from .errors import (COMMENT_REQUIRED, DRAFT_NOT_FOUND, INVALID_TRANSITION,
                     NOT_DRAFTER, SELF_APPROVAL_FORBIDDEN, VERSION_CONFLICT,
                     ReviewError)
from .iam_stub import ROLE_SUPERVISOR

# 仅测试用：在乐观锁 CAS 之前调用一次。
# 为什么需要它：AC4 要求「并发 approve 只有一个成功」，而 CAS 的判别力只存在于
# 「读到 lock_version 之后、写入之前被别人改了」这个窗口。仅用 Barrier 同时发车
# 并不能保证两个线程都读到旧版本 —— 若线程 B 在 A 写完才读，它会先被
# expect_version 前置检查拦住，于是 CAS 这条防线根本没被触发，
# 「把 CAS 去掉」的变异也就抓不到（2026-12-06 Ubuntu 实测：M7 偶发 MISSED）。
# 用这个钩子把「都读到旧版本」做成确定性的前置条件，M7 才稳定可判别。
# 默认 None，生产路径完全不受影响（有断言锁住这一点）。
_BEFORE_CAS_HOOK = None
from .models import ReviewAction, ReviewDraft, new_uuid, utcnow
from .registry import min_level, resolve_level
from .states import (COMMENT_REQUIRED as COMMENT_REQUIRED_SET, PENDING_STATES,
                     TERMINAL_STATES, is_legal, target_of)

# 需要「主管 + 同 site + 非自审」的动作（工单 L2 段落明确要求）
SUPERVISOR_ACTIONS = frozenset({"approve", "return"})


def _row_to_dict(r):
    if r is None:
        return None
    return {
        "draft_id": r.id, "org_id": r.org_id, "site_id": r.site_id,
        "feature_key": r.feature_key, "level": r.level, "state": r.state,
        "content": r.content, "drafter_id": r.drafter_id,
        "submitted_by": r.submitted_by, "lock_version": r.lock_version,
        "pending_since": r.pending_since.isoformat() if r.pending_since else None,
    }


class ReviewStateMachine:
    def __init__(self, engine, iam, registry=None):
        self.engine = engine
        self.iam = iam
        self.registry = registry

    # ---------------------------------------------------------------- 建草稿
    def create(self, *, org_id, site_id, feature_key, level, content,
               actor_id, drafter_id=None, now=None):
        """L0 生成即为 reference；L1/L2 生成即为 pending_review。"""
        now = now or utcnow()
        resolved = resolve_level(feature_key, level, self.registry)
        self._assert_level_matches_state(resolved)
        state = "reference" if resolved == "L0" else "pending_review"
        draft = ReviewDraft(
            id=new_uuid(), org_id=org_id, site_id=site_id,
            created_at=now, created_by=actor_id, updated_at=now, deleted_at=None,
            feature_key=feature_key, level=resolved, state=state, content=content,
            drafter_id=drafter_id or actor_id, submitted_by=None,
            pending_since=now if state in PENDING_STATES else None,
            lock_version=1,
        )
        with self.engine.begin() as conn:
            conn.execute(sa.insert(ReviewDraft).values(
                id=draft.id, org_id=draft.org_id, site_id=draft.site_id,
                created_at=draft.created_at, created_by=draft.created_by,
                updated_at=draft.updated_at, deleted_at=None,
                feature_key=draft.feature_key, level=draft.level, state=draft.state,
                content=draft.content, drafter_id=draft.drafter_id,
                submitted_by=None, pending_since=draft.pending_since,
                lock_version=1))
        return self.get(draft.id)

    @staticmethod
    def _assert_level_matches_state(level):
        """L0 只能生成 reference；L1/L2 只能生成 pending_review，反过来就是配置错。"""
        if level not in ("L0", "L1", "L2"):
            raise ReviewError("INVALID_LEVEL", "未知级别 %r" % (level,))

    # ---------------------------------------------------------------- 读取
    def get(self, draft_id):
        with self.engine.connect() as conn:
            r = conn.execute(sa.select(ReviewDraft).where(
                ReviewDraft.id == draft_id)).first()
        if r is None:
            raise ReviewError(DRAFT_NOT_FOUND, "草稿不存在：%s" % draft_id)
        return _row_to_dict(r)

    def actions_of(self, draft_id):
        with self.engine.connect() as conn:
            rows = conn.execute(sa.select(ReviewAction).where(
                ReviewAction.draft_id == draft_id).order_by(ReviewAction.created_at,
                                                            ReviewAction.lock_after)).all()
        return [{"action": r.action, "from_state": r.from_state, "to_state": r.to_state,
                 "actor_id": r.actor_id, "actor_role": r.actor_role,
                 "comment": r.comment, "lock_before": r.lock_before,
                 "lock_after": r.lock_after, "created_at": r.created_at.isoformat()} for r in rows]


    # ---------------------------------------------------------------- 唯一写入口
    def apply(self, draft_id, action, *, actor_id, comment=None, content=None,
              requested_level=None, now=None, expect_version=None):
        now = now or utcnow()
        with self.engine.begin() as conn:
            row = conn.execute(sa.select(ReviewDraft).where(
                ReviewDraft.id == draft_id)).first()
            if row is None:
                raise ReviewError(DRAFT_NOT_FOUND, "草稿不存在：%s" % draft_id)

            level, state, lv = row.level, row.state, row.lock_version

            # 调用方请求级别不得低于功能注册级别（resolve_level 内部抛 LEVEL_DOWNGRADE）
            if requested_level is not None:
                resolve_level(row.feature_key, requested_level, self.registry)

            # 2) 版本前置检查（仅当调用方显式带了 expect_version）
            #    放在转换表之前是有意的：两个主管并发 approve 时，晚到的那个
            #    在 A 已落库后会看到新版本，此时报 VERSION_CONFLICT 才是准确的
            #    「已被他人处理」；若先查转换表，它会因为 (L2, effective, approve)
            #    不存在而得到 INVALID_TRANSITION，语义变成「这个动作不允许」，
            #    与 AC4 要求的「版本冲突」不符。不带 expect_version 的调用者
            #    完全不受影响，非法转换仍返回 INVALID_TRANSITION（AC1 用这种调用方式）。
            if expect_version is not None and expect_version != lv:
                raise ReviewError(VERSION_CONFLICT,
                                  "期望版本 %s，实际 %s" % (expect_version, lv),
                                  expected=expect_version, actual=lv)

            # 3) 纯形状判定：这条边在表里吗
            to_state = target_of(level, state, action)
            if to_state is None:
                raise ReviewError(
                    INVALID_TRANSITION,
                    "%s 级别的 %s 状态不允许动作 %s" % (level, state, action),
                    level=level, state=state, action=action)

            # 4) 人：谁能做
            if action == "withdraw" and actor_id != row.drafter_id:
                raise ReviewError(NOT_DRAFTER, "只有起草人可撤回",
                                  drafter_id=row.drafter_id, actor_id=actor_id)
            if self._needs_supervisor(level, state, action):
                self._assert_supervisor_not_self(row, actor_id)

            # 5) 意见必填（只对工单点名的 L2 return / reject）
            if (level, state, action) in COMMENT_REQUIRED_SET and not (comment or "").strip():
                raise ReviewError(COMMENT_REQUIRED,
                                  "%s/%s 必须填写意见" % (action, to_state),
                                  action=action)

            # 6) 乐观锁 CAS：状态与 lock_version 一起前进，影响 0 行即冲突
            if _BEFORE_CAS_HOOK is not None:   # 仅测试注入，见文件头注释
                _BEFORE_CAS_HOOK()
            new_lv = lv + 1
            # pending_since 只在「真的迁移进入某个 pending 状态」时重置。
            # 不能只看 to_state in PENDING_STATES：edit 的 from/to 都是 pending_review，
            # 那样会把过期倒计时清零，一个被反复编辑的草稿就永远不过期。
            # （这条是 test_edit_does_not_reset_expiry_clock 抓出来的真缺陷）
            if to_state in PENDING_STATES and to_state != state:
                pending_since = now
            else:
                pending_since = row.pending_since
            sets = ["state = :st", "lock_version = :nl", "updated_at = :now",
                    "pending_since = :ps"]
            params = {"st": to_state, "nl": new_lv, "now": now,
                      "ps": pending_since, "id": draft_id, "lv": lv}
            if action == "edit" and content is not None:
                sets.append("content = :ct")
                params["ct"] = content
            if action == "submit_for_approval":
                sets.append("submitted_by = :sb")
                params["sb"] = actor_id
            res = conn.execute(sa.text(
                "UPDATE ai_review_drafts SET " + ", ".join(sets) +
                " WHERE id = :id AND lock_version = :lv"), params)
            if res.rowcount != 1:
                raise ReviewError(VERSION_CONFLICT,
                                  "并发冲突：lock_version=%s 已被他人推进" % lv,
                                  expected_version=lv)

            # 同一事务内写动作记录
            aid = new_uuid()
            conn.execute(sa.insert(ReviewAction).values(
                id=aid, org_id=row.org_id, site_id=row.site_id,
                created_at=now, created_by=actor_id, updated_at=now, deleted_at=None,
                draft_id=draft_id, action=action, from_state=state, to_state=to_state,
                actor_id=actor_id, actor_role=self._role_label(actor_id),
                comment=comment, lock_before=lv, lock_after=new_lv))

        return {"draft_id": draft_id, "action": action, "from_state": state,
                "to_state": to_state, "lock_version": new_lv, "action_id": aid}

    @staticmethod
    def _needs_supervisor(level, state, action):
        """工单 L2 段落：主管只能 approve / return / reject，且都在 pending_approval。"""
        return level == "L2" and state == "pending_approval" and action in (
            "approve", "return", "reject")

    def _assert_supervisor_not_self(self, row, actor_id):
        """三条条件任一不满足都返回 SELF_APPROVAL_FORBIDDEN（工单原文用「违者」统一了码）。"""
        if not self.iam.has_role(actor_id, ROLE_SUPERVISOR):
            raise ReviewError(SELF_APPROVAL_FORBIDDEN, "审批人不具备主管角色",
                              actor_id=actor_id, reason="not_supervisor")
        if not self.iam.in_site(actor_id, row.site_id):
            raise ReviewError(SELF_APPROVAL_FORBIDDEN, "审批人与草稿不在同一 site",
                              actor_id=actor_id, reason="site_mismatch")
        if actor_id == row.drafter_id:
            raise ReviewError(SELF_APPROVAL_FORBIDDEN, "起草人不得审批自己的草稿",
                              actor_id=actor_id, reason="is_drafter")
        if row.submitted_by and actor_id == row.submitted_by:
            raise ReviewError(SELF_APPROVAL_FORBIDDEN, "提交审批的人不得自己审批",
                              actor_id=actor_id, reason="is_submitter")

    def _role_label(self, actor_id):
        roles = self.iam.roles_of(actor_id)
        return ROLE_SUPERVISOR if ROLE_SUPERVISOR in roles else (roles[0] if roles else "unknown")


    # ---------------------------------------------------------------- 过期任务
    def expire_pending(self, *, now, days=None):
        """把超过 GW_REVIEW_EXPIRE_DAYS 天的 pending 草稿置为 expired，并各写一条 expire 动作。

        边界口径（写死并有测试锁住）：now - pending_since > days 才算过期；
        恰好等于 days 不过期。判据用 pending_since 而不是 updated_at——
        edit 会推后 updated_at，如果按 updated_at 判，一个反复编辑的草稿永远不过期。
        """
        days = expire_days() if days is None else days
        cutoff = now - timedelta(days=days)
        expired = []
        with self.engine.begin() as conn:
            rows = conn.execute(sa.select(ReviewDraft).where(
                ReviewDraft.state.in_(PENDING_STATES))).all()
            for row in rows:
                if row.pending_since is None:
                    continue
                if row.pending_since >= cutoff:
                    continue
                new_lv = row.lock_version + 1
                res = conn.execute(sa.text(
                    "UPDATE ai_review_drafts SET state = 'expired', lock_version = :nl,"
                    " updated_at = :now WHERE id = :id AND lock_version = :lv"),
                    {"nl": new_lv, "now": now, "id": row.id, "lv": row.lock_version})
                if res.rowcount != 1:
                    continue
                aid = new_uuid()
                conn.execute(sa.insert(ReviewAction).values(
                    id=aid, org_id=row.org_id, site_id=row.site_id,
                    created_at=now, created_by="system:expire-job",
                    updated_at=now, deleted_at=None,
                    draft_id=row.id, action="expire", from_state=row.state,
                    to_state="expired", actor_id="system:expire-job",
                    actor_role="system", comment="pending 超过 %d 天" % days,
                    lock_before=row.lock_version, lock_after=new_lv))
                expired.append({"draft_id": row.id, "from_state": row.state,
                                "to_state": "expired", "lock_version": new_lv,
                                "action_id": aid, "days": days})
        return expired

    # ---------------------------------------------------------------- 辅助
    def assert_no_path_to_effective(self, level):
        """供测试与文档使用：列出某级别所有能到 effective 的边。"""
        from .states import EFFECTIVE_ENTRIES
        return sorted(e for e in EFFECTIVE_ENTRIES if e[0] == level)


def build_schema(engine):
    from .models import Base
    Base.metadata.create_all(engine)


def make_engine(url="sqlite+pysqlite:///:memory:", **kw):
    return sa.create_engine(url, future=True, **kw)
