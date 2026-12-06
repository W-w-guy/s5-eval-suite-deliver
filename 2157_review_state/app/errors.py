# -*- coding: utf-8 -*-
"""错误码。所有业务异常都带 code，测试断言 code 而不是异常文案。"""


class ReviewError(Exception):
    def __init__(self, code, message="", **extra):
        self.code = code
        self.message = message or code
        self.extra = extra
        super().__init__("%s: %s" % (code, self.message))

    def to_dict(self):
        d = {"code": self.code, "message": self.message}
        d.update(self.extra)
        return d


INVALID_TRANSITION = "INVALID_TRANSITION"
SELF_APPROVAL_FORBIDDEN = "SELF_APPROVAL_FORBIDDEN"
LEVEL_DOWNGRADE = "LEVEL_DOWNGRADE"
COMMENT_REQUIRED = "COMMENT_REQUIRED"
VERSION_CONFLICT = "VERSION_CONFLICT"
NOT_DRAFTER = "NOT_DRAFTER"
NOT_SUPERVISOR = "NOT_SUPERVISOR"
SITE_MISMATCH = "SITE_MISMATCH"
DRAFT_NOT_FOUND = "DRAFT_NOT_FOUND"
STATE_LOCKED = "STATE_LOCKED"
